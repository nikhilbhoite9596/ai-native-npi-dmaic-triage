"""CapEx & Cost of Poor Quality (COPQ) Payback Agent."""

from typing import Any, Dict, List
from .base import AgentFinding, BaseAgent


class CapexCostAgent(BaseAgent):
    name = "capex_cost_agent"
    skill_name = "npi-ppap-readiness"
    roles = ["New Product Launch Executor & Orchestrator", "Industrial Engineer"]

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        fin = scenario.get("financials", {})
        capex = float(fin.get("capex_usd", 0.0))
        scrap_hr = float(fin.get("scrap_cost_per_hr_usd", 0.0))
        downtime_hr = float(fin.get("downtime_cost_per_hr_usd", 0.0))
        copq_hr = scrap_hr + downtime_hr
        payback_hrs = round(capex / copq_hr, 1) if copq_hr > 0 else 0.0
        cap_limit = float(policy.get("auto_approve_capex_usd", 15000.0))

        status = "PASS"
        recs: List[str] = []
        if capex > cap_limit:
            status = "FAIL"
            recs.append(f"CapEx ${capex:,.0f} exceeds autonomous limit ${cap_limit:,.0f}; escalate to Plant OPM/Director.")

        metrics = {
            "capex_usd": capex,
            "copq_per_hr_usd": round(copq_hr, 2),
            "payback_press_hrs": payback_hrs,
            "capex_limit_usd": cap_limit,
        }
        summary = f"CapEx/COPQ ({status}): CapEx=${capex:,.0f}, COPQ=${copq_hr:,.0f}/hr, Payback={payback_hrs} hrs"
        return AgentFinding(self.name, self.roles, self.skill_name, status, summary, metrics, recs, 0.97)
