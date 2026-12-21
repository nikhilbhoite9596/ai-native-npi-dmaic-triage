"""Self-contained Stage 3D End-to-End Hot Stamping (PHS) & 3D Laser Agent Example."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.tool_die_physics_agent import ToolDiePhysicsAgent
from dmaic_agentic_triage import build_scenarios, run_triage


def _base_policy() -> dict:
    return {
        "max_burr_pct": 10.0,
        "crane_max_load_pct": 85.0,
        "min_confidence": 0.72,
        "auto_approve_capex_usd": 25000.0,
        "hot_stamp_max_transfer_sec": 7.0,
        "laser_max_haz_um": 50.0,
    }


def _normal_phs_payload() -> dict:
    return {
        "material_grade": "22mnb5_alsi",
        "sheet_thickness_mm": 1.5,
        "furnace_temp_c": 930.0,
        "transfer_time_s": 5.5,
        "quench_rate_c_per_s": 38.0,
        "laser_haz_microcrack_um": 22.0,
        "ideal_spm": 3.0,
        "availability_ratio": 0.90,
        "quality_ratio": 0.98,
        "furnace_soak_time_s": 240.0,
        "furnace_dew_point_c": -2.0,
        "blank_entry_temp_c": 820.0,
        "part_extraction_temp_c": 165.0,
        "chiller_delta_t_c": 5.2,
        "press_rated_capacity_kn": 12000.0,
        "measured_press_load_kn": 9000.0,
        "measured_hardness_hrc": 49.5,
        "laser_assist_gas_bar": 15.0,
        "actual_gross_jph_running": 168.0,
    }


def _make_scenario(title: str, hs_inputs: dict) -> dict:
    sc = dict(build_scenarios()["npi_ppap_auto_approve"])
    sc["title"] = title
    sc["line_type"] = "hot_stamping_laser_line"
    sc["physics"] = {"blueing_pct": 90.0}
    sc["hot_stamping_inputs"] = hs_inputs
    return sc


def main() -> None:
    agent = ToolDiePhysicsAgent()
    policy = _base_policy()

    sc_ok = _make_scenario("PHS 22MnB5 — Normal Austenitizing, Quench & 3D Laser", _normal_phs_payload())
    f_ok = agent.analyze(sc_ok, policy)
    d_ok, _, _ = run_triage(sc_ok, policy)
    print("=== 1. Normal 22MnB5 Hot Stamping & 3D Laser ===")
    print(f"Agent Status : {f_ok.status} | Disposition : {d_ok.disposition}")
    print(f"Metallurgy   : Furnace={f_ok.metrics['furnace_temp_c']} C | Transfer={f_ok.metrics['transfer_time_s']} s | Quench={f_ok.metrics['quench_rate_c_per_s']} C/s | OEE={f_ok.metrics['oee_pct']}%")

    bad = _normal_phs_payload()
    bad["transfer_time_s"] = 8.4
    bad["quench_rate_c_per_s"] = 21.0
    bad["laser_haz_microcrack_um"] = 68.0
    sc_crit = _make_scenario("PHS 22MnB5 — Martensite Loss & HAZ Crack", bad)
    f_crit = agent.analyze(sc_crit, policy)
    d_crit, _, _ = run_triage(sc_crit, policy)
    print("\n=== 2. Martensite Loss & 3D Laser HAZ Failure ===")
    print(f"Agent Status : {f_crit.status} | Disposition : {d_crit.disposition}")
    for rec in f_crit.recommendations:
        print(f"  * {rec}")


if __name__ == "__main__":
    main()
