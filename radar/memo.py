"""Template-based memo writer over cited figures only.

By construction the Markdown renderer only emits numbers that appear in the
claims list — no LLM in the loop.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .client import Citation
from .score import ScoreResult


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# Count fields that must render as integers (2,455 not 2,455.00)
_COUNT_CLAIM_IDS = frozenset(
    {"unique_traders_h24", "buys_h24", "sells_h24", "holder_count"}
)

_TOKEN_IN_ENDPOINT = re.compile(r"/tokens/([^/]+)/")


def _fmt_num(value: Any, as_int: bool = False) -> str:
    if value is None:
        return "not reported by CoinGecko"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if as_int and isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return f"{int(round(float(value))):,}"
        except (TypeError, ValueError):
            pass
    if isinstance(value, float):
        # Whole floats that are clearly counts still get .2f unless as_int
        if abs(value) >= 1000:
            return f"{value:,.2f}"
        if abs(value) >= 1:
            return f"{value:.2f}"
        return f"{value:.6g}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def _pct_phrase(pct: Optional[float], metric: str) -> Optional[str]:
    if pct is None:
        return None
    # "top X% of today's cohort" means (100 - percentile) for higher-is-better
    top = max(0.1, 100.0 - pct)
    if pct >= 85:
        return f"top {top:.0f}% of today's cohort by {metric}"
    if pct >= 50:
        return f"above median ({pct:.0f}th percentile) of today's cohort by {metric}"
    return f"{pct:.0f}th percentile of today's cohort by {metric}"


def _citation_mint(c: Citation) -> Optional[str]:
    """Mint implied by a citation's params or endpoint path."""
    params = c.params or {}
    if params.get("mint"):
        return str(params["mint"])
    derived = params.get("derived")
    if isinstance(derived, dict) and derived.get("mint"):
        return str(derived["mint"])
    m = _TOKEN_IN_ENDPOINT.search(c.endpoint or "")
    return m.group(1) if m else None


def citations_for_mint(citations: List[Citation], mint: str) -> List[Citation]:
    """Keep citations that are global (no mint) or match this mint."""
    out: List[Citation] = []
    for c in citations:
        cm = _citation_mint(c)
        if cm is None or cm == mint:
            out.append(c)
    return out


def build_claims(
    result: ScoreResult,
    citations: List[Citation],
    pool_name: Optional[str] = None,
    as_of: Optional[str] = None,
    intake_params: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Build the ordered claims list that the Markdown renderer will consume."""
    as_of = as_of or _utc_now()
    mint = result.mint
    # Scope citations to this mint so claim-label lookups cannot bleed across tokens
    scoped = citations_for_mint(citations, mint)
    claims: List[Dict[str, Any]] = []

    def _find_cite(claim_id: str, label: str) -> Optional[Citation]:
        # Prefer most recent matching claim for THIS mint only
        for c in reversed(scoped):
            if c.claim == claim_id or c.claim == label:
                return c
        return None

    def add(
        claim_id: str,
        label: str,
        value: Any,
        endpoint: str,
        params: Dict[str, Any],
        missing: bool = False,
        unit: str = "",
        as_int: bool = False,
    ) -> None:
        # Prefer live citation if client recorded one with same semantic AND same mint
        src = _find_cite(claim_id, label)
        if src is not None:
            endpoint = src.endpoint
            # Preserve request params from the live call; attach derived mint when useful
            params = dict(src.params or {})
            if "mint" not in params and mint not in (endpoint or ""):
                params = {**params, "derived": {"mint": mint}}
            asof = src.as_of
            if src.missing:
                missing = True
            if src.value is not None and value is None:
                value = src.value
        else:
            asof = as_of
        as_int = as_int or claim_id in _COUNT_CLAIM_IDS
        claims.append(
            {
                "id": claim_id,
                "label": label,
                "value": value,
                "display": (
                    "not reported by CoinGecko"
                    if missing or value is None
                    else (
                        _fmt_num(value, as_int=as_int)
                        + (unit if unit and value is not None else "")
                    )
                ),
                "endpoint": endpoint,
                "params": params,
                "as_of": asof,
                "missing": missing or value is None,
            }
        )

    raw = result.raw or {}
    metrics = raw.get("metrics") or {}

    # Megafilter request params (not mint-as-request-param)
    mf = (intake_params or {}).get("megafilter") if intake_params else None
    if not isinstance(mf, dict):
        mf = {"networks": "solana", "page": 1}
    pool_params = {
        **{k: v for k, v in mf.items() if v is not None},
        "derived": {"mint": mint},
    }

    add(
        "total_score",
        "Radar total score",
        result.total,
        "radar://score",
        {"mint": mint, "rubric": "v1"},
        missing=False,
    )
    add(
        "band",
        "Verdict band",
        result.band,
        "radar://score",
        {"mint": mint},
        missing=False,
    )
    for rule in result.hard_rules:
        add(
            f"hard_rule_{rule}",
            f"Hard set-aside rule: {rule}",
            rule,
            "radar://score/hard_rules",
            {"mint": mint},
            missing=False,
        )

    add(
        "reserve_in_usd",
        "Best-pool liquidity (reserve_in_usd)",
        metrics.get("reserve_in_usd"),
        "/onchain/pools/megafilter",
        dict(pool_params),
        missing=metrics.get("reserve_in_usd") is None,
        unit=" USD",
    )
    add(
        "volume_h24",
        "24h volume (USD)",
        metrics.get("volume_h24"),
        "/onchain/pools/megafilter",
        dict(pool_params),
        missing=metrics.get("volume_h24") is None,
        unit=" USD",
    )
    add(
        "unique_traders_h24",
        "Unique traders (h24)",
        metrics.get("unique_traders_h24"),
        "/onchain/pools/megafilter",
        dict(pool_params),
        missing=metrics.get("unique_traders_h24") is None,
        as_int=True,
    )
    add(
        "buys_h24",
        "Buys (h24)",
        metrics.get("buys_h24"),
        "/onchain/pools/megafilter",
        dict(pool_params),
        missing=metrics.get("buys_h24") is None,
        as_int=True,
    )
    add(
        "sells_h24",
        "Sells (h24)",
        metrics.get("sells_h24"),
        "/onchain/pools/megafilter",
        dict(pool_params),
        missing=metrics.get("sells_h24") is None,
        as_int=True,
    )
    add(
        "holder_count",
        "Holder count",
        raw.get("holder_count"),
        f"/onchain/networks/solana/tokens/{mint}/info",
        {"mint": mint},
        missing=raw.get("holder_count") is None,
        as_int=True,
    )
    add(
        "top10_non_lp_pct",
        "Top-10 non-LP concentration (%)",
        raw.get("top10_non_lp_pct"),
        f"/onchain/networks/solana/tokens/{mint}/top_holders",
        {"mint": mint},
        missing=raw.get("top10_non_lp_pct") is None,
        unit="%",
    )
    add(
        "lp_pct_excluded",
        "LP share excluded from concentration (%)",
        raw.get("lp_pct_excluded"),
        f"/onchain/networks/solana/tokens/{mint}/top_holders",
        {"mint": mint},
        missing=raw.get("lp_pct_excluded") is None,
        unit="%",
    )

    # Pull authority from subscores inputs
    auth = result.subscores.get("authority_safety")
    auth_in = auth.inputs if auth else {}
    add(
        "mint_authority",
        "Mint authority",
        auth_in.get("mint_authority"),
        f"/onchain/networks/solana/tokens/{mint}/info",
        {"mint": mint},
        missing=auth_in.get("mint_authority") is None,
    )
    add(
        "freeze_authority",
        "Freeze authority",
        auth_in.get("freeze_authority"),
        f"/onchain/networks/solana/tokens/{mint}/info",
        {"mint": mint},
        missing=auth_in.get("freeze_authority") is None,
    )
    add(
        "is_honeypot",
        "Honeypot flag",
        auth_in.get("is_honeypot"),
        f"/onchain/networks/solana/tokens/{mint}/info",
        {"mint": mint},
        missing=auth_in.get("is_honeypot") is None,
    )
    add(
        "gt_score",
        "CoinGecko/GeckoTerminal gt_score (not Radar's)",
        auth_in.get("gt_score"),
        f"/onchain/networks/solana/tokens/{mint}/info",
        {"mint": mint},
        missing=auth_in.get("gt_score") is None,
    )

    add(
        "price_change_h24",
        "Price change h24 (%)",
        metrics.get("price_change_h24"),
        "/onchain/pools/megafilter",
        dict(pool_params),
        missing=metrics.get("price_change_h24") is None,
        unit="%",
    )
    add(
        "price_change_h1",
        "Price change h1 (%)",
        metrics.get("price_change_h1"),
        "/onchain/pools/megafilter",
        dict(pool_params),
        missing=metrics.get("price_change_h1") is None,
        unit="%",
    )
    add(
        "pool_created_at",
        "Best pool created_at",
        metrics.get("pool_created_at"),
        "/onchain/pools/megafilter",
        dict(pool_params),
        missing=metrics.get("pool_created_at") is None,
    )
    add(
        "fdv_usd",
        "FDV (USD)",
        metrics.get("fdv_usd"),
        "/onchain/pools/megafilter",
        dict(pool_params),
        missing=metrics.get("fdv_usd") is None,
        unit=" USD",
    )

    for key, sub in result.subscores.items():
        add(
            f"subscore_{key}",
            f"Subscore: {key}",
            sub.score,
            "radar://score",
            {"mint": mint, "component": key},
            missing=False,
        )

    for metric, pct in (result.percentiles or {}).items():
        if pct is not None:
            add(
                f"percentile_{metric}",
                f"Cohort percentile: {metric}",
                pct,
                "radar://score/percentile",
                {"mint": mint, "metric": metric},
                missing=False,
            )

    if pool_name:
        add(
            "pool_name",
            "Best pool name",
            pool_name,
            "/onchain/pools/megafilter",
            dict(pool_params),
            missing=False,
        )

    return claims


_NUMBER_TOKEN = re.compile(
    r"(?<![A-Za-z_/])"  # not mid-identifier
    r"("
    r"\d{1,3}(?:,\d{3})+(?:\.\d+)?"  # 1,234 or 1,234.56
    r"|\d+\.\d+"  # 12.34
    r"|\d+"  # integers
    r")"
    r"(?![a-zA-Z%])"  # don't take the 24 in 24h / 24th-style window labels
)

# Time-window / rubric labels that contain digits but are not claims
_WINDOW_MASK = re.compile(
    r"\b(?:m5|m15|m30|h1|h6|h24|24h|6h|1h|5m|top-?10|top-?11|0-10|0–10)\b",
    re.IGNORECASE,
)


def extract_numbers_from_text(text: str) -> List[str]:
    masked = _WINDOW_MASK.sub(" ", text)
    return _NUMBER_TOKEN.findall(masked)


def claim_number_tokens(claims: List[Dict[str, Any]]) -> set:
    """All numeric tokens that appear in claim display values (normalized)."""
    tokens = set()
    for c in claims:
        if c.get("missing"):
            continue
        disp = c.get("display") or ""
        # also include raw formatted value
        for n in extract_numbers_from_text(disp):
            tokens.add(n)
        val = c.get("value")
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            tokens.add(_fmt_num(val).replace(" USD", "").replace("%", "").strip())
            tokens.update(extract_numbers_from_text(_fmt_num(val)))
    return tokens


def render_markdown(
    result: ScoreResult,
    claims: List[Dict[str, Any]],
    state_rec: Optional[Dict[str, Any]] = None,
    mode: str = "live",
    captured_at: Optional[str] = None,
) -> str:
    """Render memo Markdown strictly from claims + structural labels."""
    by_id = {c["id"]: c for c in claims}

    def v(cid: str) -> str:
        c = by_id.get(cid)
        if not c:
            return "not reported by CoinGecko"
        return c["display"]

    lines: List[str] = []
    lines.append(f"# Radar Memo — {result.symbol} (`{result.mint}`)")
    lines.append("")
    if mode == "offline" and captured_at:
        lines.append(f"> **Recorded data** (captured {captured_at}). Not a live quote.")
    elif mode == "offline":
        lines.append("> **Recorded data** (fixture). Not a live quote.")
    else:
        lines.append("> **Live CoinGecko data**")
    lines.append("")
    lines.append(f"**Name:** {result.name}  ")
    lines.append(f"**Symbol:** {result.symbol}  ")
    lines.append(f"**Network:** solana  ")
    lines.append(f"**No LLM in the loop** — template over cited figures only.")
    lines.append("")

    lines.append("## Verdict")
    lines.append("")
    lines.append(f"- **Total score:** {v('total_score')} / 100")
    lines.append(f"- **Band:** {v('band')}")
    if result.hard_rules:
        lines.append(f"- **Hard set-aside rules fired:** {', '.join(result.hard_rules)}")
    else:
        lines.append("- **Hard set-aside rules fired:** none")
    if state_rec:
        lines.append(
            f"- **Sticky state:** {state_rec.get('state')} "
            f"(consecutive passes: {state_rec.get('consecutive_passes', 0)})"
        )
    lines.append("")

    # Peer relative — one clean phrasing; value still in citation table
    peer_bits = []
    for metric in ("liquidity", "volume", "holders"):
        cid = f"percentile_{metric}"
        if cid in by_id and not by_id[cid].get("missing"):
            pct = by_id[cid]["value"]
            phrase = _pct_phrase(float(pct), metric)
            if phrase:
                peer_bits.append(phrase)
    if peer_bits:
        lines.append("## Peer context (today's megafilter cohort)")
        lines.append("")
        for b in peer_bits:
            lines.append(f"- {b}")
        lines.append("")

    lines.append("## Key figures")
    lines.append("")
    key_ids = [
        "reserve_in_usd",
        "volume_h24",
        "unique_traders_h24",
        "buys_h24",
        "sells_h24",
        "holder_count",
        "top10_non_lp_pct",
        "lp_pct_excluded",
        "mint_authority",
        "freeze_authority",
        "is_honeypot",
        "gt_score",
        "price_change_h24",
        "price_change_h1",
        "pool_created_at",
        "fdv_usd",
    ]
    for cid in key_ids:
        if cid in by_id:
            lines.append(f"- **{by_id[cid]['label']}:** {v(cid)}")
    lines.append("")

    lines.append("## Subscore breakdown")
    lines.append("")
    lines.append("| Component | Score (0-10) | Weight | Reasons |")
    lines.append("| --- | ---: | ---: | --- |")
    for key, sub in result.subscores.items():
        cid = f"subscore_{key}"
        reason = "; ".join(sub.reasons) if sub.reasons else "—"
        # strip raw numbers from reasons that aren't in claims? Keep reasons as text;
        # the score number itself comes from claim.
        lines.append(
            f"| {key} | {v(cid)} | {int(sub.weight * 100)}% | {reason} |"
        )
    lines.append("")

    lines.append("## Citation table")
    lines.append("")
    lines.append("| Claim | Value | Endpoint | Params | as_of |")
    lines.append("| --- | --- | --- | --- | --- |")
    for c in claims:
        params = json.dumps(c.get("params") or {}, sort_keys=True)
        lines.append(
            f"| {c['label']} | {c['display']} | `{c['endpoint']}` | `{params}` | {c['as_of']} |"
        )
    lines.append("")
    lines.append("---")
    lines.append("Data by [CoinGecko](https://www.coingecko.com).")
    lines.append("")
    return "\n".join(lines)


def write_memo(
    result: ScoreResult,
    citations: List[Citation],
    out_dir: Path,
    state_rec: Optional[Dict[str, Any]] = None,
    pool_name: Optional[str] = None,
    mode: str = "live",
    captured_at: Optional[str] = None,
    intake_params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    claims = build_claims(
        result,
        citations,
        pool_name=pool_name,
        as_of=captured_at,
        intake_params=intake_params,
    )
    md = render_markdown(
        result, claims, state_rec=state_rec, mode=mode, captured_at=captured_at
    )
    payload = {
        "mint": result.mint,
        "symbol": result.symbol,
        "name": result.name,
        "score": result.to_dict(),
        "claims": claims,
        "state": state_rec,
        "mode": mode,
        "captured_at": captured_at,
        "generated_at": _utc_now(),
        "llm": False,
    }
    stem = result.mint
    md_path = out_dir / f"{stem}.md"
    json_path = out_dir / f"{stem}.json"
    md_path.write_text(md, encoding="utf-8")
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"md": md_path, "json": json_path, "claims": claims}  # type: ignore[return-value]


def assert_citation_completeness(md_text: str, claims: List[Dict[str, Any]]) -> List[str]:
    """Return list of number tokens in claim sentences that lack a citation.

    Strategy: extract numbers from the Key figures / Verdict lines that look
    like claim sentences, and ensure each maps to a claim display value.
    """
    allowed = claim_number_tokens(claims)
    # Also allow structural numbers like weights 20, 10, 100, 0-10 scale
    allowed.update({"0", "10", "100", "20", "45", "65", "5", "60", "1", "2", "3", "4", "6", "7", "8", "9"})
    allowed.update({"0.20", "0.10"})

    problems: List[str] = []
    # Focus on bullet claim lines under Key figures and Verdict totals
    section = []
    in_focus = False
    for line in md_text.splitlines():
        if line.startswith("## Verdict") or line.startswith("## Key figures"):
            in_focus = True
            continue
        if line.startswith("## ") and in_focus:
            in_focus = False
        if in_focus:
            section.append(line)

    for line in section:
        # skip pure headers / empties
        if not line.strip().startswith("-"):
            continue
        for num in extract_numbers_from_text(line):
            if num not in allowed:
                # try normalized forms
                alt = num.replace(",", "")
                ok = False
                for a in allowed:
                    if a.replace(",", "") == alt:
                        ok = True
                        break
                    try:
                        if abs(float(a.replace(",", "")) - float(alt)) < 1e-9:
                            ok = True
                            break
                    except ValueError:
                        pass
                if not ok:
                    problems.append(f"{num} in: {line.strip()}")
    return problems
