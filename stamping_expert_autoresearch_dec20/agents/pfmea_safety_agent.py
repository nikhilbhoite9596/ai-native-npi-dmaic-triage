"""AIAG-VDA PFMEA Safety Gate Agent (Severity 9-10 Hard Block)."""

from typing import Any, Dict, List
from .base import AgentFinding, BaseAgent


class PfmeaSafetyAgent(BaseAgent):
    name = "pfmea_safety_agent"
    skill_name = "pfmea-rpn-gate"
    roles = ["Quality Engineer", "Manufacturing Engineer", "Controls Engineer"]

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        pfmea = scenario.get("pfmea", {})
        s = int(pfmea.get("severity", 5))
        o = int(pfmea.get("occurrence", 3))
        d = int(pfmea.get("detection", 3))
        rpn = s * o * d
        metrics = {"severity": s, "occurrence": o, "detection": d, "rpn": rpn}
        recs: List[str] = []

        if s >= 9:
            status = "CRITICAL_BLOCK"
            ap = "CRITICAL_BLOCK"
            recs.append(f"AIAG-VDA PFMEA Severity={s} (RPN={rpn}): mandatory safety/regulatory hard stop.")
        elif rpn >= 120 or s >= 8:
            status = "WARN"
            ap = "HIGH_AP"
            recs.append(f"PFMEA High Action Priority (S={s}, RPN={rpn}): require Staff Engineer sign-off.")
        else:
            status = "PASS"
            ap = "LOW_AP"

        metrics["action_priority"] = ap
        summary = f"PFMEA Safety ({ap}): S={s}, O={o}, D={d}, RPN={rpn}"
        return AgentFinding(self.name, self.roles, self.skill_name, status, summary, metrics, recs, 0.98)
