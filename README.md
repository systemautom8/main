# WHOOP Plus

A companion toolkit that adds features to the **WHOOP MG** (and other WHOOP 4.0/5.0 bands).

## What "updating capability" means here

The band firmware and the WHOOP app are closed. WHOOP doesn't allow third-party firmware or app changes. Instead, this project extends what you can *do* with your data through the official [WHOOP Developer API (v2)](https://developer.whoop.com/api):

| Capability | Stock WHOOP app | WHOOP Plus |
|---|---|---|
| Own your data | In-app, limited export | Incremental sync of cycles, recoveries, sleeps and workouts into local SQLite |
| Illness / overreaching warning | Separate metrics | Combined check: resting-HR rise, HRV drop (SD vs 30-day baseline), skin-temp rise and respiratory-rate rise. 2 signals give a warning, 3+ are urgent |
| Training load | Daily strain | Acute:chronic workload ratio (7d/28d strain), with alerts above 1.5 (injury risk) and below 0.8 |
| HRV trend | Daily value | 7-day vs 30-day baseline, % change |
| Sleep debt | Nightly need | Rolling 7-day debt in hours, with naps credited |
| Cardio volume | Per-workout zones | Weekly HR zone 2-5 minutes vs the WHO 150-minute guideline |
| Strain guidance | In-app coach | Day-strain range from the recovery band |
| Export | Limited | One-command CSV export of every table |
| Webhooks | n/a | HMAC signature verification for push-based sync |

Alerts are wellness heuristics, **not medical diagnoses**.

**MG-specific features:** ECG (Heart Screener), Blood Pressure Insights and Healthspan aren't exposed by WHOOP's public API, so this tool can't read them. If WHOOP adds endpoints for them, they'll slot into `client.py`, `store.py` and `insights.py` the same way.

## Setup

1. Create an app at <https://developer-dashboard.whoop.com/> with the redirect URL `http://localhost:8766/callback` and all `read:*` scopes.
2. Copy `.env.example` to `.env` and fill in the client ID and secret.
3. Install and authorize:

```bash
pip install -e '.[dev]'
whoop auth            # opens a browser, catches the redirect locally
whoop sync            # first run backfills 90 days (--days to change)
whoop report          # insights and alerts (--json for machine output)
whoop export --out export/
```

Tokens are stored in `data/tokens.json` (mode 600) and refresh automatically. WHOOP rotates refresh tokens, and the latest one is always saved.

## Layout

```
src/whoop_plus/
  auth.py      OAuth2 authorize / exchange / refresh, token storage
  client.py    v2 API client: profile, body, cycles, recovery, sleep, workouts (next_token paging, 401 refresh, 429 backoff)
  store.py     SQLite schema and upserts
  sync.py      Incremental sync with a 3-day re-score window
  insights.py  Illness signals, HRV trend, ACWR, sleep debt, zone minutes, strain target
  webhooks.py  X-WHOOP-Signature verification
  cli.py       `whoop` command
```

## Tests

```bash
python -m pytest
```

The tests use a fake transport, so they don't need network access or a WHOOP account.

## Roadmap

- Webhook receiver service that runs `sync` on `recovery.updated` / `sleep.updated` / `workout.updated`
- Alert delivery (email, push, Slack)
- Merged view with ScanWatch data (`../scanwatch`)
- Dashboard
