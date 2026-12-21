"""Plant Logistics, Warehouse, Layout Optimizer, Inventory, Cranes & Coil Grabber Agent."""

from typing import Any, Dict, List
from .base import AgentFinding, BaseAgent


class LogisticsWarehouseCranesAgent(BaseAgent):
    name = "logistics_warehouse_cranes_agent"
    skill_name = "plant-logistics-cranes-planning"
    roles = [
        "Warehouse Planner",
        "Layout Optimizer",
        "Inventory Control Specialist",
        "Cranes Operations Specialist",
        "Coil Grabber Specialist",
    ]

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        log = scenario.get("logistics_cranes", {})
        status = "PASS"
        recs: List[str] = []
        metrics: Dict[str, Any] = {}
        conf = 0.94

        crane_load_pct = float(log.get("crane_rated_load_pct", 65.0))
        max_load = float(policy.get("crane_max_load_pct", 85.0))
        metrics["crane_rated_load_pct"] = crane_load_pct
        if crane_load_pct > max_load:
            status = "CRITICAL_BLOCK"
            recs.append(f"Overhead crane lift at {crane_load_pct:.0f}% > {max_load:.0f}% routine limit; require tandem-lift rigging plan.")

        if log.get("coil_grabber_edge_damage"):
            status = "FAIL" if status != "CRITICAL_BLOCK" else status
            recs.append("Coil Grabber pad misalignment caused coil-edge dent; recalibrate clamp force & inspect FIFO coil rack.")

        if log.get("heat_lot_traceability_gap"):
            status = "FAIL" if status != "CRITICAL_BLOCK" else status
            recs.append("Inventory Control: missing coil heat-lot barcode scan; freeze WIP blanks until traced.")

        if log.get("layout_die_cart_bottleneck"):
            status = "WARN" if status == "PASS" else status
            recs.append("Layout Optimizer: die-change cart aisle interference; reroute scrap chute & WIP rack lane.")

        summary = f"Logistics/Warehouse/Cranes/Grabber ({status}): crane_load={crane_load_pct:.0f}%"
        return AgentFinding(self.name, self.roles, self.skill_name, status, summary, metrics, recs, conf)
