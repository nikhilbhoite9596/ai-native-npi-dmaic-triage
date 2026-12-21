"""Self-contained Stage 3C End-to-End Transfer Stamping Agent & Governance Example.

Demonstrates ToolDiePhysicsAgent -> engineering.transfer.evaluate_transfer -> Governance
Eval Engine across three scenarios (with zero imports from `tests.*`):
  1. Normal 6-station mild-steel transfer press -> PASS / AUTO_APPROVED
  2. Abnormal forming & tight crank margin -> FAIL / REQUIRES_HUMAN_SIGNOFF
  3. Unverified crank-angle interlock + negative crank margin -> CRITICAL_BLOCK / BLOCKED_BY_EVAL
"""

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


def _normal_transfer_payload() -> dict:
    return {
        "material_family": "mild_steel",
        "sheet_thickness_mm": 1.2,
        "ultimate_tensile_mpa": 360.0,
        "press_rated_capacity_kn": 30000.0,
        "stations": [
            {"station_id": "ST1", "operation_type": "draw", "measured_load_kn": 4500.0, "x_position_mm": -1000.0, "station_rated_capacity_kn": 6000.0},
            {"station_id": "ST2", "operation_type": "trim_pierce", "measured_load_kn": 4000.0, "x_position_mm": -600.0, "station_rated_capacity_kn": 5500.0},
            {"station_id": "ST3", "operation_type": "flange", "measured_load_kn": 3500.0, "x_position_mm": -200.0, "station_rated_capacity_kn": 5000.0},
            {"station_id": "ST4", "operation_type": "restrike", "measured_load_kn": 3500.0, "x_position_mm": 200.0, "station_rated_capacity_kn": 5000.0},
            {"station_id": "ST5", "operation_type": "cam_pierce", "measured_load_kn": 3800.0, "x_position_mm": 600.0, "station_rated_capacity_kn": 5500.0},
            {"station_id": "ST6", "operation_type": "cam_flange", "measured_load_kn": 3700.0, "x_position_mm": 1000.0, "station_rated_capacity_kn": 5500.0},
        ],
        "ideal_spm": 20.0,
        "available_crank_window_deg": 200.0,
        "required_transfer_angle_deg": 176.0,
        "crank_angle_interlock_verified": True,
        "measured_thinning_pct": 16.0,
        "fld_safety_margin_pct": 22.0,
        "availability_ratio": 0.92,
        "quality_ratio": 0.99,
        "rated_eccentric_moment_knm": 2500.0,
        "rated_press_energy_kj": 800.0,
        "measured_press_energy_kj": 480.0,
        "nominal_transfer_pitch_mm": 400.0,
        "measured_transfer_pitch_mm": 400.12,
        "measured_springback_deg": 1.1,
        "flange_deviation_mm": 0.25,
        "dimensional_cpk": 1.52,
        "actual_gross_jph_running": 1140.0,
    }


def _make_scenario(title: str, transfer_inputs: dict) -> dict:
    sc = dict(build_scenarios()["npi_ppap_auto_approve"])
    sc["title"] = title
    sc["line_type"] = "transfer_progressive_line"
    sc["physics"] = {"blueing_pct": 90.0}
    sc["transfer_inputs"] = transfer_inputs
    return sc


def main() -> None:
    agent = ToolDiePhysicsAgent()
    policy = _base_policy()

    # 1. Normal typed transfer press -> AUTO_APPROVED
    sc_ok = _make_scenario("Transfer Press — Normal 6-Station Buyoff", _normal_transfer_payload())
    phys_ok = agent.analyze(sc_ok, policy)
    dec_ok, _, _ = run_triage(sc_ok, policy)
    print("=== 1. Normal 6-Station Transfer Press ===")
    print(f"Agent Status : {phys_ok.status} | Disposition : {dec_ok.disposition}")
    print(
        f"Press Load   : {phys_ok.metrics['total_press_load_kn']} kN ({phys_ok.metrics['press_load_utilization_pct']}%) | "
        f"CrankMargin={phys_ok.metrics['crank_angle_margin_deg']} deg | OEE={phys_ok.metrics['oee_pct']}%"
    )

    # 2. Abnormal forming & tight crank margin -> REQUIRES_HUMAN_SIGNOFF
    bad_form = _normal_transfer_payload()
    bad_form["measured_thinning_pct"] = 27.5
    bad_form["available_crank_window_deg"] = 186.0
    sc_fail = _make_scenario("Transfer Press — Excessive Thinning & Low Crank Margin", bad_form)
    phys_fail = agent.analyze(sc_fail, policy)
    dec_fail, _, _ = run_triage(sc_fail, policy)
    print("\n=== 2. Forming & Crank Margin Failure ===")
    print(f"Agent Status : {phys_fail.status} | Disposition : {dec_fail.disposition}")
    for rec in phys_fail.recommendations:
        print(f"  * {rec}")

    # 3. Safety interlock unverified + collision risk -> BLOCKED_BY_EVAL
    crit = _normal_transfer_payload()
    crit["crank_angle_interlock_verified"] = False
    crit["available_crank_window_deg"] = 170.0
    sc_crit = _make_scenario("Transfer Press — Interlock Unverified & Collision Risk", crit)
    phys_crit = agent.analyze(sc_crit, policy)
    dec_crit, _, _ = run_triage(sc_crit, policy)
    print("\n=== 3. Safety Interlock & Collision Risk ===")
    print(f"Agent Status : {phys_crit.status} | Disposition : {dec_crit.disposition}")
    for rec in phys_crit.recommendations:
        print(f"  * {rec}")


if __name__ == "__main__":
    main()
