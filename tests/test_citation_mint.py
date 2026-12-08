"""Regression: citation endpoints/params that name a mint must match the memo mint.

Old bug: build_claims keyed live citations by claim label across the whole scan,
so CLAUDIA's mint_authority row could cite a different token's /info endpoint.
"""

from __future__ import annotations

import re
import unittest
from datetime import datetime, timedelta, timezone

from radar.client import Citation
from radar.memo import build_claims, write_memo
from radar.score import score_token

_TOKEN_IN_EP = re.compile(r"/tokens/([^/]+)/")
_MINT_RE = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,48}")


def _pool(mint: str, symbol: str = "TOK"):
    created = (datetime.now(timezone.utc) - timedelta(hours=40)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return {
        "attributes": {
            "name": f"{symbol} / SOL",
            "address": f"Pool{symbol}",
            "reserve_in_usd": 80_000,
            "fdv_usd": 400_000,
            "pool_created_at": created,
            "volume_usd": {"h24": 90_000, "h6": 20_000, "h1": 3_000},
            "transactions": {
                "h24": {
                    "buys": 120,
                    "sells": 110,
                    "buyers": 90,
                    "sellers": 85,
                    "unique_traders": 400,
                }
            },
            "price_change_percentage": {"m5": 0.2, "h1": 1.5, "h6": 3.0, "h24": 9.0},
        },
        "relationships": {"base_token": {"data": {"id": f"solana_{mint}"}}},
    }


def _mints_in_citation(claim: dict) -> set:
    found = set()
    ep = claim.get("endpoint") or ""
    m = _TOKEN_IN_EP.search(ep)
    if m:
        found.add(m.group(1))
    params = claim.get("params") or {}
    if params.get("mint"):
        found.add(str(params["mint"]))
    # scan stringified params for base58-looking mints
    for n in _MINT_RE.findall(str(params)):
        # skip short network ids etc.
        if len(n) >= 32:
            found.add(n)
    return found


class TestCitationMintMatch(unittest.TestCase):
    def test_cross_token_authority_citation_does_not_bleed(self) -> None:
        mint_a = "2j5SaS7xy776qCBpyPQbZjyQSAtKiFgrwjfErthnW2ZM"
        mint_b = "6SjiDj8z9BrMdUCiYAYbJ4pqGM2ofpgWpKd8fuTG1qu8"

        result = score_token(
            mint=mint_a,
            symbol="CLAUDIA",
            name="Claudia",
            pool=_pool(mint_a, "CLAUDIA"),
            info_attrs={
                "mint_authority": "no",
                "freeze_authority": "no",
                "is_honeypot": "unknown",
                "gt_score": 80.0,
                "holders": {"count": 1000, "distribution_percentage": {"top_10": 20}},
            },
            holders_list=[
                {"rank": 1, "label": "LP", "percentage": 5},
                {"rank": 2, "label": "", "percentage": 8},
            ],
        )

        # Simulate the old bug: later token's authority cites overwrite by claim label
        citations = [
            Citation(
                claim="mint_authority",
                value="no",
                endpoint=f"/onchain/networks/solana/tokens/{mint_a}/info",
                params={"mint": mint_a, "network": "solana"},
                as_of="2026-12-08T01:45:06Z",
            ),
            Citation(
                claim="freeze_authority",
                value="no",
                endpoint=f"/onchain/networks/solana/tokens/{mint_a}/info",
                params={"mint": mint_a, "network": "solana"},
                as_of="2026-12-08T01:45:06Z",
            ),
            Citation(
                claim="is_honeypot",
                value="unknown",
                endpoint=f"/onchain/networks/solana/tokens/{mint_a}/info",
                params={"mint": mint_a, "network": "solana"},
                as_of="2026-12-08T01:45:06Z",
            ),
            # Later enrichment for a different mint — must NOT win for mint_a
            Citation(
                claim="mint_authority",
                value="no",
                endpoint=f"/onchain/networks/solana/tokens/{mint_b}/info",
                params={"mint": mint_b, "network": "solana"},
                as_of="2026-12-08T01:45:15Z",
            ),
            Citation(
                claim="freeze_authority",
                value="no",
                endpoint=f"/onchain/networks/solana/tokens/{mint_b}/info",
                params={"mint": mint_b, "network": "solana"},
                as_of="2026-12-08T01:45:15Z",
            ),
            Citation(
                claim="is_honeypot",
                value="unknown",
                endpoint=f"/onchain/networks/solana/tokens/{mint_b}/info",
                params={"mint": mint_b, "network": "solana"},
                as_of="2026-12-08T01:45:15Z",
            ),
        ]

        claims = build_claims(result, citations)
        auth_ids = ("mint_authority", "freeze_authority", "is_honeypot")
        for cid in auth_ids:
            claim = next(c for c in claims if c["id"] == cid)
            mints = _mints_in_citation(claim)
            self.assertTrue(mints, msg=f"{cid} should reference a mint")
            self.assertEqual(
                mints,
                {mint_a},
                msg=f"{cid} cited wrong mint(s) {mints}; memo mint={mint_a}",
            )
            self.assertIn(mint_a, claim["endpoint"])
            self.assertNotIn(mint_b, claim["endpoint"])

    def test_every_generated_memo_citation_mint_matches(self) -> None:
        """For every claim whose endpoint/params contain a mint, it equals memo mint."""
        import tempfile
        from pathlib import Path

        mint = "CitedMint1111111111111111111111111111111"
        other = "OtherMint1111111111111111111111111111111"
        result = score_token(
            mint=mint,
            symbol="CITED",
            name="Cited",
            pool=_pool(mint, "CITED"),
            info_attrs={
                "mint_authority": "no",
                "freeze_authority": "no",
                "is_honeypot": "no",
                "gt_score": 55,
                "holders": {"count": 1234, "distribution_percentage": {"top_10": 25}},
            },
            holders_list=[{"rank": 1, "label": "LP", "percentage": 10},
                          {"rank": 2, "label": "", "percentage": 8}],
        )
        citations = [
            Citation(
                claim="mint_authority",
                value="no",
                endpoint=f"/onchain/networks/solana/tokens/{other}/info",
                params={"mint": other, "network": "solana"},
                as_of="2026-12-08T00:00:00Z",
            ),
            Citation(
                claim="mint_authority",
                value="no",
                endpoint=f"/onchain/networks/solana/tokens/{mint}/info",
                params={"mint": mint, "network": "solana"},
                as_of="2026-12-08T00:00:01Z",
            ),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_memo(result, citations, Path(tmp), mode="live")
            claims = paths["claims"]
        for c in claims:
            for named in _mints_in_citation(c):
                self.assertEqual(
                    named,
                    mint,
                    msg=f"claim {c['id']} named mint {named} != memo mint {mint}",
                )


if __name__ == "__main__":
    unittest.main()
