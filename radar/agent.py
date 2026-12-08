"""Scan loop: scout once / loop, score, memo, state, daily brief."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .client import CoinGeckoClient
from .fixtures import FixtureStore
from .memo import write_memo
from .score import ScoreResult, build_cohort_stats, pool_age_label, score_token
from .scout import DEFAULT_MAX_AGE_DAYS, scout_scan
from .state import CandidateState


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_date() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def make_client(offline: bool = False, api_key: Optional[str] = None) -> CoinGeckoClient:
    if offline:
        store = FixtureStore()
        return CoinGeckoClient(offline=True, fixture_store=store, api_key=api_key)
    return CoinGeckoClient(api_key=api_key)


def run_scan(
    offline: bool = False,
    pages: int = 1,
    enrich_cap: int = 12,
    state_path: Optional[Path] = None,
    memos_dir: Optional[Path] = None,
    briefs_dir: Optional[Path] = None,
    api_key: Optional[str] = None,
    max_age_days: Optional[float] = DEFAULT_MAX_AGE_DAYS,
) -> Dict[str, Any]:
    root = repo_root()
    memos_dir = Path(memos_dir) if memos_dir else root / "data" / "memos"
    briefs_dir = Path(briefs_dir) if briefs_dir else root / "briefs"
    memos_dir.mkdir(parents=True, exist_ok=True)
    briefs_dir.mkdir(parents=True, exist_ok=True)

    client = make_client(offline=offline, api_key=api_key)
    mode = "offline" if offline else "live"
    captured_at = None
    if offline and client.fixture_store is not None:
        captured_at = client.fixture_store.captured_at

    scan = scout_scan(
        client,
        pages=pages,
        enrich_cap=enrich_cap,
        max_age_days=max_age_days,
    )
    candidates = scan["candidates"]
    intake_params = scan.get("intake_params") or {}
    # Cohort from all pools (liquidity/volume/unique traders); holders where enriched
    cohort = build_cohort_stats(
        [{"pool": c["pool"], "info_attrs": c.get("info_attrs") or {}} for c in candidates]
    )

    state = CandidateState(state_path)
    results: List[ScoreResult] = []
    board_rows: List[Dict[str, Any]] = []

    # Score enriched first; for non-enriched apply pool-only scoring (no authority data)
    to_score = [c for c in candidates if c.get("enriched")] or candidates[:enrich_cap]

    for c in to_score:
        result = score_token(
            mint=c["mint"],
            symbol=c.get("symbol") or "?",
            name=c.get("name") or c.get("symbol") or c["mint"][:8],
            pool=c["pool"],
            info_attrs=c.get("info_attrs") or {},
            holders_list=c.get("holders") or [],
            cohort_stats=cohort,
        )
        results.append(result)
        pool_name = (c["pool"].get("attributes") or {}).get("name")
        pool_created = (c["pool"].get("attributes") or {}).get("pool_created_at")
        age = pool_age_label(pool_created)
        # write memo before state so we can attach path
        paths = write_memo(
            result,
            client.citations,
            memos_dir,
            state_rec=None,
            pool_name=pool_name,
            mode=mode,
            captured_at=captured_at or scan.get("as_of"),
            intake_params=intake_params,
        )
        rec = state.update_from_score(
            mint=result.mint,
            symbol=result.symbol,
            name=result.name,
            band=result.band,
            total=result.total,
            hard_set_aside=result.hard_set_aside,
            hard_rules=result.hard_rules,
            memo_path=str(paths["md"]),
            pool_created_at=pool_created,
            pool_age=age,
        )
        # rewrite memo with state
        write_memo(
            result,
            client.citations,
            memos_dir,
            state_rec=rec,
            pool_name=pool_name,
            mode=mode,
            captured_at=captured_at or scan.get("as_of"),
            intake_params=intake_params,
        )
        board_rows.append(
            {
                "mint": result.mint,
                "symbol": result.symbol,
                "name": result.name,
                "total": result.total,
                "band": result.band,
                "hard_rules": result.hard_rules,
                "state": rec["state"],
                "consecutive_passes": rec["consecutive_passes"],
                "pool_created_at": pool_created,
                "pool_age": age,
            }
        )

    state.save()
    lanes = state.board_lanes()

    non_hard = [r for r in results if not r.hard_set_aside]
    spread = None
    if len(non_hard) >= 2:
        spread = round(
            max(r.total for r in non_hard) - min(r.total for r in non_hard), 2
        )

    summary = {
        "mode": mode,
        "as_of": scan.get("as_of") or _utc_now(),
        "captured_at": captured_at,
        "pools_raw": scan["pools_raw"],
        "unique_mints": scan["unique_mints"],
        "age_skipped": scan.get("age_skipped"),
        "enrich_skipped_budget": scan.get("enrich_skipped_budget"),
        "max_age_days": max_age_days,
        "scored": len(results),
        "survivors": sum(1 for r in results if r.band == "survivor" and not r.hard_set_aside),
        "watch": sum(1 for r in results if r.band == "watch" and not r.hard_set_aside),
        "set_asides": sum(1 for r in results if r.band == "set_aside" or r.hard_set_aside),
        "hard_set_asides": sum(1 for r in results if r.hard_set_aside),
        "score_spread_non_hard": spread,
        "lanes": {
            "survivors": len(lanes["survivors"]),
            "watch": len(lanes["watch"]),
            "set_asides": len(lanes["set_asides"]),
        },
        "top": [
            {
                "symbol": r.symbol,
                "mint": r.mint[:8] + "…",
                "score": r.total,
                "band": r.band,
                "hard": r.hard_rules,
            }
            for r in sorted(results, key=lambda x: x.total, reverse=True)[:5]
        ],
        "board_rows": board_rows,
    }

    brief_path = write_daily_brief(briefs_dir, summary, board_rows, lanes, mode=mode)
    summary["brief_path"] = str(brief_path)

    # Persist last scan for the UI
    last_path = root / "data" / "last_scan.json"
    last_path.parent.mkdir(parents=True, exist_ok=True)
    last_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def write_daily_brief(
    briefs_dir: Path,
    summary: Dict[str, Any],
    board_rows: List[Dict[str, Any]],
    lanes: Dict[str, List[Dict[str, Any]]],
    mode: str = "live",
) -> Path:
    date = _utc_date()
    path = briefs_dir / f"brief-{date}.md"
    lines = [
        f"# Radar Daily Brief — {date}",
        "",
        f"- Mode: **{'Recorded fixtures' if mode == 'offline' else 'Live CoinGecko data'}**",
        f"- As of: {summary.get('as_of')}",
        f"- Pools scanned: {summary.get('pools_raw')} → {summary.get('unique_mints')} unique mints",
        f"- Scored (enriched): {summary.get('scored')}",
        f"- This scan bands: survivors={summary.get('survivors')} "
        f"watch={summary.get('watch')} set_asides={summary.get('set_asides')} "
        f"(hard={summary.get('hard_set_asides')})",
        f"- Sticky board sizes: survivors={summary['lanes']['survivors']} "
        f"watch={summary['lanes']['watch']} set_asides={summary['lanes']['set_asides']}",
        f"- Max pool age (days): {summary.get('max_age_days')}",
        "",
        "## Top scores this scan",
        "",
    ]
    for row in sorted(board_rows, key=lambda r: r["total"], reverse=True)[:10]:
        hard = f" HARD:{','.join(row['hard_rules'])}" if row["hard_rules"] else ""
        lines.append(
            f"- **{row['symbol']}** `{row['mint'][:12]}…` "
            f"score={row['total']} band={row['band']} state={row['state']}{hard}"
        )
    lines.extend(["", "## Set-Asides (why refused)", ""])
    aside_rows = [r for r in board_rows if r["band"] == "set_aside" or r["hard_rules"]]
    if not aside_rows:
        lines.append("_None this scan._")
    for row in aside_rows:
        why = ", ".join(row["hard_rules"]) if row["hard_rules"] else "score_below_50"
        lines.append(f"- **{row['symbol']}** — {why} (score={row['total']})")
    lines.extend(
        [
            "",
            "---",
            "Data by [CoinGecko](https://www.coingecko.com). No LLM in the loop.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run_loop(interval: int = 900, offline: bool = False, **kwargs: Any) -> None:
    while True:
        summary = run_scan(offline=offline, **kwargs)
        print(format_scan_summary(summary))
        print(f"Sleeping {interval}s …")
        time.sleep(interval)


def format_scan_summary(summary: Dict[str, Any]) -> str:
    lines = [
        f"[radar] mode={summary['mode']} as_of={summary.get('as_of')}",
        f"  pools={summary['pools_raw']} unique={summary['unique_mints']} scored={summary['scored']}"
        f" age_skipped={summary.get('age_skipped')} enrich_skipped={summary.get('enrich_skipped_budget')}",
        f"  bands: survivor={summary['survivors']} watch={summary['watch']} "
        f"set_aside={summary['set_asides']} (hard={summary['hard_set_asides']})"
        f" spread_non_hard={summary.get('score_spread_non_hard')}",
        f"  sticky lanes: {summary['lanes']}",
        "  top:",
    ]
    for t in summary.get("top") or []:
        lines.append(
            f"    {t['symbol']:12} score={t['score']:6} band={t['band']:10} hard={t['hard']}"
        )
    if summary.get("brief_path"):
        lines.append(f"  brief: {summary['brief_path']}")
    return "\n".join(lines)


def memo_for_mint(
    mint: str,
    offline: bool = False,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Score + write memo for a single mint (live or offline if fixture exists)."""
    root = repo_root()
    memos_dir = root / "data" / "memos"
    client = make_client(offline=offline, api_key=api_key)
    # Prefer token pools for best pool
    from .score import pool_metrics

    pools_data, as_of = client.token_pools(mint, page=1)
    pools = pools_data.get("data") if isinstance(pools_data, dict) else []
    if not isinstance(pools, list) or not pools:
        # try megafilter scan fallback — not ideal
        raise RuntimeError(f"No pools found for mint {mint}")

    best = max(pools, key=lambda p: float(pool_metrics(p).get("reserve_in_usd") or 0))
    info_attrs, holders, name, symbol = __import__(
        "radar.scout", fromlist=["enrich_token_safe"]
    ).enrich_token_safe(client, mint)

    result = score_token(
        mint=mint,
        symbol=symbol or "?",
        name=name or symbol or mint[:8],
        pool=best,
        info_attrs=info_attrs,
        holders_list=holders,
        cohort_stats=None,
    )
    state = CandidateState()
    pool_name = (best.get("attributes") or {}).get("name")
    paths = write_memo(
        result,
        client.citations,
        memos_dir,
        pool_name=pool_name,
        mode="offline" if offline else "live",
        captured_at=as_of,
    )
    rec = state.update_from_score(
        mint=result.mint,
        symbol=result.symbol,
        name=result.name,
        band=result.band,
        total=result.total,
        hard_set_aside=result.hard_set_aside,
        hard_rules=result.hard_rules,
        memo_path=str(paths["md"]),
    )
    state.save()
    write_memo(
        result,
        client.citations,
        memos_dir,
        state_rec=rec,
        pool_name=pool_name,
        mode="offline" if offline else "live",
        captured_at=as_of,
    )
    return {"result": result.to_dict(), "paths": {k: str(v) for k, v in paths.items() if k != "claims"}, "state": rec}
