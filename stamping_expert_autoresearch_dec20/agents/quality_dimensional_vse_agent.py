"""Quality, Dimensional Metrology & Vehicle Systems Engineer (VSE) Agent."""

from typing import Any, Dict, List
from .base import AgentFinding, BaseAgent


class QualityDimensionalVseAgent(BaseAgent):
    name = "quality_dimensional_vse_agent"
    skill_name = "npi-ppap-readiness"
    roles = ["Quality Engineer", "Dimensional Engineer", "Vehicle Systems Engineer (VSE)"]

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        qv = scenario.get("quality_vse", {})
        status = "PASS"
        recs: List[str] = []
        metrics: Dict[str, Any] = {}
        conf = 0.95

        flange_dev = float(qv.get("biw_flange_deviation_mm", 0.2))
        metrics["biw_flange_deviation_mm"] = flange_dev
        if flange_dev > 0.75:
            status = "FAIL"
            recs.append(f"BIW weld-flange deviation {flange_dev:.2f} mm > 0.75 mm; VSE sign-off withheld pending RPS datum review.")

        if qv.get("ppap_package_complete") is False:
            status = "WARN" if status == "PASS" else status
            recs.append("PPAP Level 3 package incomplete; complete 8D/Control Plan before customer release.")

        summary = f"Quality/Dimensional/VSE ({status}): BIW flange dev={flange_dev:.2f} mm"
        return AgentFinding(self.name, self.roles, self.skill_name, status, summary, metrics, recs, conf)
