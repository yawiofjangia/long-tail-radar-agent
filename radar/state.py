"""Sticky candidate state machine persisted as JSON.

States: NEW -> WATCH -> SURVIVOR
Promotion to SURVIVOR requires 2 consecutive passing (non-set-aside) scans.
Demotion only on a hard set-aside rule. Soft score dips do not demote.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


STATES = ("NEW", "WATCH", "SURVIVOR", "SET_ASIDE")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_state_path() -> Path:
    root = Path(__file__).resolve().parent.parent
    return root / "state" / "candidates.json"


class CandidateState:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else default_state_path()
        self.data: Dict[str, Any] = {"version": 1, "candidates": {}, "updated_at": None}
        self.load()

    def load(self) -> None:
        if self.path.is_file():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and "candidates" in raw:
                    self.data = raw
            except (OSError, json.JSONDecodeError):
                pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data["updated_at"] = _utc_now()
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def get(self, mint: str) -> Dict[str, Any]:
        return self.data["candidates"].get(mint) or {}

    def all_candidates(self) -> Dict[str, Dict[str, Any]]:
        return dict(self.data.get("candidates") or {})

    def update_from_score(
        self,
        mint: str,
        symbol: str,
        name: str,
        band: str,
        total: float,
        hard_set_aside: bool,
        hard_rules: List[str],
        memo_path: Optional[str] = None,
        pool_created_at: Optional[str] = None,
        pool_age: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Apply sticky transition rules; return updated record."""
        now = _utc_now()
        rec = self.data["candidates"].get(mint)
        if not rec:
            rec = {
                "mint": mint,
                "symbol": symbol,
                "name": name,
                "state": "NEW",
                "consecutive_passes": 0,
                "last_score": None,
                "last_band": None,
                "last_hard_rules": [],
                "history": [],
                "first_seen": now,
                "updated_at": now,
                "memo_path": None,
                "pool_created_at": None,
                "pool_age": None,
            }

        # A "pass" means not set-aside (survivor-eligible or watch band)
        is_pass = (not hard_set_aside) and band in ("survivor", "watch")
        # Survivor-eligible specifically (score >= BAND_SURVIVOR) for promotion
        survivor_eligible = (not hard_set_aside) and band == "survivor"

        prev_state = rec.get("state", "NEW")
        new_state = prev_state
        consecutive = int(rec.get("consecutive_passes") or 0)

        if hard_set_aside:
            # Demotion ONLY on hard rule
            new_state = "SET_ASIDE"
            consecutive = 0
        elif survivor_eligible:
            consecutive += 1
            if consecutive >= 2:
                new_state = "SURVIVOR"
            else:
                # first pass: enter WATCH (or stay WATCH/SURVIVOR)
                if prev_state in ("NEW", "SET_ASIDE"):
                    new_state = "WATCH"
                elif prev_state == "WATCH":
                    new_state = "WATCH"
                # SURVIVOR stays SURVIVOR on continued passes
                elif prev_state == "SURVIVOR":
                    new_state = "SURVIVOR"
        elif is_pass:
            # Watch band: sticky — do not demote from SURVIVOR on soft dip
            consecutive = 0  # breaks survivor promotion streak
            if prev_state == "NEW":
                new_state = "WATCH"
            elif prev_state == "SET_ASIDE":
                new_state = "WATCH"
            elif prev_state == "SURVIVOR":
                new_state = "SURVIVOR"  # soft dip: stay
            else:
                new_state = "WATCH"
        else:
            # soft set-aside (score < BAND_WATCH, no hard rule)
            consecutive = 0
            if prev_state == "SURVIVOR":
                new_state = "SURVIVOR"  # demotion only on hard rule
            elif prev_state == "WATCH":
                new_state = "WATCH"  # sticky watch until hard rule
            else:
                new_state = "SET_ASIDE"

        hist = list(rec.get("history") or [])
        hist.append(
            {
                "at": now,
                "score": total,
                "band": band,
                "state_before": prev_state,
                "state_after": new_state,
                "hard_rules": list(hard_rules),
                "consecutive_passes": consecutive,
            }
        )
        # keep last 50
        hist = hist[-50:]

        rec.update(
            {
                "mint": mint,
                "symbol": symbol,
                "name": name,
                "state": new_state,
                "consecutive_passes": consecutive,
                "last_score": total,
                "last_band": band,
                "last_hard_rules": list(hard_rules),
                "history": hist,
                "updated_at": now,
            }
        )
        if memo_path:
            rec["memo_path"] = memo_path
        if pool_created_at is not None:
            rec["pool_created_at"] = pool_created_at
        if pool_age is not None:
            rec["pool_age"] = pool_age
        if "first_seen" not in rec:
            rec["first_seen"] = now

        self.data["candidates"][mint] = rec
        return rec

    def board_lanes(self) -> Dict[str, List[Dict[str, Any]]]:
        lanes = {"survivors": [], "watch": [], "set_asides": []}
        for rec in self.data.get("candidates", {}).values():
            st = rec.get("state")
            if st == "SURVIVOR":
                lanes["survivors"].append(rec)
            elif st == "WATCH":
                lanes["watch"].append(rec)
            else:
                # NEW and SET_ASIDE both show on set-asides / rejects board;
                # NEW with low score goes set_asides; NEW mid goes watch after update.
                if st == "SET_ASIDE" or (st == "NEW" and (rec.get("last_band") == "set_aside")):
                    lanes["set_asides"].append(rec)
                elif st == "NEW":
                    lanes["watch"].append(rec)
                else:
                    lanes["set_asides"].append(rec)

        def key(r: Dict[str, Any]) -> float:
            return float(r.get("last_score") or 0)

        for k in lanes:
            lanes[k].sort(key=key, reverse=True)
        return lanes
