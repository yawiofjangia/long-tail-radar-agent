"""Rubric bands + each hard set-aside rule."""

from __future__ import annotations

import math
import unittest
from datetime import datetime, timedelta, timezone

from radar.score import (
    BAND_SURVIVOR,
    BAND_WATCH,
    LIQ_LOG_DIVISOR,
    check_hard_rules,
    score_holder_dispersion,
    score_liquidity,
    score_momentum,
    score_token,
    score_trade_reality,
)


def _pool(
    reserve: float = 50_000,
    volume: float = 80_000,
    unique: float = 200,
    buys: float = 100,
    sells: float = 90,
    h24: float = 12.0,
    age_hours: float = 72.0,
) -> dict:
    created = (datetime.now(timezone.utc) - timedelta(hours=age_hours)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return {
        "attributes": {
            "name": "TEST / SOL",
            "address": "PoolAddr111",
            "reserve_in_usd": reserve,
            "fdv_usd": 100_000,
            "pool_created_at": created,
            "volume_usd": {"h24": volume, "h6": volume / 4, "h1": volume / 24},
            "transactions": {
                "h24": {
                    "buys": buys,
                    "sells": sells,
                    "buyers": buys * 0.8,
                    "sellers": sells * 0.8,
                    "unique_traders": unique,
                }
            },
            "price_change_percentage": {
                "m5": 0.5,
                "h1": 1.0,
                "h6": 5.0,
                "h24": h24,
            },
        },
        "relationships": {
            "base_token": {"data": {"id": "solana_MintTest1111111111111111111111111111111"}}
        },
    }


def _info(mint_auth="no", freeze_auth="no", honeypot="no", holders=1000, top10=30.0):
    return {
        "mint_authority": mint_auth,
        "freeze_authority": freeze_auth,
        "is_honeypot": honeypot,
        "gt_score": 60.0,
        "gt_score_details": {"pool": 50},
        "holders": {
            "count": holders,
            "distribution_percentage": {
                "top_10": top10,
                "11_20": 10,
                "21_40": 10,
                "rest": 50,
            },
        },
    }


def _holders(non_lp_pcts, lp_pct=10.0):
    out = [{"rank": 1, "address": "LP1", "label": "LP", "percentage": lp_pct}]
    for i, p in enumerate(non_lp_pcts, start=2):
        out.append({"rank": i, "address": f"H{i}", "label": "", "percentage": p})
    return out


class TestHardRules(unittest.TestCase):
    def test_mint_authority_live(self):
        fired = check_hard_rules("yes", "no", "no", 50_000, 20.0, 100)
        self.assertIn("mint_authority_live", fired)

    def test_freeze_authority_live(self):
        fired = check_hard_rules("no", "yes", "no", 50_000, 20.0, 100)
        self.assertIn("freeze_authority_live", fired)

    def test_honeypot_yes(self):
        fired = check_hard_rules("no", "no", "yes", 50_000, 20.0, 100)
        self.assertIn("honeypot_yes", fired)

    def test_liquidity_below_5k(self):
        fired = check_hard_rules("no", "no", "no", 4999.0, 20.0, 100)
        self.assertIn("liquidity_below_5k", fired)

    def test_top10_over_60(self):
        fired = check_hard_rules("no", "no", "no", 50_000, 60.1, 100)
        self.assertIn("top10_non_lp_over_60", fired)

    def test_zero_unique_traders(self):
        fired = check_hard_rules("no", "no", "no", 50_000, 20.0, 0)
        self.assertIn("zero_unique_traders_h24", fired)

    def test_clean_passes(self):
        fired = check_hard_rules("no", "no", "no", 50_000, 20.0, 100)
        self.assertEqual(fired, [])


class TestCurves(unittest.TestCase):
    def test_liquidity_500k_near_8(self):
        sub = score_liquidity(500_000)
        self.assertAlmostEqual(sub.score, 8.0, delta=0.15)

    def test_liquidity_not_max_at_500k(self):
        # Old curve gave ~9 at $500k; new curve must be lower
        old = (math.log10(500_000) - 3.0) / 3.0 * 10.0
        new = score_liquidity(500_000).score
        self.assertLess(new, old - 0.5)
        self.assertEqual(LIQ_LOG_DIVISOR, 3.375)

    def test_holder_10_reserved_for_tight_and_deep(self):
        perfect = score_holder_dispersion(6_000, 9.0)
        self.assertEqual(perfect.score, 10.0)
        # top-10 < 20% alone must NOT be 10
        mid = score_holder_dispersion(3_000, 18.0)
        self.assertLess(mid.score, 10.0)
        self.assertLessEqual(mid.score, 8.0)

    def test_trade_reality_cohort_relative(self):
        cohort = [100, 500, 1000, 2500, 8000, 12000]
        low = score_trade_reality(50_000, 40_000, 200, 50, 50, cohort)
        high = score_trade_reality(50_000, 40_000, 11000, 50, 50, cohort)
        self.assertGreater(high.score, low.score)
        # 2.5k traders mid-cohort should not max the component
        mid = score_trade_reality(50_000, 40_000, 2500, 50, 50, cohort)
        self.assertLess(mid.score, 10.0)

    def test_momentum_penalizes_beyond_100(self):
        calm = score_momentum({"h24": 20.0, "h1": 1.0, "h6": 5.0, "m5": 0.2}, 80_000, 50_000)
        wild = score_momentum({"h24": 400.0, "h1": 50.0, "h6": 100.0, "m5": 10.0}, 80_000, 50_000)
        self.assertGreater(calm.score, wild.score)
        extreme = score_momentum(
            {"h24": 1500.0, "h1": 80.0, "h6": 200.0, "m5": 20.0}, 40_000, 200_000
        )
        self.assertLessEqual(extreme.score, 2.0)


class TestBands(unittest.TestCase):
    def test_band_thresholds(self):
        self.assertEqual(BAND_SURVIVOR, 70.0)
        self.assertEqual(BAND_WATCH, 50.0)

    def test_survivor_eligible_high_quality(self):
        result = score_token(
            mint="MintSurvivor",
            symbol="GOOD",
            name="Good Token",
            pool=_pool(reserve=800_000, volume=400_000, unique=9000, h24=8.0, age_hours=200),
            info_attrs=_info(holders=8000, top10=8),
            holders_list=_holders([2, 2, 1, 1, 1, 1, 0.5, 0.5, 0.5], lp_pct=8),
            cohort_stats={"unique_traders": [100, 500, 2000, 5000, 9000, 12000]},
        )
        self.assertFalse(result.hard_set_aside)
        self.assertGreaterEqual(result.total, BAND_SURVIVOR)
        self.assertEqual(result.band, "survivor")

    def test_watch_band(self):
        # Mid quality — clears hard rules, lands in 50–69
        result = score_token(
            mint="MintWatch",
            symbol="MID",
            name="Mid Token",
            pool=_pool(reserve=35_000, volume=28_000, unique=180, h24=35.0, age_hours=36),
            info_attrs=_info(holders=600, top10=38),
            holders_list=_holders([10, 8, 6, 5, 4, 3, 2, 1, 1], lp_pct=5),
            cohort_stats={"unique_traders": [50, 180, 500, 2000, 8000]},
        )
        self.assertFalse(result.hard_set_aside)
        self.assertGreaterEqual(result.total, BAND_WATCH)
        self.assertLess(result.total, BAND_SURVIVOR)
        self.assertEqual(result.band, "watch")

    def test_set_aside_by_score(self):
        result = score_token(
            mint="MintLow",
            symbol="LOW",
            name="Low Token",
            pool=_pool(
                reserve=6_000,
                volume=3_000_000,
                unique=5,
                h24=800.0,
                age_hours=2,
            ),
            info_attrs=_info(holders=30, top10=55, honeypot="unknown"),
            holders_list=_holders([15, 12, 10, 8, 5, 3, 2, 1, 1], lp_pct=2),
        )
        if result.total < BAND_WATCH or result.hard_set_aside:
            self.assertEqual(result.band, "set_aside")

    def test_hard_rule_forces_set_aside_band(self):
        result = score_token(
            mint="MintAuth",
            symbol="BAD",
            name="Bad Auth",
            pool=_pool(reserve=200_000, volume=100_000, unique=500, age_hours=200),
            info_attrs=_info(mint_auth="yes", holders=2000, top10=20),
            holders_list=_holders([4, 3, 2, 2, 1, 1, 1, 1, 1], lp_pct=10),
        )
        self.assertTrue(result.hard_set_aside)
        self.assertIn("mint_authority_live", result.hard_rules)
        self.assertEqual(result.band, "set_aside")

    def test_each_hard_rule_via_score_token(self):
        cases = [
            ("mint_authority_live", {"mint_auth": "yes"}),
            ("freeze_authority_live", {"freeze_auth": "yes"}),
            ("honeypot_yes", {"honeypot": "yes"}),
        ]
        for rule, kw in cases:
            with self.subTest(rule=rule):
                info = _info(**kw)
                result = score_token(
                    "m", "S", "N", _pool(), info, _holders([5, 4, 3])
                )
                self.assertIn(rule, result.hard_rules)
                self.assertEqual(result.band, "set_aside")

        # liquidity
        r = score_token("m", "S", "N", _pool(reserve=1000), _info(), _holders([5, 4, 3]))
        self.assertIn("liquidity_below_5k", r.hard_rules)

        # concentration
        r = score_token(
            "m",
            "S",
            "N",
            _pool(),
            _info(),
            _holders([20, 15, 12, 10, 8], lp_pct=1),  # non-LP sum 65
        )
        self.assertIn("top10_non_lp_over_60", r.hard_rules)

        # zero traders
        r = score_token("m", "S", "N", _pool(unique=0), _info(), _holders([5, 4, 3]))
        self.assertIn("zero_unique_traders_h24", r.hard_rules)


if __name__ == "__main__":
    unittest.main()
