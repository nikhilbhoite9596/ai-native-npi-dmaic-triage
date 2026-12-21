"""Stamping Tool & Die, Process & Manufacturing Physics Agent across all 5 press/laser lines."""

from typing import Any, Dict, List
from .base import AgentFinding, BaseAgent


class ToolDiePhysicsAgent(BaseAgent):
    name = "tool_die_physics_agent"
    skill_name = "stamping-formability"
    roles = ["Tool & Die Engineer", "Process Engineer", "Manufacturing Engineer"]

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        line = scenario.get("line_type", "transfer_progressive_line")
        phys = scenario.get("physics", {})
        status = "PASS"
        recs: List[str] = []
        metrics: Dict[str, Any] = {"line_type": line}
        conf = 0.93

        # Map primary skill dynamically to line domain
        skill_map = {
            "blanking_line": "blanking-line-ops",
            "tandem_line": "tandem-line-ops",
            "transfer_progressive_line": "stamping-formability",
            "hot_stamping_laser_line": "hot-stamping-laser-ops",
        }
        skill_used = skill_map.get(line, self.skill_name)

        # Common die checks
        if "blueing_pct" in phys:
            blue = float(phys["blueing_pct"])
            metrics["blueing_pct"] = blue
            if blue < 85.0:
                status = "WARN"
                recs.append(f"Die binder blueing {blue:.0f}% < 85%; return to spotting press.")

        if phys.get("recast_layer_unremoved"):
            status = "FAIL"
            recs.append("Wire-EDM recast layer not skim-cut; high risk of trim-steel micro-chipping.")

        # Blanking line physics
        if line == "blanking_line":
            burr_pct = float(phys.get("burr_pct_of_gauge", 0.0))
            clearance_pct = float(phys.get("blade_clearance_pct", 8.0))
            max_burr = float(policy.get("blanking_max_burr_pct", 5.0))
            metrics.update({"burr_pct_of_gauge": burr_pct, "blade_clearance_pct": clearance_pct})
            if burr_pct > max_burr:
                status = "FAIL"
                recs.append(f"Blanking burr {burr_pct:.1f}% > {max_burr:.1f}% limit; regrind shear blades & reset clearance to 7-9%.")
            if phys.get("coil_edge_dent_detected"):
                status = "FAIL"
                recs.append("Coil-edge dent from handling causing blank camber; quarantine coil & audit grabber pads.")

        # Tandem line physics
        elif line == "tandem_line":
            if phys.get("double_blank_sensor_bypassed"):
                status = "CRITICAL_BLOCK"
                recs.append("Destacker double-blank sensor bypassed; immediate die-crash hazard.")
            if phys.get("class_a_cosmetic_defect"):
                status = "FAIL" if status != "CRITICAL_BLOCK" else status
                recs.append(f"Class-A cosmetic defect ({phys['class_a_cosmetic_defect']}); stone panel, rebalance multi-zone cushion.")

        # Transfer & progressive line physics
        elif line == "transfer_progressive_line":
            if phys.get("crank_angle_interlock_verified") is False:
                status = "CRITICAL_BLOCK"
                conf -= 0.18
                recs.append("3D transfer-finger crank-angle interlock unverified; hard-block SPM increase.")
            if phys.get("fld_margin_pct", 25.0) < 15.0:
                status = "FAIL" if status != "CRITICAL_BLOCK" else status
                recs.append(f"FLD safety margin {phys['fld_margin_pct']}% < 15%; reduce binder pressure or adjust drawbead.")

        # Hot stamping + post-processing 3D laser physics
        elif line == "hot_stamping_laser_line":
            furnace_c = float(phys.get("furnace_temp_c", 930.0))
            transfer_s = float(phys.get("transfer_time_s", 5.5))
            quench_cs = float(phys.get("quench_rate_c_per_s", 35.0))
            haz_um = float(phys.get("laser_haz_microcrack_um", 20.0))
            max_transfer = float(policy.get("hot_stamp_max_transfer_sec", 7.0))
            max_haz = float(policy.get("laser_max_haz_um", 50.0))
            metrics.update({
                "furnace_temp_c": furnace_c,
                "transfer_time_s": transfer_s,
                "quench_rate_c_per_s": quench_cs,
                "laser_haz_microcrack_um": haz_um,
            })
            if not (900.0 <= furnace_c <= 950.0):
                status = "FAIL"
                recs.append(f"Furnace temp {furnace_c} C outside 900-950 C austenitizing window.")
            if transfer_s > max_transfer or quench_cs < 27.0:
                status = "CRITICAL_BLOCK"
                recs.append(f"Transfer {transfer_s}s (>{max_transfer}s) or quench {quench_cs} C/s (<27 C/s) risks soft ferrite/bainite in crash part.")
            if haz_um > max_haz:
                status = "FAIL" if status != "CRITICAL_BLOCK" else status
                recs.append(f"3D laser HAZ micro-crack {haz_um} um > {max_haz} um limit; retune focal offset & N2 pressure.")

        summary = f"Tool/Die & Process physics ({line}, {status}): {metrics}"
        return AgentFinding(self.name, self.roles, skill_used, status, summary, metrics, recs, round(max(0.5, conf), 3))
