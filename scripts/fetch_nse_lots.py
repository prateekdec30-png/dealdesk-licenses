#!/usr/bin/env python3
"""
Fetches current NSE F&O lot sizes and writes nse_lot_sizes.json, in the shape
DealDesk's browser-side code expects. Runs on a schedule via
.github/workflows/refresh-nse-lots.yml.

NSE's own site (nseindia.com / nsearchives.nseindia.com) blocks requests from
cloud/datacenter IP ranges, GitHub Actions runners included — confirmed by a
real run here that got HTTP 403. So this pulls from Fyers' public Symbol
Master JSON instead (https://public.fyers.in/sym_details/NSE_FO_sym_master.json),
a file Fyers publishes specifically for third-party API consumers, with one
entry per live F&O contract including its lot size and expiry.

*** PROBE MODE ***
This first version only fetches the file and prints its real shape (a sample
key and value) so the actual field names can be confirmed before any parsing
logic is written against them — the field names reported by web search were
not fully confirmed, and this data feeds real brokerage calculations, so it's
not worth guessing.
"""
import json
import sys

import requests

FYERS_NSE_FO_URL = "https://public.fyers.in/sym_details/NSE_FO_sym_master.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,*/*",
}


def main():
    resp = requests.get(FYERS_NSE_FO_URL, headers=HEADERS, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    print(f"DEBUG: top-level type={type(data).__name__}, entry count={len(data)}")
    if isinstance(data, dict):
        sample_keys = list(data.keys())[:5]
        print("DEBUG: sample keys:", sample_keys)
        for k in sample_keys[:2]:
            print(f"DEBUG: entry for {k}:")
            print(json.dumps(data[k], indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"FAILED: {e}", file=sys.stderr)
        sys.exit(1)
