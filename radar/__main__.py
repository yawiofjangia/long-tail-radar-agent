"""CLI: python3 -m radar <command>"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m radar",
        description="Radar Agent — Solana long-tail scout with cited memos",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_scout = sub.add_parser("scout", help="Run discovery + score + memo")
    p_scout.add_argument("--once", action="store_true", help="Single scan (default)")
    p_scout.add_argument("--loop", action="store_true", help="Repeat scans")
    p_scout.add_argument("--interval", type=int, default=900, help="Loop interval seconds")
    p_scout.add_argument("--offline", action="store_true", help="Use recorded fixtures")
    p_scout.add_argument("--pages", type=int, default=1, help="Megafilter pages")
    p_scout.add_argument("--enrich-cap", type=int, default=12, help="Tokens to enrich")
    p_scout.add_argument(
        "--max-age-days",
        type=float,
        default=14.0,
        help="Drop pools older than N days at intake (default 14)",
    )
    p_scout.add_argument(
        "--all-ages",
        action="store_true",
        help="Disable max-age filter (include established pools)",
    )

    p_serve = sub.add_parser("serve", help="Start board UI")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)

    p_memo = sub.add_parser("memo", help="Score + memo a single mint")
    p_memo.add_argument("mint")
    p_memo.add_argument("--offline", action="store_true")

    p_fix = sub.add_parser("record-fixtures", help="Capture live API into fixtures/")
    p_fix.add_argument("--pages", type=int, default=1)
    p_fix.add_argument("--enrich-cap", type=int, default=12)
    p_fix.add_argument("--max-age-days", type=float, default=14.0)
    p_fix.add_argument("--all-ages", action="store_true")

    p_export = sub.add_parser(
        "export-static",
        help="Offline pipeline + static HTML demo (GitHub Pages)",
    )
    p_export.add_argument(
        "--out",
        default="docs/demo",
        help="Output directory (default: docs/demo)",
    )
    p_export.add_argument(
        "--skip-scan",
        action="store_true",
        help="Reuse existing memos/state instead of re-running offline scout",
    )

    args = parser.parse_args(argv)

    if args.cmd == "scout":
        from .agent import format_scan_summary, run_loop, run_scan
        from .scout import DEFAULT_MAX_AGE_DAYS

        max_age = None if args.all_ages else args.max_age_days
        if max_age is None and not args.all_ages:
            max_age = DEFAULT_MAX_AGE_DAYS

        if args.loop:
            run_loop(
                interval=args.interval,
                offline=args.offline,
                pages=args.pages,
                enrich_cap=args.enrich_cap,
                max_age_days=max_age,
            )
            return 0
        summary = run_scan(
            offline=args.offline,
            pages=args.pages,
            enrich_cap=args.enrich_cap,
            max_age_days=max_age,
        )
        print(format_scan_summary(summary))
        return 0

    if args.cmd == "serve":
        from .server import serve

        serve(host=args.host, port=args.port)
        return 0

    if args.cmd == "memo":
        from .agent import memo_for_mint

        out = memo_for_mint(args.mint, offline=args.offline)
        print(json.dumps({"mint": args.mint, "score": out["result"]["total"], "band": out["result"]["band"], "paths": out["paths"]}, indent=2))
        return 0

    if args.cmd == "record-fixtures":
        from .client import CoinGeckoClient
        from .fixtures import record_fixtures

        client = CoinGeckoClient()
        max_age = None if args.all_ages else args.max_age_days
        summary = record_fixtures(
            client,
            pages=args.pages,
            enrich_cap=args.enrich_cap,
            max_age_days=max_age,
        )
        # Never print secrets — summary has only counts/filenames
        print(json.dumps({k: summary[k] for k in summary if k != "files"} | {"file_count": len(summary.get("files") or [])}, indent=2))
        return 0

    if args.cmd == "export-static":
        from .server import export_static

        result = export_static(Path(args.out), run_pipeline=not args.skip_scan)
        # Never print secrets — export summary is paths/counts only
        safe = {
            "out": result.get("out"),
            "files_written": result.get("files_written"),
            "memo_pages": result.get("memo_pages"),
            "scan": result.get("scan"),
        }
        print(json.dumps(safe, indent=2))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
