"""Equipment, Controls & SCADA Telemetry Agent."""

from typing import Any, Dict, List
from .base import AgentFinding, BaseAgent


class EquipmentControlsScadaAgent(BaseAgent):
    name = "equipment_controls_scada_agent"
    skill_name = "scada-controls-equipment"
    roles = ["Equipment Engineer", "Controls Engineer", "SCADA Engineer"]

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        eq = scenario.get("equipment_scada", {})
        status = "PASS"
        recs: List[str] = []
        metrics: Dict[str, Any] = {}
        conf = 0.94

        imbalance = float(eq.get("tonnage_corner_imbalance_pct", 4.0))
        metrics["tonnage_corner_imbalance_pct"] = imbalance
        if imbalance > 12.0:
            status = "FAIL"
            recs.append(f"Press 4-corner tonnage imbalance {imbalance:.1f}% > 12%; inspect ram gibs & die centering.")

        if eq.get("scada_historian_lag_s", 0.0) > 10.0:
            status = "WARN" if status == "PASS" else status
            conf -= 0.06
            recs.append("SCADA OPC-UA historian lag > 10s; resync PLC edge gateway before SPC auto-gating.")

        if eq.get("safety_plc_interlock_fault"):
            status = "CRITICAL_BLOCK"
            recs.append("Safety-PLC or Class-4 laser enclosure interlock fault active; lockout/tagout immediately.")

        if eq.get("chiller_delta_t_c", 4.0) > 8.0:
            status = "FAIL" if status != "CRITICAL_BLOCK" else status
            recs.append("Die-quench / laser chiller delta-T > 8 C; inspect cooling channels for scale/fouling.")

        summary = f"Equipment/Controls/SCADA ({status}): imbalance={imbalance:.1f}%"
        return AgentFinding(self.name, self.roles, self.skill_name, status, summary, metrics, recs, round(max(0.5, conf), 3))
