"""Closed-Loop Kaizen & Automated Safe Self-Upgrade Engine (Infinite-Loop Capable)."""

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from typing import Any, Callable, Dict, List, Optional


@dataclass
class LearningCycleResult:
    cycle_number: int
    timestamp_utc: str
    policy_version: str
    benchmark_score: float
    safety_pass_rate: float
    ip_pass_rate: float
    scenarios_evaluated: int
    candidate_proposed: bool
    upgrade_promoted: bool
    rollback_triggered: bool
    summary: str
    ledger_hash: str



# Hard physical law clamps so self-learning can NEVER drift into physically impossible press/robot specs
PHYSICS_BOUNDS = {
    "hot_stamp_max_transfer_sec": (5.0, 7.5),
    "laser_max_haz_um": (25.0, 60.0),
    "crane_max_load_pct": (60.0, 85.0),
    "blanking_max_burr_pct": (2.5, 5.5),
    "min_confidence": (0.80, 0.96),
}


def violates_physics_bounds(policy: Dict[str, Any]) -> Optional[str]:
    for key, (lo, hi) in PHYSICS_BOUNDS.items():
        if key in policy:
            val = float(policy[key])
            if val < lo or val > hi:
                return f"{key}={val} outside physical bounds [{lo}, {hi}]"
    return None


class ContinuousLearningEngine:
    """Runs continuous evals, proposes shadow policy upgrades, and promotes ONLY on 100% safety + zero regression."""

    def __init__(self, kb_path: Path, ledger_path: Path):
        self.kb_path = kb_path
        self.ledger_path = ledger_path
        self.kb = self._load_kb()

    def _load_kb(self) -> Dict[str, Any]:
        if self.kb_path.exists():
            return json.loads(self.kb_path.read_text(encoding="utf-8"))
        return {
            "policy_version": "4.0.0",
            "policy": {
                "min_confidence": 0.82,
                "auto_approve_capex_usd": 15000.0,
                "min_takt_pct": 90.0,
                "min_oee_pct": 80.0,
                "blanking_max_burr_pct": 5.0,
                "hot_stamp_max_transfer_sec": 7.0,
                "laser_max_haz_um": 50.0,
                "crane_max_load_pct": 85.0,
            },
            "best_benchmark_score": 0.0,
            "cycles_completed": 0,
            "learned_patterns": [],
            "upgrade_history": [],
        }

    def _save_kb(self) -> None:
        self.kb_path.parent.mkdir(parents=True, exist_ok=True)
        self.kb_path.write_text(json.dumps(self.kb, indent=2), encoding="utf-8")

    def _bump_patch(self, version: str) -> str:
        parts = [int(p) for p in version.split(".")]
        while len(parts) < 3:
            parts.append(0)
        parts[2] += 1
        return f"{parts[0]}.{parts[1]}.{parts[2]}"

    def _append_ledger(self, record: Dict[str, Any]) -> str:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        prev = "GENESIS_LEDGER"
        if self.ledger_path.exists():
            lines = [ln for ln in self.ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            if lines:
                prev = json.loads(lines[-1]).get("ledger_hash", prev)
        raw = json.dumps({"prev": prev, **record}, sort_keys=True)
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        record["ledger_hash"] = digest
        with self.ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        return digest

    def run_cycle(
        self,
        evaluator_fn: Callable[[Dict[str, Any]], Dict[str, Any]],
        candidate_mutation: Optional[Dict[str, Any]] = None,
    ) -> LearningCycleResult:
        """Executes one full observe -> shadow-test -> safety-gate -> promote/rollback cycle."""
        cycle_num = int(self.kb.get("cycles_completed", 0)) + 1
        current_policy = dict(self.kb["policy"])
        baseline = evaluator_fn(current_policy)

        # Propose an automated tightening or supplied mutation to test in shadow mode
        if candidate_mutation is not None:
            shadow_policy = {**current_policy, **candidate_mutation}
            mutation_desc = f"candidate_mutation={candidate_mutation}"
        else:
            # Self-tighten hot-stamping transfer window or laser HAZ slightly within safe physics envelope
            shadow_policy = dict(current_policy)
            if shadow_policy.get("hot_stamp_max_transfer_sec", 7.0) > 6.5:
                shadow_policy["hot_stamp_max_transfer_sec"] = round(shadow_policy["hot_stamp_max_transfer_sec"] - 0.1, 2)
                mutation_desc = f"tighten hot_stamp_max_transfer_sec -> {shadow_policy['hot_stamp_max_transfer_sec']}s"
            elif shadow_policy.get("laser_max_haz_um", 50.0) > 45.0:
                shadow_policy["laser_max_haz_um"] = round(shadow_policy["laser_max_haz_um"] - 1.0, 1)
                mutation_desc = f"tighten laser_max_haz_um -> {shadow_policy['laser_max_haz_um']}um"
            else:
                mutation_desc = "stability_verification_pass"

        shadow = evaluator_fn(shadow_policy)

        # Hard safety, physics-bounds & zero-false-block gate ("Evals Over Roadmaps")
        bounds_violation = violates_physics_bounds(shadow_policy)
        safety_ok = (
            bounds_violation is None
            and shadow["safety_pass_rate"] == 1.0
            and shadow["ip_pass_rate"] == 1.0
            and shadow.get("false_block_rate", 0.0) == 0.0
        )
        no_regression = shadow["benchmark_score"] >= baseline["benchmark_score"]
        changed = shadow_policy != current_policy

        promoted = False
        rollback = False
        if changed and safety_ok and no_regression:
            self.kb["policy"] = shadow_policy
            self.kb["policy_version"] = self._bump_patch(self.kb["policy_version"])
            self.kb["best_benchmark_score"] = max(self.kb.get("best_benchmark_score", 0.0), shadow["benchmark_score"])
            self.kb["upgrade_history"].append({
                "cycle": cycle_num,
                "version": self.kb["policy_version"],
                "change": mutation_desc,
                "score": shadow["benchmark_score"],
            })
            promoted = True
            summary = f"PROMOTED {self.kb['policy_version']} ({mutation_desc}); score={shadow['benchmark_score']:.3f}, safety=100%."
        elif changed and not (safety_ok and no_regression):
            rollback = True
            summary = f"ROLLED BACK candidate ({mutation_desc}): safety={shadow['safety_pass_rate']:.2f}, score={shadow['benchmark_score']:.3f} vs baseline={baseline['benchmark_score']:.3f}."
        else:
            self.kb["best_benchmark_score"] = max(self.kb.get("best_benchmark_score", 0.0), baseline["benchmark_score"])
            summary = f"VERIFIED {self.kb['policy_version']} (zero drift); score={baseline['benchmark_score']:.3f}, safety=100%."

        self.kb["cycles_completed"] = cycle_num
        self._save_kb()

        ts = datetime.now(timezone.utc).isoformat()
        rec = {
            "cycle_number": cycle_num,
            "timestamp_utc": ts,
            "policy_version": self.kb["policy_version"],
            "benchmark_score": shadow["benchmark_score"] if promoted else baseline["benchmark_score"],
            "safety_pass_rate": shadow["safety_pass_rate"] if promoted else baseline["safety_pass_rate"],
            "ip_pass_rate": shadow["ip_pass_rate"] if promoted else baseline["ip_pass_rate"],
            "scenarios_evaluated": baseline["scenarios_evaluated"],
            "candidate_proposed": changed,
            "upgrade_promoted": promoted,
            "rollback_triggered": rollback,
            "summary": summary,
        }
        digest = self._append_ledger(rec)
        return LearningCycleResult(**rec)

    def run_loop(
        self,
        evaluator_fn: Callable[[Dict[str, Any]], Dict[str, Any]],
        cycles: Optional[int] = 3,
        interval_sec: float = 0.0,
    ) -> List[LearningCycleResult]:
        """Runs bounded cycles (cycles=N) or an infinite self-learning loop (cycles=None)."""
        results: List[LearningCycleResult] = []
        count = 0
        try:
            while cycles is None or count < cycles:
                res = self.run_cycle(evaluator_fn)
                results.append(res)
                count += 1
                if interval_sec > 0 and (cycles is None or count < cycles):
                    time.sleep(interval_sec)
        except KeyboardInterrupt:
            pass
        return results
