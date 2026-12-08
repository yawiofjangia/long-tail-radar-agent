"""CoinGecko Pro API client with citation capture on every call."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


PRO_BASE = "https://pro-api.coingecko.com/api/v3"
DEFAULT_TIMEOUT = 30
MAX_RETRIES = 5
BACKOFF_BASE = 1.5


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_api_key(explicit: Optional[str] = None) -> Optional[str]:
    """Resolve API key from env or sibling key files. Never prints the key."""
    if explicit:
        return explicit.strip()
    env = os.environ.get("COINGECKO_API_KEY", "").strip()
    if env:
        return env
    here = Path(__file__).resolve().parent.parent  # radar-agent/
    candidates = [
        here / "coingecko-api-key",
        here.parent / "coingecko-api-key",  # workspace root
        Path.cwd() / "coingecko-api-key",
        Path.cwd().parent / "coingecko-api-key",
    ]
    for path in candidates:
        try:
            if path.is_file():
                text = path.read_text(encoding="utf-8").strip()
                if text:
                    return text
        except OSError:
            continue
    return None


class Citation:
    """One sourced figure: claim label, value, endpoint, params, as_of."""

    __slots__ = ("claim", "value", "endpoint", "params", "as_of", "missing")

    def __init__(
        self,
        claim: str,
        value: Any,
        endpoint: str,
        params: Dict[str, Any],
        as_of: str,
        missing: bool = False,
    ) -> None:
        self.claim = claim
        self.value = value
        self.endpoint = endpoint
        self.params = dict(params) if params else {}
        self.as_of = as_of
        self.missing = missing

    def to_dict(self) -> Dict[str, Any]:
        return {
            "claim": self.claim,
            "value": self.value,
            "endpoint": self.endpoint,
            "params": self.params,
            "as_of": self.as_of,
            "missing": self.missing,
        }


class CoinGeckoClient:
    """HTTP client for CoinGecko Pro onchain endpoints with citation log."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = PRO_BASE,
        timeout: float = DEFAULT_TIMEOUT,
        offline: bool = False,
        fixture_store: Optional[Any] = None,
    ) -> None:
        self.api_key = resolve_api_key(api_key) if not offline else None
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.offline = offline
        self.fixture_store = fixture_store
        self.citations: List[Citation] = []
        self._last_status: Optional[int] = None
        if not offline and not self.api_key:
            raise RuntimeError(
                "COINGECKO_API_KEY not set and no coingecko-api-key file found. "
                "Copy .env.example or place the key file next to the repo."
            )

    def clear_citations(self) -> None:
        self.citations.clear()

    def cite(
        self,
        claim: str,
        value: Any,
        endpoint: str,
        params: Dict[str, Any],
        as_of: Optional[str] = None,
        missing: bool = False,
    ) -> Citation:
        c = Citation(
            claim=claim,
            value=value,
            endpoint=endpoint,
            params=params,
            as_of=as_of or _utc_now(),
            missing=missing,
        )
        self.citations.append(c)
        return c

    def _fixture_get(self, endpoint: str, params: Dict[str, Any]) -> Any:
        if self.fixture_store is None:
            raise RuntimeError("Offline mode requires a fixture store")
        return self.fixture_store.load(endpoint, params)

    def _live_get(self, endpoint: str, params: Dict[str, Any]) -> Tuple[Any, str]:
        qs = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        path = endpoint if endpoint.startswith("/") else f"/{endpoint}"
        url = f"{self.base_url}{path}"
        if qs:
            url = f"{url}?{qs}"
        headers = {
            "Accept": "application/json",
            "User-Agent": "RadarAgent/1.0 (Solana long-tail scout)",
            "x-cg-pro-api-key": self.api_key or "",
        }
        last_err: Optional[Exception] = None
        for attempt in range(MAX_RETRIES):
            req = urllib.request.Request(url, headers=headers, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    self._last_status = resp.status
                    body = resp.read().decode("utf-8")
                    as_of = _utc_now()
                    return json.loads(body), as_of
            except urllib.error.HTTPError as e:
                self._last_status = e.code
                last_err = e
                if e.code == 429:
                    sleep_s = BACKOFF_BASE ** (attempt + 1)
                    time.sleep(sleep_s)
                    continue
                if e.code >= 500 and attempt < MAX_RETRIES - 1:
                    time.sleep(BACKOFF_BASE ** (attempt + 1))
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
                last_err = e
                if attempt < MAX_RETRIES - 1:
                    time.sleep(BACKOFF_BASE ** (attempt + 1))
                    continue
                raise
        raise RuntimeError(f"CoinGecko request failed after retries: {last_err}")

    def get(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> Tuple[Any, str]:
        params = dict(params or {})
        if self.offline:
            payload = self._fixture_get(endpoint, params)
            as_of = payload.get("_captured_at") if isinstance(payload, dict) else None
            if isinstance(payload, dict) and "data" in payload:
                # strip meta used only by fixtures
                data = {k: v for k, v in payload.items() if not k.startswith("_")}
                return data, as_of or payload.get("_captured_at") or _utc_now()
            return payload, as_of or _utc_now()
        return self._live_get(endpoint, params)

    # --- Typed endpoint helpers -------------------------------------------------

    def megafilter(
        self,
        networks: str = "solana",
        page: int = 1,
        **extra: Any,
    ) -> Tuple[Any, str]:
        params: Dict[str, Any] = {"networks": networks, "page": page}
        params.update(extra)
        endpoint = "/onchain/pools/megafilter"
        data, as_of = self.get(endpoint, params)
        pools = data.get("data") if isinstance(data, dict) else None
        self.cite(
            claim=f"megafilter page {page} pool count",
            value=len(pools) if isinstance(pools, list) else None,
            endpoint=endpoint,
            params=params,
            as_of=as_of,
            missing=not isinstance(pools, list),
        )
        return data, as_of

    def token_info(self, mint: str, network: str = "solana") -> Tuple[Any, str]:
        endpoint = f"/onchain/networks/{network}/tokens/{mint}/info"
        params: Dict[str, Any] = {}
        data, as_of = self.get(endpoint, params)
        attrs = ((data or {}).get("data") or {}).get("attributes") or {}
        self.cite(
            claim="mint_authority",
            value=attrs.get("mint_authority"),
            endpoint=endpoint,
            params={"mint": mint, "network": network},
            as_of=as_of,
            missing="mint_authority" not in attrs,
        )
        self.cite(
            claim="freeze_authority",
            value=attrs.get("freeze_authority"),
            endpoint=endpoint,
            params={"mint": mint, "network": network},
            as_of=as_of,
            missing="freeze_authority" not in attrs,
        )
        self.cite(
            claim="is_honeypot",
            value=attrs.get("is_honeypot"),
            endpoint=endpoint,
            params={"mint": mint, "network": network},
            as_of=as_of,
            missing="is_honeypot" not in attrs,
        )
        holders = attrs.get("holders") or {}
        self.cite(
            claim="holders.count",
            value=holders.get("count") if isinstance(holders, dict) else None,
            endpoint=endpoint,
            params={"mint": mint, "network": network},
            as_of=as_of,
            missing=not isinstance(holders, dict) or "count" not in holders,
        )
        return data, as_of

    def top_holders(self, mint: str, network: str = "solana") -> Tuple[Any, str]:
        endpoint = f"/onchain/networks/{network}/tokens/{mint}/top_holders"
        params: Dict[str, Any] = {}
        data, as_of = self.get(endpoint, params)
        attrs = ((data or {}).get("data") or {}).get("attributes") or {}
        holders = attrs.get("holders") if isinstance(attrs, dict) else None
        self.cite(
            claim="top_holders.count",
            value=len(holders) if isinstance(holders, list) else None,
            endpoint=endpoint,
            params={"mint": mint, "network": network},
            as_of=as_of,
            missing=not isinstance(holders, list),
        )
        return data, as_of

    def token_pools(self, mint: str, network: str = "solana", page: int = 1) -> Tuple[Any, str]:
        endpoint = f"/onchain/networks/{network}/tokens/{mint}/pools"
        params: Dict[str, Any] = {"page": page}
        data, as_of = self.get(endpoint, params)
        pools = data.get("data") if isinstance(data, dict) else None
        self.cite(
            claim="token_pools.count",
            value=len(pools) if isinstance(pools, list) else None,
            endpoint=endpoint,
            params={"mint": mint, "network": network, "page": page},
            as_of=as_of,
            missing=not isinstance(pools, list),
        )
        return data, as_of

    def token(self, mint: str, network: str = "solana") -> Tuple[Any, str]:
        endpoint = f"/onchain/networks/{network}/tokens/{mint}"
        params: Dict[str, Any] = {}
        data, as_of = self.get(endpoint, params)
        attrs = ((data or {}).get("data") or {}).get("attributes") or {}
        self.cite(
            claim="price_usd",
            value=attrs.get("price_usd"),
            endpoint=endpoint,
            params={"mint": mint, "network": network},
            as_of=as_of,
            missing="price_usd" not in attrs,
        )
        return data, as_of

    def trending_pools(self, network: str = "solana", page: int = 1) -> Tuple[Any, str]:
        endpoint = f"/onchain/networks/{network}/trending_pools"
        params: Dict[str, Any] = {"page": page}
        data, as_of = self.get(endpoint, params)
        pools = data.get("data") if isinstance(data, dict) else None
        self.cite(
            claim="trending_pools.count",
            value=len(pools) if isinstance(pools, list) else None,
            endpoint=endpoint,
            params={"network": network, "page": page},
            as_of=as_of,
            missing=not isinstance(pools, list),
        )
        return data, as_of
