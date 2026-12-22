#!/usr/bin/env python3
"""
*** PROBE MODE ***
Fetches Fyers' public MCX Symbol Master JSON and prints its real shape so the
actual field names and units can be confirmed before any parsing logic is
written -- MCX lot sizes in DealDesk aren't plain exchange contract sizes,
they're converted into whatever unit MT5 brokers normally quote each
commodity's price in (Gold per 10g, Silver/Copper/Zinc per kg, Crude per
barrel, Natural Gas per mmBtu) -- see DHAN_MCX_LOT_SIZES in DealDesk.html.
This script must not be trusted to auto-apply anything until its numbers are
checked against that existing, broker-verified table.
"""
import json
import sys

import requests

FYERS_MCX_URL = "https://public.fyers.in/sym_details/MCX_COM_sym_master.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,*/*",
}

# The existing, broker-verified table in DealDesk.html -- used below purely to sanity-check
# whatever units Fyers' feed turns out to report in, NOT written anywhere yet.
KNOWN_GOOD = {
    "GOLD": 100, "GOLDMINI": 10, "SILVER": 30, "SILVERMINI": 5,
    "CRUDEOIL": 100, "CRUDEOILMINI": 10, "NATURALGAS": 1250, "NATGASMINI": 250,
    "COPPER": 2500, "ZINC": 5000,
}


def main():
    resp = requests.get(FYERS_MCX_URL, headers=HEADERS, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    print(f"DEBUG: top-level type={type(data).__name__}, entry count={len(data)}")
    if not isinstance(data, dict):
        return

    sample_keys = list(data.keys())[:5]
    print("DEBUG: sample keys:", sample_keys)
    for k in sample_keys[:2]:
        print(f"DEBUG: entry for {k}:")
        print(json.dumps(data[k], indent=2))

    # minLotSize turned out to be 1 for every MCX commodity (confirmed by a prior run) -- MCX
    # trading platforms apparently normalize "1 lot = 1 contract" and keep the real contract size
    # in a separate field. qtyMultiplier looked like a candidate in the sample entry above, so
    # check that instead this time, plus print all underSym variants actually present so mini
    # contracts (GOLDMINI etc, which came back "not found" last run) can be matched by their
    # real underSym spelling.
    by_symbol_qty = {}
    all_undersyms = set()
    for entry in data.values():
        if entry.get("optType") != "XX":
            continue
        sym = str(entry.get("underSym") or "").strip().upper()
        if not sym:
            continue
        all_undersyms.add(sym)
        qty = entry.get("qtyMultiplier")
        if qty:
            by_symbol_qty.setdefault(sym, set()).add(qty)

    print("\nDEBUG: all distinct underSym values present (so mini-contract spelling can be found):")
    print(sorted(all_undersyms))

    print("\nDEBUG: distinct qtyMultiplier per underlying (futures only):")
    for sym in sorted(by_symbol_qty):
        print(f"  {sym}: {sorted(by_symbol_qty[sym])}")

    print("\nDEBUG: comparison of qtyMultiplier against DealDesk's existing broker-verified table:")
    for sym, known_lot in KNOWN_GOOD.items():
        fyers_vals = by_symbol_qty.get(sym)
        match = "MATCH" if fyers_vals == {known_lot} else "DIFFERS" if fyers_vals else "NOT FOUND"
        print(f"  {sym}: DealDesk={known_lot}  Fyers_qtyMultiplier={fyers_vals}  -> {match}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"FAILED: {e}", file=sys.stderr)
        sys.exit(1)
