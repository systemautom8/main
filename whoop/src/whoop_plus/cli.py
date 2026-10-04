"""Command line entry point: whoop {auth,sync,report,export}."""

from __future__ import annotations

import argparse
import csv
import json
import urllib.parse
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from . import auth
from .client import WhoopClient
from .config import Settings
from .insights import build_report
from .store import TABLES, Store
from .sync import sync_all


def _wait_for_code(redirect_uri: str, expected_state: str) -> str:
    """Serve one request on the redirect URI's host/port and return the ?code= value."""
    parsed = urllib.parse.urlparse(redirect_uri)
    captured: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            captured.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"WHOOP Plus is authorized. You can close this tab.")

        def log_message(self, *args) -> None:
            pass

    with HTTPServer((parsed.hostname or "localhost", parsed.port or 80), Handler) as server:
        server.handle_request()
    if captured.get("state") != expected_state:
        raise SystemExit("OAuth state mismatch; aborting.")
    if "code" not in captured:
        raise SystemExit(f"No authorization code returned: {captured}")
    return captured["code"]


def cmd_auth(settings: Settings, args: argparse.Namespace) -> None:
    url, state = auth.authorize_url(settings)
    print(f"Open this URL to authorize:\n\n  {url}\n")
    if args.code:
        code = args.code
    else:
        webbrowser.open(url)
        print(f"Waiting for the redirect on {settings.redirect_uri} ...")
        code = _wait_for_code(settings.redirect_uri, state)
    tokens = auth.exchange_code(settings, code)
    tokens.save(settings.token_path)
    print(f"Authorized. Tokens saved to {settings.token_path}")


def _client(settings: Settings) -> WhoopClient:
    tokens = auth.Tokens.load(settings.token_path)
    return WhoopClient(settings, tokens, on_refresh=lambda t: t.save(settings.token_path))


def cmd_sync(settings: Settings, args: argparse.Namespace) -> None:
    store = Store(settings.db_path)
    try:
        result = sync_all(_client(settings), store, backfill_days=args.days)
    finally:
        store.close()
    for key, n in sorted(result.counts.items()):
        print(f"{key:>10}: {n}")


def _fmt(value, spec: str = ".1f", suffix: str = "") -> str:
    return "n/a" if value is None else f"{value:{spec}}{suffix}"


def cmd_report(settings: Settings, args: argparse.Namespace) -> None:
    store = Store(settings.db_path)
    try:
        report = build_report(store)
    finally:
        store.close()
    if args.json:
        report["alerts"] = [asdict(a) for a in report["alerts"]]
        print(json.dumps(report, indent=2))
        return
    latest, hrv, load = report["latest_recovery"], report["hrv"], report["training_load"]
    print("WHOOP report")
    print(f"  Latest recovery: {_fmt(latest.get('recovery_score'), '.0f', '%')}"
          f"  (RHR {_fmt(latest.get('resting_heart_rate'), '.0f')} bpm,"
          f" HRV {_fmt(latest.get('hrv_rmssd_milli'), '.0f')} ms)")
    print(f"  Suggested day strain: {report['strain_target'] or 'n/a'}")
    print(f"  HRV 7d vs 30d baseline: {_fmt(hrv['recent_avg_ms'], '.0f')} / {_fmt(hrv['baseline_avg_ms'], '.0f')} ms"
          f" ({_fmt(hrv['change_pct'], '+.0f', '%')})")
    print(f"  Training load ratio (7d/28d strain): {_fmt(load['acwr'], '.2f')}")
    print(f"  Sleep debt (7d): {_fmt(report['sleep_debt_h'], '.1f', ' h')}")
    print(f"  HR zone 2-5 minutes (7d): {report['zone_minutes_week']}")
    print("\nAlerts:" if report["alerts"] else "\nNo alerts.")
    for alert in report["alerts"]:
        print(f"  [{alert.severity}] {alert.message}")
    print("\nWellness information only, not a medical diagnosis.")


def cmd_export(settings: Settings, args: argparse.Namespace) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    store = Store(settings.db_path)
    try:
        for table in TABLES:
            cursor = store.db.execute(f"SELECT * FROM {table}")
            path = out / f"{table}.csv"
            with path.open("w", newline="") as fh:
                writer = csv.writer(fh)
                writer.writerow([c[0] for c in cursor.description])
                writer.writerows(cursor)
            print(f"wrote {path}")
    finally:
        store.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="whoop", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("auth", help="Authorize access to your WHOOP account")
    p.add_argument("--code", help="Paste an authorization code instead of running the local callback server")
    p.set_defaults(func=cmd_auth)

    p = sub.add_parser("sync", help="Pull new data into the local database")
    p.add_argument("--days", type=int, default=90, help="Backfill window on first sync (default 90)")
    p.set_defaults(func=cmd_sync)

    p = sub.add_parser("report", help="Insights and alerts")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("export", help="Export all tables to CSV")
    p.add_argument("--out", default="export")
    p.set_defaults(func=cmd_export)

    args = parser.parse_args(argv)
    args.func(Settings.from_env(), args)


if __name__ == "__main__":
    main()
