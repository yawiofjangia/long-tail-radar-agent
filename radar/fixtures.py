"""Fixture capture and offline replay for the Radar pipeline."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_fixtures_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "fixtures"


def _safe_key(endpoint: str, params: Dict[str, Any]) -> str:
    raw = endpoint + "?" + json.dumps(params, sort_keys=True, default=str)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", endpoint.strip("/"))[:80]
    page = params.get("page")
    mint = params.get("mint") or ""
    extra = ""
    if mint:
        extra += f"_mint_{str(mint)[:12]}"
    if page is not None:
        extra += f"_p{page}"
    return f"{slug}{extra}_{digest}"


class FixtureStore:
    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root) if root else default_fixtures_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.meta_path = self.root / "meta.json"
        self._index: Dict[str, str] = {}
        self._meta: Dict[str, Any] = {"captured_at": None, "files": {}}
        self._load_meta()

    def _load_meta(self) -> None:
        if self.meta_path.is_file():
            try:
                self._meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
                self._index = {
                    k: v["file"] for k, v in (self._meta.get("files") or {}).items()
                }
            except (OSError, json.JSONDecodeError):
                pass

    def save_meta(self) -> None:
        self.meta_path.write_text(
            json.dumps(self._meta, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    @property
    def captured_at(self) -> Optional[str]:
        return self._meta.get("captured_at")

    def store(self, endpoint: str, params: Dict[str, Any], payload: Any, as_of: str) -> Path:
        key = _safe_key(endpoint, params)
        fname = f"{key}.json"
        path = self.root / fname
        # Sanitize: never persist API keys
        wrapped = {
            "_endpoint": endpoint,
            "_params": params,
            "_captured_at": as_of,
            **(payload if isinstance(payload, dict) else {"data": payload}),
        }
        text = json.dumps(wrapped, indent=2, sort_keys=True)
        # belt-and-suspenders: redact anything that looks like our header key pattern
        text = re.sub(
            r"(?i)(api[_-]?key|x-cg-pro-api-key)\s*[\"':=\s]+\s*[\"']?[A-Za-z0-9_\-]{16,}[\"']?",
            r"\1=REDACTED",
            text,
        )
        path.write_text(text + "\n", encoding="utf-8")
        self._index[key] = fname
        self._meta["captured_at"] = as_of
        self._meta.setdefault("files", {})[key] = {
            "file": fname,
            "endpoint": endpoint,
            "params": params,
            "captured_at": as_of,
        }
        self.save_meta()
        return path

    def clear_token_fixtures(self) -> None:
        """Remove prior token info/holders fixtures so re-record stays honest."""
        keep_endpoints = {
            "/onchain/pools/megafilter",
            "/onchain/networks/solana/trending_pools",
        }
        files = dict(self._meta.get("files") or {})
        for key, meta in list(files.items()):
            ep = meta.get("endpoint") or ""
            if ep in keep_endpoints:
                continue
            fname = meta.get("file")
            if fname:
                path = self.root / fname
                if path.is_file():
                    path.unlink()
            files.pop(key, None)
            self._index.pop(key, None)
        self._meta["files"] = files
        self.save_meta()

    def load(self, endpoint: str, params: Dict[str, Any]) -> Any:
        key = _safe_key(endpoint, params)
        # Direct index hit
        fname = self._index.get(key)
        if fname and (self.root / fname).is_file():
            return json.loads((self.root / fname).read_text(encoding="utf-8"))

        # Fuzzy: match endpoint + overlapping params (mint/page/networks)
        # Extra request-only keys (e.g. sort) do not block a hit.
        for meta in (self._meta.get("files") or {}).values():
            if meta.get("endpoint") != endpoint:
                continue
            mp = meta.get("params") or {}
            ok = True
            for k, v in params.items():
                if k in mp and str(mp[k]) != str(v):
                    ok = False
                    break
            if ok and meta.get("file"):
                path = self.root / meta["file"]
                if path.is_file():
                    return json.loads(path.read_text(encoding="utf-8"))

        # Last resort: scan files for matching _endpoint
        for path in sorted(self.root.glob("*.json")):
            if path.name == "meta.json":
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if data.get("_endpoint") != endpoint:
                continue
            mp = data.get("_params") or {}
            ok = True
            for k, v in params.items():
                if k in mp and str(mp[k]) != str(v):
                    ok = False
                    break
            if ok:
                return data

        raise FileNotFoundError(
            f"No fixture for endpoint={endpoint!r} params={params!r}. "
            "Run: python3 -m radar record-fixtures"
        )


def record_fixtures(
    client: Any,
    pages: int = 1,
    enrich_cap: int = 12,
    fixtures_dir: Optional[Path] = None,
    max_age_days: Optional[float] = 14.0,
) -> Dict[str, Any]:
    """Hit live API and dump sanitized fixtures for offline replay.

    Mirrors scout intake: megafilter (+ optional sort) + trending_pools,
    age filter, then enrich top N by reserve (tie-break volume).
    """
    from .scout import (
        extract_candidates_from_pools,
        filter_by_max_age,
        merge_candidates_by_mint,
        rank_for_enrichment,
    )

    store = FixtureStore(fixtures_dir)
    store.clear_token_fixtures()
    captured_at = _utc_now()
    summary: Dict[str, Any] = {
        "captured_at": captured_at,
        "pages": pages,
        "max_age_days": max_age_days,
        "pools": 0,
        "pools_trending": 0,
        "tokens_enriched": 0,
        "files": [],
    }

    all_pools: List[Dict[str, Any]] = []
    use_sort = True
    for page in range(1, pages + 1):
        params: Dict[str, Any] = {"networks": "solana", "page": page}
        if use_sort:
            params["sort"] = "pool_created_at_desc"
        try:
            data, as_of = client.megafilter(**params)
        except Exception:
            use_sort = False
            params = {"networks": "solana", "page": page}
            data, as_of = client.megafilter(**params)
        # Store under the params actually used (and also plain page key for offline fuzzy)
        path = store.store("/onchain/pools/megafilter", params, data, as_of)
        summary["files"].append(str(path.name))
        if "sort" in params:
            # Also store without sort so offline replay without sort still hits
            path2 = store.store(
                "/onchain/pools/megafilter",
                {"networks": "solana", "page": page},
                data,
                as_of,
            )
            summary["files"].append(str(path2.name))
        pools = data.get("data") if isinstance(data, dict) else []
        if isinstance(pools, list):
            all_pools.extend(pools)
            summary["pools"] += len(pools)

    trending_pools: List[Dict[str, Any]] = []
    try:
        data, as_of = client.trending_pools(network="solana", page=1)
        path = store.store(
            "/onchain/networks/solana/trending_pools",
            {"page": 1},
            data,
            as_of,
        )
        summary["files"].append(str(path.name))
        raw = data.get("data") if isinstance(data, dict) else []
        if isinstance(raw, list):
            trending_pools = raw
            summary["pools_trending"] = len(trending_pools)
    except Exception as e:  # noqa: BLE001 — recording should be best-effort
        summary["trending_error"] = type(e).__name__

    mega_cands = extract_candidates_from_pools(all_pools, source="megafilter")
    trend_cands = extract_candidates_from_pools(trending_pools, source="trending")
    merged = merge_candidates_by_mint(mega_cands, trend_cands)
    filtered, age_skipped = filter_by_max_age(merged, max_age_days)
    candidates = rank_for_enrichment(filtered)
    summary["unique_before_age"] = len(merged)
    summary["age_skipped"] = age_skipped
    summary["unique_after_age"] = len(candidates)

    enriched = 0
    for c in candidates[:enrich_cap]:
        mint = c["mint"]
        try:
            data, as_of = client.token_info(mint)
            path = store.store(
                f"/onchain/networks/solana/tokens/{mint}/info",
                {},
                data,
                as_of,
            )
            summary["files"].append(str(path.name))
        except Exception as e:  # noqa: BLE001
            summary.setdefault("errors", []).append(
                {"mint": mint, "endpoint": "info", "error": type(e).__name__}
            )
            continue
        try:
            data, as_of = client.top_holders(mint)
            path = store.store(
                f"/onchain/networks/solana/tokens/{mint}/top_holders",
                {},
                data,
                as_of,
            )
            summary["files"].append(str(path.name))
            enriched += 1
        except Exception as e:  # noqa: BLE001
            summary.setdefault("errors", []).append(
                {"mint": mint, "endpoint": "top_holders", "error": type(e).__name__}
            )
    summary["tokens_enriched"] = enriched
    store._meta["captured_at"] = captured_at
    store._meta["summary"] = {
        "pages": pages,
        "pools": summary["pools"],
        "pools_trending": summary["pools_trending"],
        "tokens_enriched": enriched,
        "max_age_days": max_age_days,
        "age_skipped": age_skipped,
        "unique_after_age": len(candidates),
    }
    store.save_meta()
    return summary
