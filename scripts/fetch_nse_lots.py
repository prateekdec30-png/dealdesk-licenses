#!/usr/bin/env python3
"""
Fetches NSE's own official "Permitted Lot Size" file for F&O stocks/indices and
writes it out as nse_lot_sizes.json, in the shape DealDesk's browser-side code
expects. Runs on a schedule via .github/workflows/refresh-nse-lots.yml — this
script itself runs on GitHub's servers, not inside anyone's browser, so NSE's
anti-bot / CORS restrictions (which block DealDesk from fetching this directly)
don't apply here.

NSE's fo_mktlots.csv historically carries one lot-size column PER UPCOMING
EXPIRY MONTH (current + next couple), because lot size revisions are published
ahead of the month they take effect in. We keep ALL of those columns in the
output (sorted oldest->newest) so DealDesk can both apply "what's active right
now" (the first column) and warn the broker about a change that's coming with
the next series' rollover, instead of only ever showing a single flat number.
"""
import csv
import io
import json
import re
import sys
from datetime import datetime, timezone

import requests

NSE_HOME = "https://www.nseindia.com/"
NSE_CSV_URLS = [
    "https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv",
    "https://www.nseindia.com/content/fo/fo_mktlots.csv",
]
OUT_PATH = "nse_lot_sizes.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/csv,application/csv,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/all-reports-derivatives",
}


def fetch_csv_text():
    session = requests.Session()
    session.headers.update(HEADERS)
    # NSE's edge blocks requests with no prior session cookie; visiting the
    # homepage first picks up the cookies the CSV endpoint expects.
    session.get(NSE_HOME, timeout=30)
    last_err = None
    for url in NSE_CSV_URLS:
        try:
            resp = session.get(url, timeout=30)
            resp.raise_for_status()
            text = resp.content.decode("utf-8-sig", errors="replace")
            if "," in text and len(text) > 200:
                return text, url
        except Exception as e:  # noqa: BLE001 - we want to try the next URL either way
            last_err = e
    raise RuntimeError(f"Could not fetch NSE lot size CSV from any known URL: {last_err}")


def parse_csv(text):
    reader = csv.reader(io.StringIO(text))
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        raise RuntimeError("NSE CSV was empty after parsing")

    header = [h.strip().strip('"') for h in rows[0]]
    month_labels = header[1:]
    if not month_labels:
        raise RuntimeError(f"Unexpected NSE CSV header, no month columns found: {header}")

    columns = [{"label": label, "lots": []} for label in month_labels]
    for row in rows[1:]:
        if len(row) < 2:
            continue
        symbol = row[0].strip().strip('"').upper()
        if not symbol or symbol.startswith("SYMBOL") or symbol.startswith("UNDERLYING"):
            continue
        for i, raw_val in enumerate(row[1:]):
            if i >= len(columns):
                break
            val = raw_val.strip().strip('"')
            if not val:
                continue
            m = re.search(r"\d+", val.replace(",", ""))
            if not m:
                continue
            lot = int(m.group(0))
            if lot > 0:
                columns[i]["lots"].append([symbol, lot])

    columns = [c for c in columns if c["lots"]]
    if not columns:
        raise RuntimeError("Parsed NSE CSV but found no usable lot-size rows")
    return columns


def main():
    text, source_url = fetch_csv_text()
    print(f"DEBUG: fetched {len(text)} chars from {source_url}")
    print("DEBUG: first 400 chars:\n" + text[:400])
    columns = parse_csv(text)

    current = {sym: lot for sym, lot in columns[0]["lots"]}
    upcoming_changes = 0
    if len(columns) > 1:
        last = {sym: lot for sym, lot in columns[-1]["lots"]}
        upcoming_changes = sum(
            1 for sym, lot in current.items() if sym in last and last[sym] != lot
        )

    out = {
        "capturedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": source_url,
        "columns": columns,
        "upcomingChangeCount": upcoming_changes,
    }

    with open(OUT_PATH, "w") as f:
        json.dump(out, f, indent=2)
        f.write("\n")

    print(f"Wrote {OUT_PATH}: {len(columns)} month column(s), "
          f"{len(columns[0]['lots'])} symbols in '{columns[0]['label']}', "
          f"{upcoming_changes} symbol(s) with a different lot size in a later column.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"FAILED: {e}", file=sys.stderr)
        sys.exit(1)
