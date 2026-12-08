"""Deterministic scoring rubric for Solana long-tail tokens.

Subscores 0–10 each, weighted total 0–100. Hard set-aside rules short-circuit
to the Set-Asides lane with a named rule. Pure functions; fully unit-testable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple


WEIGHTS = {
    "liquidity": 0.20,
    "trade_reality": 0.20,
    "holder_dispersion": 0.20,
    "authority_safety": 0.20,
    "momentum": 0.10,
    "pool_maturity": 0.10,
}

# Bands (score-only; hard rules still force set_aside)
BAND_SURVIVOR = 70.0
BAND_WATCH = 50.0

# Hard set-aside thresholds
MIN_LIQUIDITY_USD = 5000.0
MAX_TOP10_NON_LP = 60.0

# Liquidity log curve: (log10(reserve) - 3) / LIQ_LOG_DIVISOR * 10
# → $5k≈2.1, $25k≈4.1, $100k≈5.9, $500k≈8.0, $1M≈8.9, $5M+≈10
LIQ_LOG_DIVISOR = 3.375

HARD_RULES = (
    "mint_authority_live",
    "freeze_authority_live",
    "honeypot_yes",
    "liquidity_below_5k",
    "top10_non_lp_over_60",
    "zero_unique_traders_h24",
)

# Single source of truth for README + /rubric page
RUBRIC_DOC = {
    "bands": (
        f"≥{BAND_SURVIVOR:.0f} Survivor-eligible · "
        f"{BAND_WATCH:.0f}–{BAND_SURVIVOR - 1:.0f} Watch · "
        f"<{BAND_WATCH:.0f} Set-Aside (score)."
    ),
    "curves": [
        (
            "Liquidity depth 20%",
            "log10 reserve: $5k≈2, $25k≈4, $100k≈6, $500k≈8, $1M≈9, $5M+=10 "
            f"(divisor {LIQ_LOG_DIVISOR})",
        ),
        (
            "Trade reality 20%",
            "vol/reserve sanity + buy/sell balance; unique traders scaled vs "
            "cohort percentile (absolute fallback does not max out at ~2.5k)",
        ),
        (
            "Holder dispersion 20%",
            "top-10 non-LP; 10/10 reserved for top-10 < 10% AND holders > 5k; "
            "top-10 < 20% alone is ~7 not 10",
        ),
        (
            "Authority & safety 20%",
            "mint/freeze/honeypot; gt_score secondary context only",
        ),
        (
            "Momentum sanity 10%",
            "multi-window coherence; h24 moves beyond ±100% penalized progressively",
        ),
        (
            "Pool maturity 10%",
            "age of best pool; very new pools capped",
        ),
    ],
    "hard_rules": list(HARD_RULES),
}


@dataclass
class Subscore:
    name: str
    score: float  # 0-10
    weight: float
    reasons: List[str] = field(default_factory=list)
    inputs: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ScoreResult:
    mint: str
    symbol: str
    name: str
    total: float
    band: str  # survivor | watch | set_aside
    hard_set_aside: bool
    hard_rules: List[str]
    subscores: Dict[str, Subscore]
    percentiles: Dict[str, Optional[float]]
    reasons: List[str]
    citations_needed: List[str]
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mint": self.mint,
            "symbol": self.symbol,
            "name": self.name,
            "total": self.total,
            "band": self.band,
            "hard_set_aside": self.hard_set_aside,
            "hard_rules": list(self.hard_rules),
            "subscores": {
                k: {
                    "name": v.name,
                    "score": v.score,
                    "weight": v.weight,
                    "weighted": round(v.score * 10 * v.weight, 2),
                    "reasons": v.reasons,
                    "inputs": v.inputs,
                }
                for k, v in self.subscores.items()
            },
            "percentiles": self.percentiles,
            "reasons": self.reasons,
            "citations_needed": self.citations_needed,
        }


def _f(val: Any, default: Optional[float] = None) -> Optional[float]:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _clamp(x: float, lo: float = 0.0, hi: float = 10.0) -> float:
    return max(lo, min(hi, x))


def _parse_dt(s: Any) -> Optional[datetime]:
    if not s or not isinstance(s, str):
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def extract_mint_from_pool(pool: Dict[str, Any]) -> Optional[str]:
    rel = (pool.get("relationships") or {}).get("base_token") or {}
    data = rel.get("data") or {}
    tid = data.get("id") or ""
    if isinstance(tid, str) and tid.startswith("solana_"):
        return tid[len("solana_") :]
    if tid:
        return tid
    return None


def pool_metrics(pool: Dict[str, Any]) -> Dict[str, Any]:
    attrs = pool.get("attributes") or {}
    tx = attrs.get("transactions") or {}
    h24 = tx.get("h24") or {}
    vol = attrs.get("volume_usd") or {}
    pc = attrs.get("price_change_percentage") or {}
    return {
        "reserve_in_usd": _f(attrs.get("reserve_in_usd")),
        "volume_h24": _f(vol.get("h24")),
        "volume_h6": _f(vol.get("h6")),
        "volume_h1": _f(vol.get("h1")),
        "unique_traders_h24": _f(h24.get("unique_traders")),
        "buys_h24": _f(h24.get("buys")),
        "sells_h24": _f(h24.get("sells")),
        "buyers_h24": _f(h24.get("buyers")),
        "sellers_h24": _f(h24.get("sellers")),
        "price_change_m5": _f(pc.get("m5")),
        "price_change_h1": _f(pc.get("h1")),
        "price_change_h6": _f(pc.get("h6")),
        "price_change_h24": _f(pc.get("h24")),
        "pool_created_at": attrs.get("pool_created_at"),
        "fdv_usd": _f(attrs.get("fdv_usd")),
        "pool_name": attrs.get("name"),
        "pool_address": attrs.get("address"),
    }


def top10_non_lp_share(holders: List[Dict[str, Any]]) -> Tuple[Optional[float], float]:
    """Return (top10 non-LP %, LP % excluded)."""
    if not holders:
        return None, 0.0
    non_lp = 0.0
    lp = 0.0
    for h in holders:
        pct = _f(h.get("percentage"), 0.0) or 0.0
        label = (h.get("label") or "").strip().upper()
        if label == "LP":
            lp += pct
        else:
            non_lp += pct
    return non_lp, lp


def score_liquidity(reserve: Optional[float]) -> Subscore:
    reasons: List[str] = []
    inputs = {"reserve_in_usd": reserve}
    if reserve is None:
        return Subscore("liquidity", 0.0, WEIGHTS["liquidity"], ["reserve not reported"], inputs)
    # log-scaled: $500k ≈ 8 (not 9+)
    if reserve <= 0:
        score = 0.0
        reasons.append("zero reserve")
    else:
        score = _clamp(
            (math.log10(max(reserve, 1.0)) - 3.0) / LIQ_LOG_DIVISOR * 10.0
        )
        reasons.append(f"log-scaled reserve ${reserve:,.0f}")
    return Subscore("liquidity", round(score, 2), WEIGHTS["liquidity"], reasons, inputs)


def score_trade_reality(
    reserve: Optional[float],
    volume_h24: Optional[float],
    unique_traders: Optional[float],
    buys: Optional[float],
    sells: Optional[float],
    cohort_unique_traders: Optional[List[float]] = None,
) -> Subscore:
    reasons: List[str] = []
    inputs = {
        "reserve_in_usd": reserve,
        "volume_h24": volume_h24,
        "unique_traders_h24": unique_traders,
        "buys_h24": buys,
        "sells_h24": sells,
    }
    if volume_h24 is None and unique_traders is None:
        return Subscore(
            "trade_reality", 0.0, WEIGHTS["trade_reality"], ["trade metrics not reported"], inputs
        )

    score = 4.5
    # volume / reserve sanity
    if reserve and reserve > 0 and volume_h24 is not None:
        ratio = volume_h24 / reserve
        inputs["vol_reserve_ratio"] = round(ratio, 3)
        if 0.1 <= ratio <= 50:
            score += 2.0
            reasons.append(f"vol/reserve {ratio:.2f} within sane band")
        elif ratio > 200:
            score -= 3.0
            reasons.append(f"vol/reserve {ratio:.2f} extremely high (wash risk)")
        elif ratio > 50:
            score -= 1.5
            reasons.append(f"vol/reserve {ratio:.2f} elevated")
        elif ratio < 0.05:
            score -= 1.5
            reasons.append(f"vol/reserve {ratio:.2f} thin activity")
        else:
            reasons.append(f"vol/reserve {ratio:.2f}")

    # unique traders — cohort-relative depth (do not max out at ~2.5k)
    ut = unique_traders or 0.0
    cohort = [x for x in (cohort_unique_traders or []) if x is not None]
    if len(cohort) >= 2 and unique_traders is not None:
        pct = percentile_rank(unique_traders, cohort)
        inputs["unique_traders_cohort_pct"] = pct
        if pct is not None:
            if pct >= 90:
                score += 2.5
            elif pct >= 75:
                score += 2.0
            elif pct >= 50:
                score += 1.0
            elif pct >= 25:
                score += 0.0
            else:
                score -= 1.5
            reasons.append(f"{int(ut)} unique traders h24 (cohort p{pct:.0f})")
    else:
        # Absolute fallback: steeper curve — 2.5k is mid, not max
        if ut >= 15_000:
            score += 2.5
            reasons.append(f"{int(ut)} unique traders h24")
        elif ut >= 8_000:
            score += 2.0
            reasons.append(f"{int(ut)} unique traders h24")
        elif ut >= 3_000:
            score += 1.25
            reasons.append(f"{int(ut)} unique traders h24")
        elif ut >= 1_000:
            score += 0.75
            reasons.append(f"{int(ut)} unique traders h24")
        elif ut >= 200:
            score += 0.25
            reasons.append(f"{int(ut)} unique traders h24")
        elif ut >= 20:
            score -= 0.5
            reasons.append(f"{int(ut)} unique traders h24")
        elif ut > 0:
            score -= 1.5
            reasons.append(f"few unique traders ({int(ut)})")
        else:
            score -= 3.0
            reasons.append("zero unique traders h24")

    # volume authenticity: high volume + few traders
    if volume_h24 and volume_h24 > 50_000 and ut < 30:
        score -= 2.5
        reasons.append("high volume with few unique traders (authenticity down)")

    # buy/sell balance
    if buys is not None and sells is not None and (buys + sells) > 0:
        bal = buys / (buys + sells)
        inputs["buy_ratio"] = round(bal, 3)
        if 0.35 <= bal <= 0.65:
            score += 1.0
            reasons.append(f"balanced flow buy_ratio={bal:.2f}")
        elif bal < 0.2 or bal > 0.8:
            score -= 1.0
            reasons.append(f"skewed flow buy_ratio={bal:.2f}")

    return Subscore(
        "trade_reality", round(_clamp(score), 2), WEIGHTS["trade_reality"], reasons, inputs
    )


def score_holder_dispersion(
    holder_count: Optional[float],
    top10_non_lp: Optional[float],
    dist_top10: Optional[float] = None,
) -> Subscore:
    reasons: List[str] = []
    inputs = {
        "holder_count": holder_count,
        "top10_non_lp_pct": top10_non_lp,
        "distribution_top10_pct": dist_top10,
    }
    hc = holder_count or 0
    if top10_non_lp is None and dist_top10 is not None:
        # fallback to distribution if LP-adjusted not available
        top10_non_lp = dist_top10
        reasons.append("using distribution top_10 (LP not excluded)")

    # 10/10 reserved for top-10 < 10% AND holders > 5k
    if top10_non_lp is not None:
        if top10_non_lp < 10 and hc > 5_000:
            score = 10.0
            reasons.append(
                f"top-10 non-LP {top10_non_lp:.1f}% with {int(hc)} holders — max dispersion"
            )
        elif top10_non_lp < 10:
            score = 8.5
            reasons.append(f"top-10 non-LP {top10_non_lp:.1f}% tight but holders {int(hc)}")
        elif top10_non_lp <= 15:
            score = 8.0
            reasons.append(f"top-10 non-LP {top10_non_lp:.1f}% well dispersed")
        elif top10_non_lp <= 20:
            score = 7.0
            reasons.append(f"top-10 non-LP {top10_non_lp:.1f}% dispersed")
        elif top10_non_lp <= 30:
            score = 5.5
            reasons.append(f"top-10 non-LP {top10_non_lp:.1f}% acceptable")
        elif top10_non_lp <= 45:
            score = 4.0
            reasons.append(f"top-10 non-LP {top10_non_lp:.1f}% concentrated")
        elif top10_non_lp <= 55:
            score = 2.0
            reasons.append(f"top-10 non-LP {top10_non_lp:.1f}% highly concentrated")
        else:
            score = 0.5
            reasons.append(f"top-10 non-LP {top10_non_lp:.1f}% extreme concentration")
    else:
        score = 3.0
        reasons.append("holder concentration not reported")

    if score < 10.0:
        if hc >= 5_000:
            score = min(9.5, score + 0.75)
            reasons.append(f"{int(hc)} holders")
        elif hc >= 2_000:
            score = min(9.0, score + 0.35)
            reasons.append(f"{int(hc)} holders")
        elif hc >= 500:
            reasons.append(f"{int(hc)} holders")
        elif hc > 0:
            score = max(0.0, score - 1.5)
            reasons.append(f"low holder count ({int(hc)})")
        else:
            score = max(0.0, score - 2.0)
            reasons.append("holder count not reported or zero")

    return Subscore(
        "holder_dispersion",
        round(_clamp(score), 2),
        WEIGHTS["holder_dispersion"],
        reasons,
        inputs,
    )


def score_authority_safety(
    mint_authority: Optional[str],
    freeze_authority: Optional[str],
    is_honeypot: Optional[str],
    gt_score: Optional[float] = None,
    gt_score_details: Optional[Dict[str, Any]] = None,
) -> Subscore:
    """Authority & safety. gt_score is CoinGecko/GeckoTerminal's own — secondary only."""
    reasons: List[str] = []
    inputs = {
        "mint_authority": mint_authority,
        "freeze_authority": freeze_authority,
        "is_honeypot": is_honeypot,
        "gt_score": gt_score,
        "gt_score_details": gt_score_details,
        "gt_score_note": "CoinGecko/GeckoTerminal own score — not Radar's",
    }
    score = 8.0
    ma = (mint_authority or "").strip().lower()
    fa = (freeze_authority or "").strip().lower()
    hp = (str(is_honeypot) if is_honeypot is not None else "").strip().lower()

    if ma in ("yes", "true", "1"):
        score = 0.0
        reasons.append("mint authority LIVE")
    elif ma in ("no", "false", "0", "renounced"):
        reasons.append("mint authority renounced/no")
    elif ma:
        score -= 1.0
        reasons.append(f"mint authority reported as {mint_authority!r}")
    else:
        score -= 2.0
        reasons.append("mint authority not reported by CoinGecko")

    if fa in ("yes", "true", "1"):
        score = min(score, 1.0)
        reasons.append("freeze authority LIVE")
    elif fa in ("no", "false", "0", "renounced"):
        reasons.append("freeze authority renounced/no")
    elif fa:
        score -= 1.0
        reasons.append(f"freeze authority reported as {freeze_authority!r}")
    else:
        score -= 1.0
        reasons.append("freeze authority not reported by CoinGecko")

    if hp == "yes":
        score = 0.0
        reasons.append("honeypot flag = yes")
    elif hp == "no":
        score = min(10.0, score + 0.5)
        reasons.append("honeypot flag = no")
    elif hp in ("unknown", ""):
        reasons.append("honeypot flag unknown/not reported")
    else:
        reasons.append(f"honeypot flag = {is_honeypot!r}")

    # secondary context only — tiny nudge, clearly labeled
    if gt_score is not None:
        if gt_score >= 70:
            score = min(10.0, score + 0.5)
            reasons.append(f"CoinGecko gt_score={gt_score:.1f} (secondary context)")
        elif gt_score < 40:
            score = max(0.0, score - 0.5)
            reasons.append(f"CoinGecko gt_score={gt_score:.1f} (secondary context)")
        else:
            reasons.append(f"CoinGecko gt_score={gt_score:.1f} (secondary context)")

    return Subscore(
        "authority_safety",
        round(_clamp(score), 2),
        WEIGHTS["authority_safety"],
        reasons,
        inputs,
    )


def score_momentum(
    price_changes: Dict[str, Optional[float]],
    reserve: Optional[float],
    volume_h24: Optional[float],
) -> Subscore:
    reasons: List[str] = []
    inputs = dict(price_changes)
    inputs["reserve_in_usd"] = reserve
    inputs["volume_h24"] = volume_h24
    h24 = price_changes.get("h24")
    h6 = price_changes.get("h6")
    h1 = price_changes.get("h1")
    m5 = price_changes.get("m5")

    if h24 is None and h1 is None:
        return Subscore(
            "momentum", 3.0, WEIGHTS["momentum"], ["price change not reported"], inputs
        )

    score = 6.0
    # Progressive penalty for |h24| beyond ±100%
    if h24 is not None and abs(h24) > 100:
        over = abs(h24) - 100.0
        penalty = min(6.0, 1.0 + over / 200.0 * 3.0)
        score -= penalty
        reasons.append(f"h24 move {h24:.1f}% beyond ±100% (−{penalty:.1f})")
        # Extra thin-liquidity haircut on extreme verticals
        thin = (reserve is None or reserve < 25_000) or (
            volume_h24 is not None and reserve and volume_h24 / max(reserve, 1) > 80
        )
        if thin or (reserve is not None and reserve < 50_000):
            score -= 1.5
            reasons.append("extreme move on thin liquidity")
    elif h24 is not None and abs(h24) < 30:
        score += 1.5
        reasons.append(f"moderate h24 change {h24:.1f}%")
    elif h24 is not None:
        reasons.append(f"h24 change {h24:.1f}%")

    # coherence: same-direction short windows vs long
    signs = [x for x in (m5, h1, h6, h24) if x is not None]
    if len(signs) >= 3:
        pos = sum(1 for x in signs if x > 0)
        neg = sum(1 for x in signs if x < 0)
        if pos == len(signs) or neg == len(signs):
            # fully aligned — ok unless extreme
            if h24 is not None and abs(h24) < 100:
                score += 1.0
                reasons.append("price windows directionally coherent")
        elif abs(pos - neg) <= 1:
            reasons.append("mixed short/long price windows")

    if h1 is not None and h24 is not None and abs(h1) > 50 and abs(h24) < 10:
        score -= 1.5
        reasons.append("intraday spike without daily follow-through")

    return Subscore("momentum", round(_clamp(score), 2), WEIGHTS["momentum"], reasons, inputs)


def score_pool_maturity(oldest_created_at: Optional[str], now: Optional[datetime] = None) -> Subscore:
    reasons: List[str] = []
    inputs = {"oldest_pool_created_at": oldest_created_at}
    now = now or datetime.now(timezone.utc)
    dt = _parse_dt(oldest_created_at)
    if dt is None:
        return Subscore(
            "pool_maturity", 3.0, WEIGHTS["pool_maturity"], ["pool age not reported"], inputs
        )
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    age_hours = (now - dt).total_seconds() / 3600.0
    inputs["age_hours"] = round(age_hours, 2)
    # very new pools are capped
    if age_hours < 6:
        score = 1.5
        reasons.append(f"pool age {age_hours:.1f}h — very new, capped")
    elif age_hours < 24:
        score = 3.5
        reasons.append(f"pool age {age_hours:.1f}h — new")
    elif age_hours < 72:
        score = 6.0
        reasons.append(f"pool age {age_hours:.1f}h")
    elif age_hours < 168:
        score = 8.0
        reasons.append(f"pool age {age_hours:.1f}h (~{age_hours/24:.1f}d)")
    else:
        score = 9.5
        reasons.append(f"pool age {age_hours/24:.1f}d")
    return Subscore(
        "pool_maturity", round(_clamp(score), 2), WEIGHTS["pool_maturity"], reasons, inputs
    )


def check_hard_rules(
    mint_authority: Optional[str],
    freeze_authority: Optional[str],
    is_honeypot: Optional[str],
    reserve: Optional[float],
    top10_non_lp: Optional[float],
    unique_traders_h24: Optional[float],
) -> List[str]:
    fired: List[str] = []
    ma = (mint_authority or "").strip().lower()
    fa = (freeze_authority or "").strip().lower()
    hp = (str(is_honeypot) if is_honeypot is not None else "").strip().lower()
    if ma in ("yes", "true", "1"):
        fired.append("mint_authority_live")
    if fa in ("yes", "true", "1"):
        fired.append("freeze_authority_live")
    if hp == "yes":
        fired.append("honeypot_yes")
    if reserve is not None and reserve < MIN_LIQUIDITY_USD:
        fired.append("liquidity_below_5k")
    if top10_non_lp is not None and top10_non_lp > MAX_TOP10_NON_LP:
        fired.append("top10_non_lp_over_60")
    if unique_traders_h24 is not None and unique_traders_h24 <= 0:
        fired.append("zero_unique_traders_h24")
    return fired


def band_for_total(total: float, hard: bool) -> str:
    if hard:
        return "set_aside"
    if total >= BAND_SURVIVOR:
        return "survivor"
    if total >= BAND_WATCH:
        return "watch"
    return "set_aside"


def percentile_rank(value: Optional[float], cohort: List[float]) -> Optional[float]:
    """Percentile of value within cohort (0-100, higher = better)."""
    if value is None or not cohort:
        return None
    sorted_c = sorted(cohort)
    below = sum(1 for x in sorted_c if x < value)
    equal = sum(1 for x in sorted_c if x == value)
    # midrank percentile
    pct = (below + 0.5 * equal) / len(sorted_c) * 100.0
    return round(pct, 1)


def score_token(
    mint: str,
    symbol: str,
    name: str,
    pool: Dict[str, Any],
    info_attrs: Optional[Dict[str, Any]] = None,
    holders_list: Optional[List[Dict[str, Any]]] = None,
    cohort_stats: Optional[Dict[str, List[float]]] = None,
    now: Optional[datetime] = None,
) -> ScoreResult:
    """Score one token. cohort_stats keys: liquidity, volume, holders."""
    info_attrs = info_attrs or {}
    holders_list = holders_list or []
    metrics = pool_metrics(pool)

    top10_non_lp, lp_pct = top10_non_lp_share(holders_list)
    dist = (info_attrs.get("holders") or {}).get("distribution_percentage") or {}
    dist_top10 = _f(dist.get("top_10"))
    holder_count = _f((info_attrs.get("holders") or {}).get("count"))

    # If we have top_holders but no LP labels, still use non_lp sum;
    # if holders_list empty, fall back to distribution top_10 for hard rule.
    concentration_for_hard = top10_non_lp if top10_non_lp is not None else dist_top10

    mint_auth = info_attrs.get("mint_authority")
    freeze_auth = info_attrs.get("freeze_authority")
    honeypot = info_attrs.get("is_honeypot")
    gt_score = _f(info_attrs.get("gt_score"))
    gt_details = info_attrs.get("gt_score_details")

    hard = check_hard_rules(
        mint_authority=mint_auth if isinstance(mint_auth, str) else (
            str(mint_auth) if mint_auth is not None else None
        ),
        freeze_authority=freeze_auth if isinstance(freeze_auth, str) else (
            str(freeze_auth) if freeze_auth is not None else None
        ),
        is_honeypot=honeypot if isinstance(honeypot, str) else (
            str(honeypot) if honeypot is not None else None
        ),
        reserve=metrics["reserve_in_usd"],
        top10_non_lp=concentration_for_hard,
        unique_traders_h24=metrics["unique_traders_h24"],
    )

    cohort_uts = (cohort_stats or {}).get("unique_traders") if cohort_stats else None
    subs: Dict[str, Subscore] = {
        "liquidity": score_liquidity(metrics["reserve_in_usd"]),
        "trade_reality": score_trade_reality(
            metrics["reserve_in_usd"],
            metrics["volume_h24"],
            metrics["unique_traders_h24"],
            metrics["buys_h24"],
            metrics["sells_h24"],
            cohort_unique_traders=cohort_uts,
        ),
        "holder_dispersion": score_holder_dispersion(
            holder_count, top10_non_lp, dist_top10
        ),
        "authority_safety": score_authority_safety(
            mint_authority=str(mint_auth) if mint_auth is not None else None,
            freeze_authority=str(freeze_auth) if freeze_auth is not None else None,
            is_honeypot=str(honeypot) if honeypot is not None else None,
            gt_score=gt_score,
            gt_score_details=gt_details if isinstance(gt_details, dict) else None,
        ),
        "momentum": score_momentum(
            {
                "m5": metrics["price_change_m5"],
                "h1": metrics["price_change_h1"],
                "h6": metrics["price_change_h6"],
                "h24": metrics["price_change_h24"],
            },
            metrics["reserve_in_usd"],
            metrics["volume_h24"],
        ),
        "pool_maturity": score_pool_maturity(metrics["pool_created_at"], now=now),
    }

    total = 0.0
    for s in subs.values():
        total += s.score * 10.0 * s.weight  # score 0-10 → points 0-10*weight*10? 
        # Wait: score 0-10, weight 0.20 → contribution = score/10 * 100 * weight = score * 10 * weight
        # e.g. score 8, weight 0.20 → 16 points. Max per component = 10*10*0.20 = 20. Good.
    total = round(total, 2)

    percentiles: Dict[str, Optional[float]] = {
        "liquidity": None,
        "volume": None,
        "holders": None,
    }
    if cohort_stats:
        percentiles["liquidity"] = percentile_rank(
            metrics["reserve_in_usd"], cohort_stats.get("liquidity") or []
        )
        percentiles["volume"] = percentile_rank(
            metrics["volume_h24"], cohort_stats.get("volume") or []
        )
        percentiles["holders"] = percentile_rank(
            holder_count, cohort_stats.get("holders") or []
        )

    band = band_for_total(total, bool(hard))
    reasons: List[str] = []
    if hard:
        reasons.append("HARD SET-ASIDE: " + ", ".join(hard))
    reasons.append(f"total {total}/100 → band {band}")
    for s in subs.values():
        reasons.extend(f"{s.name}: {r}" for r in s.reasons)

    citations_needed = [
        "reserve_in_usd",
        "volume_h24",
        "unique_traders_h24",
        "buys_h24",
        "sells_h24",
        "holder_count",
        "top10_non_lp_pct",
        "mint_authority",
        "freeze_authority",
        "is_honeypot",
        "gt_score",
        "price_change_h24",
        "pool_created_at",
        "total_score",
    ]

    return ScoreResult(
        mint=mint,
        symbol=symbol or "?",
        name=name or symbol or mint[:8],
        total=total,
        band=band,
        hard_set_aside=bool(hard),
        hard_rules=hard,
        subscores=subs,
        percentiles=percentiles,
        reasons=reasons,
        citations_needed=citations_needed,
        raw={
            "metrics": metrics,
            "top10_non_lp_pct": top10_non_lp,
            "lp_pct_excluded": lp_pct,
            "holder_count": holder_count,
            "dist_top10": dist_top10,
        },
    )


def build_cohort_stats(candidates: List[Dict[str, Any]]) -> Dict[str, List[float]]:
    """candidates items: {pool, info_attrs?}"""
    liq: List[float] = []
    vol: List[float] = []
    holders: List[float] = []
    unique_traders: List[float] = []
    for c in candidates:
        m = pool_metrics(c["pool"])
        if m["reserve_in_usd"] is not None:
            liq.append(m["reserve_in_usd"])
        if m["volume_h24"] is not None:
            vol.append(m["volume_h24"])
        if m["unique_traders_h24"] is not None:
            unique_traders.append(m["unique_traders_h24"])
        info = c.get("info_attrs") or {}
        hc = _f((info.get("holders") or {}).get("count"))
        if hc is not None:
            holders.append(hc)
    return {
        "liquidity": liq,
        "volume": vol,
        "holders": holders,
        "unique_traders": unique_traders,
    }


def pool_age_label(created_at: Optional[str], now: Optional[datetime] = None) -> Optional[str]:
    """Human-readable pool age for board cards."""
    dt = _parse_dt(created_at)
    if dt is None:
        return None
    now = now or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    hours = (now - dt).total_seconds() / 3600.0
    if hours < 0:
        return "0h"
    if hours < 48:
        return f"{hours:.0f}h"
    return f"{hours / 24.0:.1f}d"
