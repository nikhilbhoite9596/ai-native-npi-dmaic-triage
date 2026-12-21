#!/usr/bin/env python3
"""End-to-end runnable example: engineering/blanking.py integrated into ToolDiePhysicsAgent & Governance Pipeline."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.tool_die_physics_agent import ToolDiePhysicsAgent
from dmaic_agentic_triage import run_triage

DEFAULT_POLICY = {
    "min_confidence": 0.82,
    "auto_approve_capex_usd": 15000.0,
    "min_takt_pct": 90.0,
    "min_oee_pct": 80.0,
    "blanking_max_burr_pct": 5.0,
    "hot_stamp_max_transfer_sec": 7.0,
    "laser_max_haz_um": 50.0,
    "crane_max_load_pct": 85.0,
}


def build_base_scenario(scenario_id: str, title: str, blanking_inputs: dict) -> dict:
    return {
        "id": scenario_id,
        "title": title,
        "line_type": "blanking_line",
        "blanking_inputs": blanking_inputs,
        "spc": {
            "cmm_mm": [0.01, -0.02, 0.00, 0.02, -0.01, 0.01, 0.00, -0.01, 0.02, 0.00] * 3,
            "lsl_mm": -0.50,
            "usl_mm": 0.50,
        },
        "oee": {"actual_spm": 45.0, "target_spm": 48.0, "availability": 0.94, "quality": 0.995},
        "equipment_scada": {"tonnage_corner_imbalance_pct": 4.0, "scada_historian_lag_s": 0.5},
        "materials_lab": {"mill_cert_verified": True},
        "machine_shop_cnc": {"springback_morph_required": False, "weld_buildup_pending": False},
        "quality_vse": {"biw_flange_deviation_mm": 0.20, "ppap_package_complete": True},
        "logistics_cranes": {"crane_rated_load_pct": 65.0},
        "planning_spares": {"die_changeover_min": 12.0, "critical_spares_below_min": []},
        "pfmea": {"severity": 6, "occurrence": 2, "detection": 2},
        "financials": {"capex_usd": 5000.0, "scrap_cost_per_hr_usd": 150.0, "downtime_cost_per_hr_usd": 300.0},
    }


def run_case(label: str, scenario: dict) -> None:
    agent = ToolDiePhysicsAgent()
    finding = agent.analyze(scenario, DEFAULT_POLICY)
    decision, synthesis, _ = run_triage(scenario, DEFAULT_POLICY)

    print(f"=== {label} ===")
    print(f"Agent Status       : {finding.status}")
    print(f"Governance Decision: {decision.disposition} (audit_hash={decision.audit_hash})")
    print(f"Roles Engaged      : {synthesis['roles_engaged_count']}/23")
    if "blanking_provenance" in finding.metrics:
        prov = finding.metrics["blanking_provenance"]
        print(
            f"Provenance         : {prov['module_version']} | profile={prov['threshold_profile_version']} "
            f"| mode={prov['input_mode']} | advisory_only={prov['advisory_only']}"
        )
        print(
            f"Static Forces      : F_cut={finding.metrics['estimated_static_cutting_force_kn']} kN, "
            f"F_strip={finding.metrics['estimated_static_stripping_force_kn']} kN, "
            f"F_req={finding.metrics['estimated_static_required_force_kn']} kN "
            f"({finding.metrics['estimated_static_press_utilization_pct']}% of rated capacity)"
        )
        print(
            f"Edge & Nesting     : clearance={finding.metrics['clearance_per_side_pct']}%/side, "
            f"burr={finding.metrics['burr_pct_of_thickness']}%, "
            f"utilization={finding.metrics['material_utilization_pct']}%"
        )
    else:
        print(f"Validation Error   : {finding.metrics.get('error_type')}: {finding.metrics.get('validation_error')}")
    if finding.recommendations:
        print("Findings / Actions :")
        for rec in finding.recommendations:
            print(f"  - {rec}")
    print()


def main() -> None:
    normal_inputs = {
        "material_family": "mild_steel",
        "sheet_thickness_mm": 1.2,
        "cut_perimeter_mm": 2400.0,
        "ultimate_tensile_mpa": 350.0,
        "clearance_value_mm": 0.096,
        "clearance_basis": "per_side",
        "measured_burr_height_mm": 0.04,
        "blank_camber_mm": 0.6,
        "camber_span_mm": 1000.0,
        "nominal_feed_pitch_mm": 620.0,
        "actual_feed_pitch_mm": 620.1,
        "coil_width_mm": 1400.0,
        "blank_area_mm2": 680000.0,
        "blanks_per_pitch": 1,
        "coil_edge_damage_detected": False,
        "press_rated_capacity_kn": 3000.0,
        "stripping_factor": 0.10,
        "safety_factor": 1.25,
    }
    abnormal_inputs = dict(
        normal_inputs,
        clearance_value_mm=0.156,
        measured_burr_height_mm=0.096,
        coil_edge_damage_detected=True,
    )
    invalid_inputs = dict(normal_inputs, sheet_thickness_mm=True)

    run_case("1. Normal Typed Blanking (Mild Steel)", build_base_scenario("e2e_normal", "Normal Mild Steel Blanking", normal_inputs))
    run_case("2. Abnormal Typed Blanking (Over-Clearance, Burr, Edge Damage)", build_base_scenario("e2e_abnormal", "Abnormal Blanking", abnormal_inputs))
    run_case("3. Invalid Input (Boolean Thickness -> Fail-Safe Block)", build_base_scenario("e2e_invalid", "Invalid Blanking Input", invalid_inputs))


if __name__ == "__main__":
    main()
