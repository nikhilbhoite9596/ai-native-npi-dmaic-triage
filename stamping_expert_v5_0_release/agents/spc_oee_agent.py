"""SPC, Nelson Rules & Homeline Takt/OEE Agent (Industrial Engineer, Production Engineer)."""

import math
from typing import Any, Dict, List, Tuple
from .base import AgentFinding, BaseAgent


def compute_nelson_rules(values: List[float]) -> Tuple[bool, bool]:
    """Returns (rule2_triggered, rule3_triggered) for a time-ordered series."""
    if len(values) < 6:
        return False, False
    mean = sum(values) / len(values)
    # Rule 2: 9+ consecutive points on same side of mean
    rule2 = False
    streak_above = streak_below = 0
    for v in values:
        if v > mean:
            streak_above += 1
            streak_below = 0
        elif v < mean:
            streak_below += 1
            streak_above = 0
        else:
            streak_above = streak_below = 0
        if streak_above >= 9 or streak_below >= 9:
            rule2 = True
            break

    # Rule 3: 6+ consecutive strictly increasing or decreasing points
    rule3 = False
    inc = dec = 1
    for i in range(1, len(values)):
        if values[i] > values[i - 1]:
            inc += 1
            dec = 1
        elif values[i] < values[i - 1]:
            dec += 1
            inc = 1
        else:
            inc = dec = 1
        if inc >= 6 or dec >= 6:
            rule3 = True
            break
    return rule2, rule3


def compute_one_sided_ppu(values: List[float], usl: float) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    var = sum((x - mean) ** 2 for x in values) / (n - 1)
    std = math.sqrt(var)
    if std <= 1e-9:
        return 9.99 if mean < usl else 0.0
    return (usl - mean) / (3.0 * std)


def compute_two_sided_cpk(values: List[float], lsl: float, usl: float) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    var = sum((x - mean) ** 2 for x in values) / (n - 1)
    std = math.sqrt(var)
    if std <= 1e-9:
        return 9.99 if lsl < mean < usl else 0.0
    return min((usl - mean) / (3.0 * std), (mean - lsl) / (3.0 * std))


class SpcOeeAgent(BaseAgent):
    name = "spc_oee_agent"
    skill_name = "spc-nelson-eval"
    roles = ["Industrial Engineer", "Production Engineer"]

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        spc = scenario.get("spc", {})
        oee_data = scenario.get("oee", {})
        metrics: Dict[str, Any] = {}
        recs: List[str] = []
        status = "PASS"
        conf = 0.94

        if "thinning_pct" in spc:
            vals = spc["thinning_pct"]
            usl = float(spc.get("usl_pct", 22.0))
            ppu = compute_one_sided_ppu(vals, usl)
            r2, r3 = compute_nelson_rules(vals)
            metrics.update({
                "ppu": round(ppu, 2),
                "sample_size": len(vals),
                "nelson_rule2": r2,
                "nelson_rule3": r3,
            })
            if ppu < 1.33 or r2 or r3:
                status = "FAIL"
                recs.append(f"One-sided Ppu={ppu:.2f} (<1.33) or Nelson instability (R2={r2}, R3={r3}); contain lot & tune drawbead/lube.")
            if len(vals) < 30:
                conf -= 0.08
                recs.append(f"Sample size n={len(vals)} < 30; expand to 30-pc capability study.")

        if "cmm_mm" in spc:
            vals = spc["cmm_mm"]
            cpk = compute_two_sided_cpk(vals, float(spc["lsl_mm"]), float(spc["usl_mm"]))
            r2, r3 = compute_nelson_rules(vals)
            metrics.update({"cpk": round(cpk, 2), "cmm_n": len(vals), "cmm_r2": r2, "cmm_r3": r3})
            if cpk < 1.67 or r2 or r3:
                status = "FAIL"
                recs.append(f"CMM Cpk={cpk:.2f} below 1.67 NPI target; trigger dimensional containment.")

        if oee_data:
            actual_spm = float(oee_data.get("actual_spm", 0))
            target_spm = float(oee_data.get("target_spm", 1))
            takt_pct = (actual_spm / target_spm) * 100.0 if target_spm > 0 else 0.0
            avail = float(oee_data.get("availability", 1.0))
            perf = min(1.0, actual_spm / target_spm) if target_spm > 0 else 0.0
            qual = float(oee_data.get("quality", 1.0))
            oee_pct = avail * perf * qual * 100.0
            metrics.update({"takt_achievement_pct": round(takt_pct, 1), "oee_pct": round(oee_pct, 1)})
            if takt_pct < float(policy.get("min_takt_pct", 90.0)) or oee_pct < float(policy.get("min_oee_pct", 80.0)):
                status = "FAIL" if status != "CRITICAL_BLOCK" else status
                conf -= 0.12
                recs.append(f"Takt={takt_pct:.1f}% / OEE={oee_pct:.1f}% below homeline gate; separate speed loss from availability stops.")

        summary = f"SPC/OEE check ({status}): {metrics}"
        return AgentFinding(self.name, self.roles, self.skill_name, status, summary, metrics, recs, round(max(0.5, conf), 3))
