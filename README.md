# DealDesk license feed

This repo holds nothing but subscription license keys, their plan, their expiry
date, and whether they're active or revoked. No app code and no customer names
live here — it's deliberately public so any copy of DealDesk, anywhere, can
check its own license key against `licenses.json` without needing to sign in
to anything.

## NSE lot sizes (`nse_lot_sizes.json`)

Browsers can't fetch dhan.co or nseindia.com directly from inside DealDesk
(cross-origin restrictions block it, and NSE also blocks most automated
requests outright) — but GitHub's own servers aren't affected by either of
those, so a scheduled Action here (`.github/workflows/refresh-nse-lots.yml`)
fetches Fyers' public symbol master (one entry per live contract) every Monday morning and
republishes it as `nse_lot_sizes.json`, which DealDesk's "Fetch Latest"
button reads directly (raw.githubusercontent.com allows cross-origin reads).

No action needed most weeks — it just stays current on its own. Run it by
hand from the Actions tab ("Refresh NSE lot sizes" → "Run workflow") if you
want it refreshed sooner than the next Monday.

`current` is the lot size of the nearest contract. `laterSeries` lists scripts whose
size differs from a later contract month on; its dates are contract expiries, not the
day a new size starts, so DealDesk asks the user for that date.

Each DealDesk install checks this file when it opens (and every few hours
while it stays open). If a key is missing, expired, or marked `"revoked"`,
that copy locks itself with a renewal screen until a valid key is entered.

## Format

```json
{
  "keys": {
    "AB12-CD34-EF56": { "plan": "3month", "expiry": "2027-02-01", "status": "active" }
  }
}
```

- `plan`: one of `1month`, `3month`, `6month`, `yearly` — informational only.
- `expiry`: `YYYY-MM-DD`. The key stops working the day after this date.
- `status`: `"active"` or `"revoked"`. Set to `"revoked"` to cut off a key
  immediately, before its expiry date, without touching anything else.
