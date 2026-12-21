"""Materials Engineering & Material Testing Lab Agent."""

from typing import Any, Dict, List
from .base import AgentFinding, BaseAgent


class MaterialsLabAgent(BaseAgent):
    name = "materials_lab_agent"
    skill_name = "machine-shop-cnc-materials"
    roles = ["Materials Engineer", "Material Testing Lab Assistant"]

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        mat = scenario.get("materials_lab", {})
        status = "PASS"
        recs: List[str] = []
        metrics: Dict[str, Any] = {}
        conf = 0.95

        if mat.get("mill_cert_verified") is False:
            status = "WARN"
            conf -= 0.08
            recs.append("Coil mill certificate (YS/UTS/n-value/r-value) unverified; pull Materials Lab tensile coupon.")

        if "hardness_hrc" in mat:
            hrc = float(mat["hardness_hrc"])
            min_hrc = float(mat.get("min_hrc", 46.0))
            metrics["hardness_hrc"] = hrc
            if hrc < min_hrc:
                status = "CRITICAL_BLOCK"
                recs.append(f"Hardness {hrc:.1f} HRC < {min_hrc:.1f} HRC spec; incomplete martensite / soft zone.")

        if "dew_point_c" in mat:
            dp = float(mat["dew_point_c"])
            metrics["dew_point_c"] = dp
            if dp > 5.0:
                status = "FAIL" if status != "CRITICAL_BLOCK" else status
                recs.append(f"Furnace dew point {dp:+.1f} C > +5 C; elevated hydrogen embrittlement risk in 22MnB5.")

        summary = f"Materials & Lab ({status}): {metrics or 'nominal'}"
        return AgentFinding(self.name, self.roles, self.skill_name, status, summary, metrics, recs, round(max(0.5, conf), 3))
