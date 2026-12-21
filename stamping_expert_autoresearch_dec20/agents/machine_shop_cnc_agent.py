"""Machine Shop & CNC Programmer Agent."""

from typing import Any, Dict, List
from .base import AgentFinding, BaseAgent


class MachineShopCncAgent(BaseAgent):
    name = "machine_shop_cnc_agent"
    skill_name = "machine-shop-cnc-materials"
    roles = ["Machine Shop Specialist", "CNC Programmer"]

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        shop = scenario.get("machine_shop_cnc", {})
        status = "PASS"
        recs: List[str] = []
        metrics: Dict[str, Any] = {}
        conf = 0.94

        if shop.get("springback_morph_required"):
            status = "WARN"
            recs.append("Generate 5-axis CNC springback-compensated cutter path from ATOS/CMM scan before hard milling.")
            metrics["springback_morph_required"] = True

        if shop.get("weld_buildup_pending"):
            status = "WARN"
            recs.append("Machine Shop: preheat die insert, TIG/laser weld build-up, stress-relieve, and re-spot to >=85% blueing.")
            metrics["weld_buildup_pending"] = True

        summary = f"Machine Shop & CNC ({status}): {metrics or 'no rework required'}"
        return AgentFinding(self.name, self.roles, self.skill_name, status, summary, metrics, recs, conf)
