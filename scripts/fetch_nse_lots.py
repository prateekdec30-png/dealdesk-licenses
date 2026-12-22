#!/usr/bin/env python3
"""
Fetches current (and upcoming) NSE F&O lot sizes and writes nse_lot_sizes.json,
which DealDesk's "Fetch Latest" button reads via raw.githubusercontent.com.
Runs on a schedule via .github/workflows/refresh-nse-lots.yml, on GitHub's own
servers -- not inside anyone's browser, so dhan.co/nseindia.com's cross-origin
and anti-bot blocks (which stop DealDesk fetching this directly) don't apply.

Source: Fyers' public Symbol Master JSON
(https://public.fyers.in/sym_details/NSE_FO_sym_master.json), a file Fyers
publishes for third-party API consumers -- one entry per live F&O contract.
NSE's own site (nseindia.com / nsearchives.nseindia.com) was tried first and
confirmed, via a real run here, to flat-out block GitHub Actions' IP range
(HTTP 403) -- a known anti-scraping measure against cloud/datacenter IPs that
no amount of header-tweaking gets around.

Confirmed (via a live debug run) real field names on each entry:
  underSym     -- underlying symbol, e.g. "BANKNIFTY"
  minLotSize   -- lot size, e.g. 30
  expiryDate   -- contract's expiry, unix seconds
  optType      -- "XX" for a futures contract, "CE"/"PE" for an option leg
  tradeStatus  -- 1 if currently tradable
  exchangeName -- "NSE"

Each underlying typically has one futures entry per live serial month (index
futures: current + next couple; stock futures: usually just the current
month), each with its own lot size -- which is exactly how NSE pre-announces
a lot-size change before it takes effect (the "27 scripts changing with the
Jan 2027 series" case). Keeping every dated entry per symbol (not collapsing
to one number) means DealDesk can show which lot size is active right now
AND flag that a different one is coming, instead of only being caught out by
surprise when the new month's contracts suddenly start trading at the new
number.
"""
import json
import sys
from datetime import datetime, timezone

import requests

FYERS_NSE_FO_URL = "https://public.fyers.in/sym_details/NSE_FO_sym_master.json"
OUT_PATH = "nse_lot_sizes.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,*/*",
}


def iso_day(unix_seconds):
    return datetime.fromtimestamp(unix_seconds, tz=timezone.utc).strftime("%Y-%m-%d")


def fetch_master():
    resp = requests.get(FYERS_NSE_FO_URL, headers=HEADERS, timeout=60)
    resp.raise_for_status()
    return resp.json()


def main():
    data = fetch_master()
    if not isinstance(data, dict) or len(data) < 1000:
        raise RuntimeError(f"Symbol master looks wrong: type={type(data).__name__}, "
                            f"len={len(data) if hasattr(data, '__len__') else 'n/a'}")

    # symbol -> list of (expiryDate:int, lotSize:int), one per live serial month
    by_symbol = {}
    source_last_update = None
    for entry in data.values():
        if entry.get("exchangeName") != "NSE":
            continue
        if entry.get("optType") != "XX":  # skip option legs, keep futures only
            continue
        if entry.get("tradeStatus") != 1:
            continue
        sym = str(entry.get("underSym") or "").strip().upper()
        lot = entry.get("minLotSize")
        expiry = entry.get("expiryDate")
        if not sym or not lot or not expiry:
            continue
        try:
            lot = int(lot)
            expiry = int(expiry)
        except (TypeError, ValueError):
            continue
        if lot <= 0:
            continue
        by_symbol.setdefault(sym, []).append((expiry, lot))
        lu = entry.get("lastUpdate")
        if lu and (source_last_update is None or lu > source_last_update):
            source_last_update = lu

    if len(by_symbol) < 50:
        raise RuntimeError(f"Only found {len(by_symbol)} symbols with a futures "
                            f"contract -- expected 100+, something's off upstream")

    current = []
    later_series = []
    for sym, pairs in by_symbol.items():
        pairs.sort(key=lambda p: p[0])  # ascending by expiry
        near_lot = pairs[0][1]
        current.append([sym, near_lot])
        # The first contract month whose lot size differs from the nearest one, and the last month
        # still on the old size. These are contract EXPIRY dates, not the date a new size starts
        # applying to trades -- the exchange file doesn't state one -- so DealDesk only shows them
        # and leaves the start date to the user.
        for i, (expiry, lot) in enumerate(pairs):
            if lot != near_lot:
                later_series.append([sym, near_lot, lot, iso_day(expiry), iso_day(pairs[i - 1][0])])
                break

    current.sort(key=lambda x: x[0])
    later_series.sort(key=lambda x: x[0])
    contract_months = sorted({iso_day(e) for pairs in by_symbol.values() for e, _ in pairs})

    out = {
        "capturedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": FYERS_NSE_FO_URL,
        "sourceLastUpdate": source_last_update,
        "current": current,
        "contractExpiries": contract_months,
        # [symbol, lotNow, lotNew, firstExpiryOnNewLot, lastExpiryOnOldLot]
        "laterSeries": later_series,
        # Kept empty on purpose: an earlier DealDesk build treated these dates as the day a new lot
        # size starts, but they were contract expiry dates.
        "upcoming": [],
    }

    with open(OUT_PATH, "w") as f:
        json.dump(out, f, indent=2)
        f.write("\n")

    print(f"Wrote {OUT_PATH}: {len(current)} symbols, {len(later_series)} with a "
          f"different lot size in a later contract month. Expiries: {contract_months}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"FAILED: {e}", file=sys.stderr)
        sys.exit(1)
