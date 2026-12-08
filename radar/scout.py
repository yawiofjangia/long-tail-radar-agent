"""Megafilter + trending intake, age filter, ranked enrichment."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from .client import CoinGeckoClient
from .score import extract_mint_from_pool, pool_metrics


WSOL = "So11111111111111111111111111111111111111112"

# Default new-pool focus window
DEFAULT_MAX_AGE_DAYS = 14.0


def _parse_created(s: Any) -> Optional[datetime]:
    if not s or not isinstance(s, str):
        return None
    try:
        raw = s[:-1] + "+00:00" if s.endswith("Z") else s
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def _pool_age_days(pool: Dict[str, Any], now: Optional[datetime] = None) -> Optional[float]:
    attrs = pool.get("attributes") or {}
    dt = _parse_created(attrs.get("pool_created_at"))
    if dt is None:
        return None
    now = now or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0.0, (now - dt).total_seconds() / 86400.0)


def extract_candidates_from_pools(
    pools: List[Dict[str, Any]],
    source: str = "megafilter",
) -> List[Dict[str, Any]]:
    """Dedupe by mint; keep the pool with highest reserve_in_usd (tie-break volume)."""
    best: Dict[str, Dict[str, Any]] = {}
    for pool in pools:
        mint = extract_mint_from_pool(pool)
        if not mint or mint == WSOL:
            continue
        attrs = pool.get("attributes") or {}
        name = attrs.get("name") or ""
        symbol = name.split("/")[0].strip() if "/" in name else name
        metrics = pool_metrics(pool)
        reserve = metrics.get("reserve_in_usd") or 0.0
        volume = metrics.get("volume_h24") or 0.0
        prev = best.get(mint)
        replace = False
        if prev is None:
            replace = True
        else:
            prev_res = prev.get("reserve") or 0.0
            prev_vol = prev.get("volume_h24") or 0.0
            if reserve > prev_res or (reserve == prev_res and volume > prev_vol):
                replace = True
        if replace:
            best[mint] = {
                "mint": mint,
                "symbol": symbol,
                "name": symbol,
                "pool": pool,
                "reserve": reserve,
                "volume_h24": volume,
                "source": source,
                "pool_created_at": attrs.get("pool_created_at"),
            }
    return list(best.values())


# Back-compat alias
def extract_candidates_from_megafilter(pools: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return extract_candidates_from_pools(pools, source="megafilter")


def merge_candidates_by_mint(
    *groups: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Merge candidate groups; keep best reserve (tie-break volume) per mint."""
    best: Dict[str, Dict[str, Any]] = {}
    for group in groups:
        for c in group:
            mint = c.get("mint")
            if not mint:
                continue
            prev = best.get(mint)
            if prev is None:
                best[mint] = c
                continue
            res = float(c.get("reserve") or 0)
            vol = float(c.get("volume_h24") or 0)
            prev_res = float(prev.get("reserve") or 0)
            prev_vol = float(prev.get("volume_h24") or 0)
            if res > prev_res or (res == prev_res and vol > prev_vol):
                # preserve dual-source tag when both contributed
                sources = {prev.get("source"), c.get("source")}
                merged = dict(c)
                if len(sources - {None}) > 1:
                    merged["source"] = "megafilter+trending"
                best[mint] = merged
            else:
                if prev.get("source") != c.get("source") and c.get("source"):
                    prev = dict(prev)
                    prev["source"] = "megafilter+trending"
                    best[mint] = prev
    return list(best.values())


def filter_by_max_age(
    candidates: List[Dict[str, Any]],
    max_age_days: Optional[float],
    now: Optional[datetime] = None,
) -> Tuple[List[Dict[str, Any]], int]:
    """Drop pools older than max_age_days. None disables. Returns (kept, skipped)."""
    if max_age_days is None:
        return list(candidates), 0
    kept: List[Dict[str, Any]] = []
    skipped = 0
    for c in candidates:
        age = _pool_age_days(c["pool"], now=now)
        c["pool_age_days"] = age
        if age is None:
            # Unknown age: keep but flag — product prefers known-new
            kept.append(c)
            continue
        if age <= max_age_days:
            kept.append(c)
        else:
            skipped += 1
    return kept, skipped


def rank_for_enrichment(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Rank by reserve_in_usd desc, tie-break h24 volume desc."""
    return sorted(
        candidates,
        key=lambda c: (float(c.get("reserve") or 0), float(c.get("volume_h24") or 0)),
        reverse=True,
    )


def enrich_token_safe(
    client: CoinGeckoClient, mint: str
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Optional[str], Optional[str]]:
    """Fetch token info + top_holders. Returns (info_attrs, holders, name, symbol)."""
    info_attrs: Dict[str, Any] = {}
    holders: List[Dict[str, Any]] = []
    name: Optional[str] = None
    symbol: Optional[str] = None
    try:
        info_data, _ = client.token_info(mint)
        info_attrs = ((info_data or {}).get("data") or {}).get("attributes") or {}
        name = info_attrs.get("name") if isinstance(info_attrs.get("name"), str) else None
        symbol = info_attrs.get("symbol") if isinstance(info_attrs.get("symbol"), str) else None
    except Exception:
        info_attrs = {}
    try:
        holders_data, _ = client.top_holders(mint)
        h_attrs = ((holders_data or {}).get("data") or {}).get("attributes") or {}
        raw = h_attrs.get("holders") if isinstance(h_attrs, dict) else None
        holders = raw if isinstance(raw, list) else []
    except Exception:
        holders = []
    return info_attrs, holders, name, symbol


def scout_scan(
    client: CoinGeckoClient,
    pages: int = 1,
    enrich_cap: int = 12,
    max_age_days: Optional[float] = DEFAULT_MAX_AGE_DAYS,
    include_trending: bool = True,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Run discovery + ranked enrichment. Returns structured scan result.

    Intake: megafilter pages (prefer newer via sort=pool_created_at_desc when
    accepted) merged with trending_pools, deduped by mint. Client-side
    --max-age-days filter (default 14) applied at intake; None disables.
    Enrichment: top N by reserve_in_usd desc, tie-break h24 volume.
    """
    client.clear_citations()
    now = now or datetime.now(timezone.utc)
    all_pools: List[Dict[str, Any]] = []
    page_as_of: Optional[str] = None
    # Prefer newest pools server-side when the API accepts the sort key.
    # Client-side --max-age-days still applies regardless.
    use_sort = True
    megafilter_params: Dict[str, Any] = {
        "networks": "solana",
        "page": 1,
        "sort": "pool_created_at_desc",
    }

    for page in range(1, pages + 1):
        params: Dict[str, Any] = {"networks": "solana", "page": page}
        if use_sort:
            params["sort"] = "pool_created_at_desc"
        try:
            data, as_of = client.megafilter(**params)
        except Exception:
            if use_sort:
                use_sort = False
                megafilter_params = {"networks": "solana", "page": 1}
                params = {"networks": "solana", "page": page}
                data, as_of = client.megafilter(**params)
            else:
                raise
        megafilter_params = {k: v for k, v in params.items()}
        page_as_of = as_of
        pools = data.get("data") if isinstance(data, dict) else []
        if isinstance(pools, list):
            all_pools.extend(pools)

    mega_cands = extract_candidates_from_pools(all_pools, source="megafilter")

    trending_pools: List[Dict[str, Any]] = []
    trending_as_of: Optional[str] = None
    if include_trending:
        try:
            tdata, trending_as_of = client.trending_pools(network="solana", page=1)
            raw = tdata.get("data") if isinstance(tdata, dict) else []
            if isinstance(raw, list):
                trending_pools = raw
        except Exception:
            trending_pools = []

    trend_cands = extract_candidates_from_pools(trending_pools, source="trending")
    merged = merge_candidates_by_mint(mega_cands, trend_cands)

    before_age = len(merged)
    candidates, age_skipped = filter_by_max_age(merged, max_age_days, now=now)
    candidates = rank_for_enrichment(candidates)

    enriched: List[Dict[str, Any]] = []
    to_enrich = candidates[:enrich_cap]
    skipped_budget = max(0, len(candidates) - len(to_enrich))
    if skipped_budget:
        print(
            f"[radar] enrich budget: enriching {len(to_enrich)}/{len(candidates)} "
            f"(skipped {skipped_budget} for budget)"
        )
    if age_skipped:
        print(
            f"[radar] age filter: kept {len(candidates)}/{before_age} "
            f"(skipped {age_skipped} older than {max_age_days}d)"
        )

    for c in to_enrich:
        info_attrs, holders, name, symbol = enrich_token_safe(client, c["mint"])
        if name:
            c["name"] = name
        if symbol:
            c["symbol"] = symbol
        c["info_attrs"] = info_attrs
        c["holders"] = holders
        c["enriched"] = True
        enriched.append(c)

    for c in candidates[enrich_cap:]:
        c["info_attrs"] = {}
        c["holders"] = []
        c["enriched"] = False

    intake_params = {
        "megafilter": {k: v for k, v in megafilter_params.items() if v is not None},
        "trending": {"network": "solana", "page": 1} if include_trending else None,
        "max_age_days": max_age_days,
    }

    return {
        "pools_raw": len(all_pools) + len(trending_pools),
        "pools_megafilter": len(all_pools),
        "pools_trending": len(trending_pools),
        "unique_mints": len(candidates),
        "unique_before_age_filter": before_age,
        "age_skipped": age_skipped,
        "enriched_count": len(enriched),
        "enrich_skipped_budget": skipped_budget,
        "candidates": candidates,
        "enriched": enriched,
        "as_of": page_as_of or trending_as_of,
        "intake_params": intake_params,
        "citations": [c.to_dict() for c in client.citations],
    }
