"""Offline pipeline end-to-end on fixtures."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from radar.client import CoinGeckoClient
from radar.fixtures import FixtureStore
from radar.memo import write_memo
from radar.score import build_cohort_stats, score_token
from radar.scout import scout_scan
from radar.state import CandidateState


def _as_of() -> str:
    return "2026-12-08T01:00:00Z"


def _make_pool(mint: str, symbol: str, reserve: float, unique: int = 200) -> dict:
    created = (datetime(2026, 12, 5, tzinfo=timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "id": f"solana_Pool{symbol}",
        "type": "pool",
        "attributes": {
            "name": f"{symbol} / SOL",
            "address": f"Pool{symbol}Addr",
            "reserve_in_usd": reserve,
            "fdv_usd": reserve * 5,
            "pool_created_at": created,
            "volume_usd": {"h24": reserve * 1.2, "h6": reserve * 0.3, "h1": reserve * 0.05},
            "transactions": {
                "h24": {
                    "buys": 100,
                    "sells": 90,
                    "buyers": 80,
                    "sellers": 70,
                    "unique_traders": unique,
                }
            },
            "price_change_percentage": {"m5": 0.1, "h1": 1.0, "h6": 2.0, "h24": 5.0},
        },
        "relationships": {
            "base_token": {"data": {"id": f"solana_{mint}", "type": "token"}},
            "quote_token": {
                "data": {
                    "id": "solana_So11111111111111111111111111111111111111112",
                    "type": "token",
                }
            },
            "network": {"data": {"id": "solana", "type": "network"}},
        },
    }


class TestOfflinePipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.fix = FixtureStore(self.root / "fixtures")
        mint_ok = "OkMint111111111111111111111111111111111"
        mint_bad = "BadMint11111111111111111111111111111111"
        pools = [
            _make_pool(mint_ok, "OKTK", 80_000, unique=400),
            _make_pool(mint_bad, "BADTK", 2_000, unique=0),  # hard: liq + zero traders
        ]
        self.fix.store(
            "/onchain/pools/megafilter",
            {"networks": "solana", "page": 1},
            {"data": pools},
            _as_of(),
        )
        for mint, symbol, auth in (
            (mint_ok, "OKTK", "no"),
            (mint_bad, "BADTK", "no"),
        ):
            self.fix.store(
                f"/onchain/networks/solana/tokens/{mint}/info",
                {},
                {
                    "data": {
                        "id": f"solana_{mint}",
                        "type": "token",
                        "attributes": {
                            "address": mint,
                            "name": f"{symbol} Token",
                            "symbol": symbol,
                            "mint_authority": auth,
                            "freeze_authority": "no",
                            "is_honeypot": "no",
                            "gt_score": 50,
                            "holders": {
                                "count": 900,
                                "distribution_percentage": {
                                    "top_10": 25.0,
                                    "11_20": 10,
                                    "21_40": 10,
                                    "rest": 55,
                                },
                            },
                        },
                    }
                },
                _as_of(),
            )
            self.fix.store(
                f"/onchain/networks/solana/tokens/{mint}/top_holders",
                {},
                {
                    "data": {
                        "id": f"solana_{mint}",
                        "type": "top_holder",
                        "attributes": {
                            "holders": [
                                {"rank": 1, "label": "LP", "percentage": 10.0},
                                {"rank": 2, "label": "", "percentage": 8.0},
                                {"rank": 3, "label": "", "percentage": 6.0},
                            ]
                        },
                    }
                },
                _as_of(),
            )
        self.mint_ok = mint_ok
        self.mint_bad = mint_bad

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_offline_scan_scores_and_set_aside(self) -> None:
        client = CoinGeckoClient(offline=True, fixture_store=self.fix)
        scan = scout_scan(client, pages=1, enrich_cap=12)
        self.assertEqual(scan["pools_raw"], 2)
        self.assertEqual(scan["unique_mints"], 2)
        self.assertEqual(scan["enriched_count"], 2)

        cohort = build_cohort_stats(
            [{"pool": c["pool"], "info_attrs": c.get("info_attrs")} for c in scan["candidates"]]
        )
        state = CandidateState(self.root / "state.json")
        memos = self.root / "memos"
        bands = {}
        for c in scan["enriched"]:
            result = score_token(
                mint=c["mint"],
                symbol=c["symbol"],
                name=c["name"],
                pool=c["pool"],
                info_attrs=c.get("info_attrs") or {},
                holders_list=c.get("holders") or [],
                cohort_stats=cohort,
            )
            paths = write_memo(
                result,
                client.citations,
                memos,
                mode="offline",
                captured_at=_as_of(),
            )
            self.assertTrue(paths["md"].is_file())
            self.assertTrue(paths["json"].is_file())
            state.update_from_score(
                result.mint,
                result.symbol,
                result.name,
                result.band,
                result.total,
                result.hard_set_aside,
                result.hard_rules,
                memo_path=str(paths["md"]),
            )
            bands[result.mint] = result

        self.assertTrue(bands[self.mint_bad].hard_set_aside)
        self.assertIn("liquidity_below_5k", bands[self.mint_bad].hard_rules)
        self.assertIn("zero_unique_traders_h24", bands[self.mint_bad].hard_rules)
        self.assertFalse(bands[self.mint_ok].hard_set_aside)
        state.save()
        self.assertTrue((self.root / "state.json").is_file())


if __name__ == "__main__":
    unittest.main()
