"""Command line entry point: scanwatch {auth,sync,report,export}."""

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
from .client import WithingsClient
from .config import Settings
from .insights import Thresholds, build_report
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
            self.wfile.write(b"ScanWatch Plus is authorized. You can close this tab.")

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
    print(f"Authorized Withings user {tokens.userid}. Tokens saved to {settings.token_path}")


def _client(settings: Settings) -> WithingsClient:
    tokens = auth.Tokens.load(settings.token_path)
    return WithingsClient(settings, tokens, on_refresh=lambda t: t.save(settings.token_path))


def cmd_sync(settings: Settings, args: argparse.Namespace) -> None:
    store = Store(settings.db_path)
    try:
        result = sync_all(_client(settings), store, backfill_days=args.days, intraday_days=args.intraday_days)
    finally:
        store.close()
    for key, n in sorted(result.counts.items()):
        print(f"{key:>10}: {n}")


def _fmt(value, spec: str = ".1f", suffix: str = "") -> str:
    return "n/a" if value is None else f"{value:{spec}}{suffix}"


def cmd_report(settings: Settings, args: argparse.Namespace) -> None:
    store = Store(settings.db_path)
    try:
        report = build_report(store, Thresholds(spo2_low_pct=args.spo2_threshold))
    finally:
        store.close()
    if args.json:
        report["alerts"] = [asdict(a) for a in report["alerts"]]
        print(json.dumps(report, indent=2))
        return
    rhr, sleep = report["resting_hr"], report["sleep"]
    print("ScanWatch weekly report")
    print(f"  Resting HR (7d / 28d baseline): {_fmt(rhr['recent_avg'])} / {_fmt(rhr['baseline_avg'])} bpm")
    print(f"  Sleep: {_fmt(sleep['avg_hours'])} h avg over {sleep['nights']} nights, score {_fmt(sleep['avg_score'], '.0f')}")
    print(f"  Active minutes (7d): {report['active_minutes_week']}")
    print(f"  Low SpO2 readings (7d): {report['low_spo2_count']}")
    print(f"  AFib detections (7d): {report['afib_flags']}")
    print(f"  Skin temp vs baseline: {_fmt(report['skin_temp_deviation_c'], '+.1f', ' °C')}")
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
    parser = argparse.ArgumentParser(prog="scanwatch", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("auth", help="Authorize access to your Withings account")
    p.add_argument("--code", help="Paste an authorization code instead of running the local callback server")
    p.set_defaults(func=cmd_auth)

    p = sub.add_parser("sync", help="Pull new data into the local database")
    p.add_argument("--days", type=int, default=90, help="Backfill window on first sync (default 90)")
    p.add_argument("--intraday-days", type=int, default=2, help="Minute-level history to pull (default 2)")
    p.set_defaults(func=cmd_sync)

    p = sub.add_parser("report", help="Weekly insights and alerts")
    p.add_argument("--json", action="store_true")
    p.add_argument("--spo2-threshold", type=float, default=Thresholds.spo2_low_pct)
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("export", help="Export all tables to CSV")
    p.add_argument("--out", default="export")
    p.set_defaults(func=cmd_export)

    args = parser.parse_args(argv)
    args.func(Settings.from_env(), args)


if __name__ == "__main__":
    main()
