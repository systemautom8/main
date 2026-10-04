# ScanWatch Plus

A companion toolkit that adds features to the **Withings ScanWatch** (ScanWatch 2, ScanWatch Light, Nova and the original ScanWatch).

## What "updating capability" means here

The watch firmware and the Health Mate app are closed. Withings doesn't let third parties change them, and pushing modified firmware would void the device's medical certifications. Instead, this project extends what you can *do* with the watch's data through the official [Withings Public API](https://developer.withings.com/api-reference/):

| Capability | Stock Health Mate | ScanWatch Plus |
|---|---|---|
| Own your data | Cloud only, manual export | Incremental sync into a local SQLite database |
| Resting-HR trend | Daily value | 7-night vs 28-night baseline, alert on a rise of 5+ bpm |
| SpO2 | Per-reading view | Flags every reading under a set threshold (spot and overnight auto readings) |
| AFib (ECG + PPG) | Per-recording | Weekly roll-up of positive detections |
| Skin temperature | Raw values | Deviation from your 4-week baseline |
| Sleep and activity | Daily views | Weekly averages vs target, WHO 150 active-minute goal |
| Export | Limited | One-command CSV export of every table |

Alerts are wellness heuristics, **not medical diagnoses**.

## Setup

1. Create an app at <https://developer.withings.com/dashboard/> and register the callback URL `http://localhost:8765/callback`.
2. Copy `.env.example` to `.env` and fill in the client ID and secret.
3. Install and authorize:

```bash
pip install -e '.[dev]'
scanwatch auth          # opens a browser, catches the redirect locally
scanwatch sync          # first run backfills 90 days (--days to change)
scanwatch report        # weekly insights and alerts (--json for machine output)
scanwatch export --out export/
```

Tokens are stored in `data/tokens.json` (mode 600) and refresh automatically.

## Layout

```
src/scanwatch_plus/
  auth.py      OAuth2 authorize / exchange / refresh, token storage
  client.py    API client: measures, activity, sleep, ECG, intraday (pagination, 401 refresh)
  store.py     SQLite schema and upserts
  sync.py      Incremental sync (lastupdate cursors, 3-day revision window, 24h intraday chunks)
  insights.py  Trend and alert logic
  cli.py       `scanwatch` command
```

## Tests

```bash
python -m pytest
```

The tests use a fake transport, so they don't need network access or a Withings account.

## Roadmap

- Webhook receiver (Withings Notify) for push-based sync instead of polling
- Alert delivery (email, push, Slack)
- Raw ECG waveform download and HRV analysis
- Dashboard
