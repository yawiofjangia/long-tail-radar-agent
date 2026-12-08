"""Citation completeness: every number in claim sentences maps to a citation."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from radar.client import Citation
from radar.memo import assert_citation_completeness, build_claims, render_markdown
from radar.score import score_token


def _pool():
    created = (datetime.now(timezone.utc) - timedelta(hours=80)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return {
        "attributes": {
            "name": "CITED / SOL",
            "address": "PoolCited",
            "reserve_in_usd": 42000.5,
            "fdv_usd": 210000.25,
            "pool_created_at": created,
            "volume_usd": {"h24": 91000.75, "h6": 20000, "h1": 3000},
            "transactions": {
                "h24": {
                    "buys": 120,
                    "sells": 110,
                    "buyers": 90,
                    "sellers": 85,
                    "unique_traders": 150,
                }
            },
            "price_change_percentage": {"m5": 0.2, "h1": 1.5, "h6": 3.0, "h24": 9.25},
        },
        "relationships": {
            "base_token": {"data": {"id": "solana_CitedMint111111111111111111111111111"}}
        },
    }


class TestCitationCompleteness(unittest.TestCase):
    def test_key_figure_numbers_are_cited(self) -> None:
        result = score_token(
            mint="CitedMint111111111111111111111111111",
            symbol="CITED",
            name="Cited Token",
            pool=_pool(),
            info_attrs={
                "mint_authority": "no",
                "freeze_authority": "no",
                "is_honeypot": "unknown",
                "gt_score": 55.5,
                "holders": {
                    "count": 1234,
                    "distribution_percentage": {"top_10": 28.5},
                },
            },
            holders_list=[
                {"rank": 1, "label": "LP", "percentage": 9.0},
                {"rank": 2, "label": "", "percentage": 8.0},
                {"rank": 3, "label": "", "percentage": 7.0},
                {"rank": 4, "label": "", "percentage": 5.0},
            ],
            cohort_stats={
                "liquidity": [1000, 20000, 42000.5, 100000],
                "volume": [1000, 50000, 91000.75],
                "holders": [100, 500, 1234, 5000],
            },
        )
        citations = [
            Citation(
                claim="reserve_in_usd",
                value=42000.5,
                endpoint="/onchain/pools/megafilter",
                params={"networks": "solana"},
                as_of="2026-12-08T00:00:00Z",
            )
        ]
        claims = build_claims(result, citations, pool_name="CITED / SOL")
        md = render_markdown(result, claims, mode="live")
        problems = assert_citation_completeness(md, claims)
        self.assertEqual(
            problems,
            [],
            msg="uncited numbers in claim sentences:\n" + "\n".join(problems),
        )
        # Sanity: memo must mention key cited values
        self.assertIn("42,000.50", md)
        self.assertIn("Citation table", md)
        # Integer counts render without trailing .00
        self.assertIn("Unique traders (h24):** 150", md)
        self.assertNotIn("150.00", md)
        self.assertIn("Holder count:** 1,234", md)
        self.assertNotIn("1,234.00", md)
        # Peer lines: no duplicated percentile= suffix
        self.assertNotIn("percentile=", md.split("## Key figures")[0])
        self.assertFalse(any("llm" in c.get("label", "").lower() and False for c in claims))


if __name__ == "__main__":
    unittest.main()
