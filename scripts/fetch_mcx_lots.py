#!/usr/bin/env python3
"""
Fetches current (and upcoming) MCX commodity lot sizes and writes
mcx_lot_sizes.json, read by DealDesk's "Fetch Latest" button on the MCX panel
via raw.githubusercontent.com. Same pattern as fetch_nse_lots.py -- runs on
GitHub's own servers on a schedule, so dhan.co's browser-side CORS block
doesn't apply.

Source: Fyers' public MCX Symbol Master JSON
(https://public.fyers.in/sym_details/MCX_COM_sym_master.json).

IMPORTANT UNIT CAVEAT: MCX lot sizes in DealDesk aren't raw exchange contract
sizes -- they're converted into whatever unit MT5 brokers quote each
commodity's price in (Gold per 10g, Silver/Copper/Zinc/Lead/Aluminium per kg,
Crude/Nat Gas per their exchange unit). A live debug run confirmed Fyers'
"minLotSize" field is always 1 for MCX (the platform treats 1 lot = 1
contract) -- useless here. Its "qtyMultiplier" field, however, was checked
against DealDesk's existing broker-verified table for GOLD, SILVER,
CRUDEOIL, NATURALGAS, NATGASMINI, COPPER and ZINC and matched exactly on
every one (confirmed live, not assumed), so that's what this uses.

Scope: deliberately limited to the bullion/energy/base-metals family already
in DealDesk's table (plus their mini variants) -- the commodities this
broker actually deals in. Fyers' feed also lists more exotic contracts
(cardamom, cotton, electricity, steel, small gold/silver denominations,
MCX's own index futures) that were never verified against a known-good
number and aren't things an MT5 commodity broker in this app would trade,
so they're left out rather than guessed at.
"""
import json
import sys
from datetime import datetime, timezone

import requests

FYERS_MCX_URL = "https://public.fyers.in/sym_details/MCX_COM_sym_master.json"
OUT_PATH = "mcx_lot_sizes.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,*/*",
}

# Fyers' underSym -> DealDesk's canonical symbol name (matches how DHAN_MCX_LOT_SIZES
# and applyMcxLotSizeList spell each one in DealDesk.html). Only the core family this
# broker trades -- see docstring above for why the rest of Fyers' MCX list is excluded.
SYMBOL_MAP = {
    "GOLD": "GOLD", "GOLDM": "GOLDMINI",
    "SILVER": "SILVER", "SILVERM": "SILVERMINI",
    "CRUDEOIL": "CRUDEOIL", "CRUDEOILM": "CRUDEOILMINI",
    "NATURALGAS": "NATURALGAS", "NATGASMINI": "NATGASMINI",
    "COPPER": "COPPER",
    "ZINC": "ZINC", "ZINCMINI": "ZINCMINI",
    "LEAD": "LEAD", "LEADMINI": "LEADMINI",
    "ALUMINIUM": "ALUMINIUM", "ALUMINI": "ALUMINIUMMINI",
}


def iso_day(unix_seconds):
    return datetime.fromtimestamp(unix_seconds, tz=timezone.utc).strftime("%Y-%m-%d")


def fetch_master():
    resp = requests.get(FYERS_MCX_URL, headers=HEADERS, timeout=60)
    resp.raise_for_status()
    return resp.json()


def main():
    data = fetch_master()
    if not isinstance(data, dict) or len(data) < 1000:
        raise RuntimeError(f"Symbol master looks wrong: type={type(data).__name__}, "
                            f"len={len(data) if hasattr(data, '__len__') else 'n/a'}")

    # canonical symbol -> list of (expiryDate:int, qtyMultiplier:int)
    by_symbol = {}
    source_last_update = None
    for entry in data.values():
        if entry.get("exchangeName") != "MCX":
            continue
        if entry.get("optType") != "XX":  # futures only, skip option legs
            continue
        if entry.get("tradeStatus") != 1:
            continue
        fyers_sym = str(entry.get("underSym") or "").strip().upper()
        canon = SYMBOL_MAP.get(fyers_sym)
        if not canon:
            continue
        lot = entry.get("qtyMultiplier")
        expiry = entry.get("expiryDate")
        if not lot or not expiry:
            continue
        try:
            lot = int(round(float(lot)))
            expiry = int(expiry)
        except (TypeError, ValueError):
            continue
        if lot <= 0:
            continue
        by_symbol.setdefault(canon, []).append((expiry, lot))
        lu = entry.get("lastUpdate")
        if lu and (source_last_update is None or lu > source_last_update):
            source_last_update = lu

    if len(by_symbol) < 8:
        raise RuntimeError(f"Only found {len(by_symbol)} of the expected MCX symbols "
                            f"-- expected most of {len(set(SYMBOL_MAP.values()))}, something's off upstream")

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
        "source": FYERS_MCX_URL,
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
    missing = set(SYMBOL_MAP.values()) - set(by_symbol.keys())
    if missing:
        print(f"Note: no live contract found for {sorted(missing)} this run (may be delisted "
              f"or temporarily inactive) -- left untouched in DealDesk rather than guessed at.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"FAILED: {e}", file=sys.stderr)
        sys.exit(1)
