"""End-to-end Stage 3B integration example: engineering/tandem.py via ToolDiePhysicsAgent & governance.

Self-contained example (no dependency on test modules).
"""

from pathlib import Path
import sys
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dmaic_agentic_triage import build_scenarios, run_triage


def _build_normal_tandem_inputs() -> Dict[str, Any]:
    return {
        "material_family": "mild_steel",
        "sheet_thickness_mm": 0.75,
        "ultimate_tensile_mpa": 320.0,
        "stations": [
            {
                "station_id": "OP10_DRAW",
                "operation_type": "draw",
                "rated_capacity_kn": 20000.0,
                "measured_peak_load_kn": 12400.0,
                "corner_loads_kn": [3150.0, 3100.0, 3100.0, 3050.0],
                "cycle_time_s": 4.2,
                "rated_energy_kj": 600.0,
                "measured_work_energy_kj": 300.0,
            },
            {
                "station_id": "OP20_TRIM",
                "operation_type": "trim_pierce",
                "rated_capacity_kn": 10000.0,
                "measured_peak_load_kn": 5800.0,
                "corner_loads_kn": [1470.0, 1450.0, 1450.0, 1430.0],
                "cycle_time_s": 4.0,
                "rated_energy_kj": 300.0,
                "measured_work_energy_kj": 120.0,
            },
            {
                "station_id": "OP30_FLANGE",
                "operation_type": "flange",
                "rated_capacity_kn": 10000.0,
                "measured_peak_load_kn": 5200.0,
                "corner_loads_kn": [1320.0, 1300.0, 1300.0, 1280.0],
                "cycle_time_s": 4.1,
                "rated_energy_kj": 250.0,
                "measured_work_energy_kj": 90.0,
            },
            {
                "station_id": "OP40_PIERCE",
                "operation_type": "cam_pierce",
                "rated_capacity_kn": 8000.0,
                "measured_peak_load_kn": 3600.0,
                "corner_loads_kn": [910.0, 900.0, 900.0, 890.0],
                "cycle_time_s": 3.9,
                "rated_energy_kj": 200.0,
                "measured_work_energy_kj": 60.0,
            },
        ],
        "transfers": [
            {
                "from_station_id": "OP10_DRAW",
                "to_station_id": "OP20_TRIM",
                "transfer_time_s": 2.10,
                "available_window_s": 2.60,
                "position_error_x_mm": 0.12,
                "position_error_y_mm": 0.09,
                "orientation_error_deg": 0.15,
                "buffer_wip_count": 1,
                "buffer_capacity": 2,
            },
            {
                "from_station_id": "OP20_TRIM",
                "to_station_id": "OP30_FLANGE",
                "transfer_time_s": 2.00,
                "available_window_s": 2.55,
                "position_error_x_mm": 0.10,
                "position_error_y_mm": 0.10,
                "orientation_error_deg": 0.10,
                "buffer_wip_count": 1,
                "buffer_capacity": 2,
            },
            {
                "from_station_id": "OP30_FLANGE",
                "to_station_id": "OP40_PIERCE",
                "transfer_time_s": 1.95,
                "available_window_s": 2.50,
                "position_error_x_mm": 0.08,
                "position_error_y_mm": 0.06,
                "orientation_error_deg": 0.12,
                "buffer_wip_count": 1,
                "buffer_capacity": 2,
            },
        ],
        "cushion_force_kn": 2400.0,
        "binder_contact_area_mm2": 600000.0,
        "measured_thinning_pct": 16.5,
        "fld_safety_margin_pct": 22.0,
        "double_blank_sensor_bypassed": False,
        "availability_ratio": 0.92,
        "quality_ratio": 0.99,
        "cushion_zone_forces_kn": [610.0, 600.0, 600.0, 590.0],
        "cushion_zone_rated_kn": [800.0, 800.0, 800.0, 800.0],
        "binder_blueing_pct": 92.0,
        "draw_in_asymmetry_mm": 1.2,
        "measured_springback_deg": 0.8,
        "flange_deviation_mm": 0.25,
        "dimensional_cpk": 1.52,
        "actual_gross_jph_running": 800.0,
        "target_spm": 14.0,
    }


def _wrap_tandem_scenario(tandem_inputs: Dict[str, Any], scenario_id: str) -> Dict[str, Any]:
    return {
        "id": scenario_id,
        "title": "Tandem Line — Typed Engineering Scenario",
        "line_type": "tandem_line",
        "tandem_inputs": tandem_inputs,
        "spc": {
            "cmm_mm": [0.01, -0.02, 0.00, 0.02, -0.01, 0.01, 0.00, -0.01, 0.02, 0.00] * 3,
            "lsl_mm": -0.50,
            "usl_mm": 0.50,
        },
        "oee": {"actual_spm": 13.5, "target_spm": 14.0, "availability": 0.92, "quality": 0.99},
        "equipment_scada": {"tonnage_corner_imbalance_pct": 3.0, "scada_historian_lag_s": 0.5},
        "materials_lab": {"mill_cert_verified": True},
        "machine_shop_cnc": {"springback_morph_required": False, "weld_buildup_pending": False},
        "quality_vse": {"biw_flange_deviation_mm": 0.20, "ppap_package_complete": True},
        "logistics_cranes": {"crane_rated_load_pct": 65.0},
        "planning_spares": {"die_changeover_min": 12.0, "critical_spares_below_min": []},
        "pfmea": {"severity": 6, "occurrence": 2, "detection": 2},
        "financials": {"capex_usd": 5000.0, "scrap_cost_per_hr_usd": 150.0, "downtime_cost_per_hr_usd": 300.0},
    }


def main() -> None:
    policy = {
        "min_confidence": 0.82,
        "auto_approve_capex_usd": 15000.0,
        "min_takt_pct": 90.0,
        "min_oee_pct": 80.0,
        "blanking_max_burr_pct": 5.0,
        "hot_stamp_max_transfer_sec": 7.0,
        "laser_max_haz_um": 50.0,
        "crane_max_load_pct": 85.0,
    }

    # 1. Typed normal 4-press tandem scenario -> PASS -> AUTO_APPROVED
    sc_ok = _wrap_tandem_scenario(_build_normal_tandem_inputs(), "e2e_tandem_normal")
    d_ok, syn_ok, _ = run_triage(sc_ok, policy)
    print(f"1. Typed Normal Tandem   : disposition={d_ok.disposition} | roles={syn_ok['roles_engaged_count']}")

    # 2. Typed critical block (negative transfer margin) -> CRITICAL_BLOCK -> BLOCKED_BY_EVAL
    bad_xfer = _build_normal_tandem_inputs()
    bad_xfer["transfers"][0]["transfer_time_s"] = 2.75
    bad_xfer["transfers"][0]["available_window_s"] = 2.60
    sc_blk = _wrap_tandem_scenario(bad_xfer, "e2e_tandem_neg_margin")
    d_blk, _, _ = run_triage(sc_blk, policy)
    print(f"2. Typed Negative Margin : disposition={d_blk.disposition} | safety_gate={d_blk.gates['safety_pfmea_gate']}")

    # 3. Legacy v4.2 tandem scenario -> CRITICAL_BLOCK -> BLOCKED_BY_EVAL (synthetic metrics & findings quarantined)
    sc_leg = build_scenarios()["tandem_class_a_double_blank"]
    d_leg, _, _ = run_triage(sc_leg, policy)
    print(f"3. Legacy v4.2 Tandem    : disposition={d_leg.disposition} | safety_gate={d_leg.gates['safety_pfmea_gate']}")


if __name__ == "__main__":
    main()
