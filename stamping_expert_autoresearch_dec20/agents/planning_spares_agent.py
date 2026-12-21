"""Production Planner & Spares Maintenance Planner Agent."""

from typing import Any, Dict, List
from .base import AgentFinding, BaseAgent


class PlanningSparesAgent(BaseAgent):
    name = "planning_spares_agent"
    skill_name = "plant-logistics-cranes-planning"
    roles = ["Production Planner", "Spares & Maintenance Planner"]

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        plan = scenario.get("planning_spares", {})
        status = "PASS"
        recs: List[str] = []
        metrics: Dict[str, Any] = {}
        conf = 0.94

        spares_below_min = plan.get("critical_spares_below_min", [])
        metrics["critical_spares_below_min"] = spares_below_min
        if spares_below_min:
            status = "WARN"
            recs.append(f"Spares Planner: expedite min/max replenishment for {', '.join(spares_below_min)}.")

        smed_min = float(plan.get("die_changeover_min", 12.0))
        metrics["die_changeover_min"] = smed_min
        if smed_min > 20.0:
            status = "WARN"
            recs.append(f"Production Planner: SMED die-changeover {smed_min:.0f} min > 20 min target; batch by coil width.")

        summary = f"Production & Spares Planning ({status}): SMED={smed_min:.0f} min"
        return AgentFinding(self.name, self.roles, self.skill_name, status, summary, metrics, recs, conf)
