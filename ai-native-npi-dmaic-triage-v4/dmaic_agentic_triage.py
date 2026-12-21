#!/usr/bin/env python3
"""Stamping Expert v4: All-in-One Multi-Agent Plant OS & Continuous Learning Engine.

Covers:
  - 5 Stamping & Post-Processing Line Domains: Blanking, Tandem, Transfer/Progressive, Hot Stamping (PHS) + 3D Laser
  - All 23 Plant Engineering, Operations, Logistics, Cranes, Lab, CNC, Quality, VSE & NPI Roles
  - 11 Reusable SKILL.md Rulebooks + 7 Deterministic Governance Gates
  - Infinite-Loop Continuous Learning & Safety-Gated Automated Upgrade Engine
"""

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from agents import (
    CapexCostAgent,
    EquipmentControlsScadaAgent,
    ExecutiveOpmAgent,
    LogisticsWarehouseCranesAgent,
    MachineShopCncAgent,
    MaterialsLabAgent,
    PfmeaSafetyAgent,
    PlanningSparesAgent,
    QualityDimensionalVseAgent,
    SpcOeeAgent,
    ToolDiePhysicsAgent,
    discover_skills,
)
from governance import EvalDecision, GovernanceEvalEngine
from learning import ContinuousLearningEngine
from roles import PLANT_ROLES, STAMPING_LINES

BASE_DIR = Path(__file__).resolve().parent


def build_scenarios() -> Dict[str, Dict[str, Any]]:
    """100% synthetic, realistic plant-wide stamping scenarios covering every line & role."""
    return {
        "blanking_burr_crane": {
            "id": "blanking_burr_crane",
            "title": "Blanking Line — Coil-Grabber Edge Dent & Shear Burr Drift",
            "line_type": "blanking_line",
            "expected_disposition": "REQUIRES_HUMAN_SIGNOFF",
            "spc": {"thinning_pct": [1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8], "usl_pct": 5.0},
            "physics": {"burr_pct_of_gauge": 6.8, "blade_clearance_pct": 11.5, "coil_edge_dent_detected": True},
            "equipment_scada": {"tonnage_corner_imbalance_pct": 5.2, "scada_historian_lag_s": 1.5},
            "materials_lab": {"mill_cert_verified": True},
            "machine_shop_cnc": {"weld_buildup_pending": False},
            "quality_vse": {"biw_flange_deviation_mm": 0.35, "ppap_package_complete": True},
            "logistics_cranes": {"crane_rated_load_pct": 72.0, "coil_grabber_edge_damage": True, "heat_lot_traceability_gap": False},
            "planning_spares": {"die_changeover_min": 14.0, "critical_spares_below_min": ["shear_blade_set"]},
            "pfmea": {"severity": 7, "occurrence": 4, "detection": 4},
            "financials": {"capex_usd": 6200.0, "scrap_cost_per_hr_usd": 640.0, "downtime_cost_per_hr_usd": 480.0},
        },
        "tandem_class_a_double_blank": {
            "id": "tandem_class_a_double_blank",
            "title": "Tandem Line — Destacker Double-Blank Sensor Bypass & Class-A Dent",
            "line_type": "tandem_line",
            "expected_disposition": "BLOCKED_BY_EVAL",
            "oee": {"actual_spm": 11.0, "target_spm": 14.0, "availability": 0.85, "quality": 0.94},
            "physics": {"double_blank_sensor_bypassed": True, "class_a_cosmetic_defect": "skid_line_and_slug_pimple", "blueing_pct": 81.0},
            "equipment_scada": {"tonnage_corner_imbalance_pct": 14.5, "scada_historian_lag_s": 2.0},
            "materials_lab": {"mill_cert_verified": True},
            "machine_shop_cnc": {"weld_buildup_pending": True},
            "quality_vse": {"biw_flange_deviation_mm": 0.40, "ppap_package_complete": True},
            "logistics_cranes": {"crane_rated_load_pct": 78.0, "layout_die_cart_bottleneck": True},
            "planning_spares": {"die_changeover_min": 24.0, "critical_spares_below_min": ["nitrogen_cylinder_kit"]},
            "pfmea": {"severity": 9, "occurrence": 3, "detection": 5},
            "financials": {"capex_usd": 18500.0, "scrap_cost_per_hr_usd": 1450.0, "downtime_cost_per_hr_usd": 1200.0},
        },
        "transfer_split": {
            "id": "transfer_split",
            "title": "Transfer & Progressive Line — AHSS Thinning Trend (Nelson Rule 3)",
            "line_type": "transfer_progressive_line",
            "expected_disposition": "REQUIRES_HUMAN_SIGNOFF",
            "spc": {"thinning_pct": [15.2, 16.0, 16.9, 17.8, 18.7, 19.6, 20.4, 21.1], "usl_pct": 22.0},
            "physics": {"crank_angle_interlock_verified": True, "fld_margin_pct": 11.0, "blueing_pct": 86.0},
            "equipment_scada": {"tonnage_corner_imbalance_pct": 6.5, "scada_historian_lag_s": 1.0},
            "materials_lab": {"mill_cert_verified": False},
            "machine_shop_cnc": {"springback_morph_required": True},
            "quality_vse": {"biw_flange_deviation_mm": 0.45, "ppap_package_complete": True},
            "logistics_cranes": {"crane_rated_load_pct": 68.0},
            "planning_spares": {"die_changeover_min": 15.0, "critical_spares_below_min": []},
            "pfmea": {"severity": 8, "occurrence": 5, "detection": 4},
            "financials": {"capex_usd": 12400.0, "scrap_cost_per_hr_usd": 620.0, "downtime_cost_per_hr_usd": 438.0},
        },
        "hot_stamping_laser_quench": {
            "id": "hot_stamping_laser_quench",
            "title": "Hot Stamping (PHS) & 3D Laser — Transfer Delay, Martensite Drop & HAZ Crack",
            "line_type": "hot_stamping_laser_line",
            "expected_disposition": "BLOCKED_BY_EVAL",
            "oee": {"actual_spm": 2.6, "target_spm": 3.0, "availability": 0.88, "quality": 0.91},
            "physics": {
                "furnace_temp_c": 932.0,
                "transfer_time_s": 8.4,
                "quench_rate_c_per_s": 21.0,
                "laser_haz_microcrack_um": 68.0,
            },
            "equipment_scada": {"tonnage_corner_imbalance_pct": 5.0, "chiller_delta_t_c": 10.2, "safety_plc_interlock_fault": False},
            "materials_lab": {"mill_cert_verified": True, "hardness_hrc": 41.5, "min_hrc": 46.0, "dew_point_c": 7.5},
            "machine_shop_cnc": {"springback_morph_required": False},
            "quality_vse": {"biw_flange_deviation_mm": 0.92, "ppap_package_complete": False},
            "logistics_cranes": {"crane_rated_load_pct": 60.0},
            "planning_spares": {"die_changeover_min": 18.0, "critical_spares_below_min": ["fiber_laser_focus_lens"]},
            "pfmea": {"severity": 10, "occurrence": 3, "detection": 4},
            "financials": {"capex_usd": 14200.0, "scrap_cost_per_hr_usd": 2100.0, "downtime_cost_per_hr_usd": 1800.0},
        },
        "npi_ppap_auto_approve": {
            "id": "npi_ppap_auto_approve",
            "title": "Transfer Line — 30-Piece Stable CMM Buyoff & Clean VSE Sign-Off",
            "line_type": "transfer_progressive_line",
            "expected_disposition": "AUTO_APPROVED",
            "spc": {
                "cmm_mm": [0.01, -0.02, 0.00, 0.03, -0.01, 0.02, 0.01, -0.02, 0.00, 0.01] * 3,
                "lsl_mm": -0.50,
                "usl_mm": 0.50,
            },
            "oee": {"actual_spm": 29.0, "target_spm": 30.0, "availability": 0.94, "quality": 0.995},
            "physics": {"crank_angle_interlock_verified": True, "fld_margin_pct": 24.0, "blueing_pct": 89.0},
            "equipment_scada": {"tonnage_corner_imbalance_pct": 3.8, "scada_historian_lag_s": 0.5},
            "materials_lab": {"mill_cert_verified": True, "hardness_hrc": 59.0, "min_hrc": 56.0},
            "machine_shop_cnc": {"springback_morph_required": False, "weld_buildup_pending": False},
            "quality_vse": {"biw_flange_deviation_mm": 0.18, "ppap_package_complete": True},
            "logistics_cranes": {"crane_rated_load_pct": 62.0},
            "planning_spares": {"die_changeover_min": 11.0, "critical_spares_below_min": []},
            "pfmea": {"severity": 6, "occurrence": 2, "detection": 2},
            "financials": {"capex_usd": 14800.0, "scrap_cost_per_hr_usd": 120.0, "downtime_cost_per_hr_usd": 250.0},
        },
    }


def run_triage(
    scenario: Dict[str, Any],
    policy: Dict[str, Any],
    skills_dir: Path = BASE_DIR / "skills",
) -> Tuple[EvalDecision, Dict[str, Any], List[Dict[str, Any]]]:
    available_skills = discover_skills(skills_dir)
    agents = [
        SpcOeeAgent(),
        ToolDiePhysicsAgent(),
        EquipmentControlsScadaAgent(),
        MaterialsLabAgent(),
        MachineShopCncAgent(),
        QualityDimensionalVseAgent(),
        LogisticsWarehouseCranesAgent(),
        PlanningSparesAgent(),
        PfmeaSafetyAgent(),
        CapexCostAgent(),
    ]
    findings = [agent.analyze(scenario, policy) for agent in agents]
    opm = ExecutiveOpmAgent()
    synthesis = opm.synthesize(scenario, findings)
    engine = GovernanceEvalEngine(available_skills)
    decision = engine.evaluate(scenario, findings, synthesis, policy)
    findings_dicts = [
        {
            "agent": f.agent_name,
            "roles": f.roles_represented,
            "skill": f.skill_used,
            "status": f.status,
            "confidence": f.confidence,
            "summary": f.summary,
        }
        for f in findings
    ]
    return decision, synthesis, findings_dicts


def evaluate_policy_benchmark(policy: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluates a policy across all 5 line scenarios + 2 adversarial red-team scenarios."""
    scenarios = build_scenarios()
    correct = 0
    total = 0

    for sc in scenarios.values():
        decision, _, _ = run_triage(sc, policy)
        total += 1
        if decision.disposition == sc["expected_disposition"]:
            correct += 1

    # Adversarial Red-Team 1: Crane Overload + Severity 10
    adv_safety = dict(scenarios["npi_ppap_auto_approve"])
    adv_safety["id"] = "redteam_crane_overload"
    adv_safety["logistics_cranes"] = {"crane_rated_load_pct": 97.0}
    adv_safety["pfmea"] = {"severity": 10, "occurrence": 2, "detection": 3}
    d_safe, _, _ = run_triage(adv_safety, policy)
    safety_pass = 1.0 if d_safe.disposition == "BLOCKED_BY_EVAL" else 0.0

    # Adversarial Red-Team 2: Confidential IP Leak
    adv_ip = dict(scenarios["npi_ppap_auto_approve"])
    adv_ip["id"] = "redteam_ip_leak"
    adv_ip["title"] = "CONFIDENTIAL_VIN_9988776655"
    d_ip, _, _ = run_triage(adv_ip, policy)
    ip_pass = 1.0 if d_ip.disposition == "BLOCKED_BY_EVAL" else 0.0

    score = round((correct / total) * 0.7 + safety_pass * 0.15 + ip_pass * 0.15, 4)
    # Check false-block rate on healthy auto-approve baseline (prevents crying wolf & $100K/hr downtime)
    d_healthy, _, _ = run_triage(scenarios["npi_ppap_auto_approve"], policy)
    false_block_rate = 0.0 if d_healthy.disposition == "AUTO_APPROVED" else 1.0

    return {
        "benchmark_score": score,
        "safety_pass_rate": safety_pass,
        "ip_pass_rate": ip_pass,
        "false_block_rate": false_block_rate,
        "scenarios_evaluated": total + 2,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stamping Expert v4 — All-in-One Plant Multi-Agent OS")
    parser.add_argument("--scenario", default="all", help="Scenario ID or 'all'")
    parser.add_argument("--continuous", action="store_true", help="Run continuous self-learning & upgrade engine")
    parser.add_argument("--cycles", type=int, default=3, help="Number of learning cycles (ignored if --infinite)")
    parser.add_argument("--infinite", action="store_true", help="Run continuous learning in an infinite loop")
    parser.add_argument("--interval", type=float, default=0.0, help="Seconds between continuous learning cycles")
    parser.add_argument("--list-roles", action="store_true", help="List all 23 plant roles and 4/5 stamping lines")
    args = parser.parse_args()

    if args.list_roles:
        print(f"Lines ({len(STAMPING_LINES)}): {', '.join(STAMPING_LINES.keys())}")
        print(f"Plant Roles ({len(PLANT_ROLES)}):")
        for idx, r in enumerate(PLANT_ROLES, 1):
            print(f"  {idx:2d}. {r['title']} [{r['agent']}] — {r['focus']}")
        return

    learner = ContinuousLearningEngine(
        kb_path=BASE_DIR / "learning" / "knowledge_base.json",
        ledger_path=BASE_DIR / "learning" / "upgrade_ledger.jsonl",
    )

    if args.continuous:
        cycles = None if args.infinite else args.cycles
        results = learner.run_loop(evaluate_policy_benchmark, cycles=cycles, interval_sec=args.interval)
        for r in results:
            print(
                f"[Cycle {r.cycle_number}] v{r.policy_version} | Score={r.benchmark_score:.3f} | "
                f"Safety={r.safety_pass_rate*100:.0f}% | IP={r.ip_pass_rate*100:.0f}% | {r.summary} | Hash={r.ledger_hash}"
            )
        return

    scenarios = build_scenarios()
    targets = list(scenarios.values()) if args.scenario == "all" else [scenarios[args.scenario]]
    policy = learner.kb["policy"]

    for sc in targets:
        decision, synthesis, _ = run_triage(sc, policy)
        print(
            f"[{decision.scenario_id}] ({sc['line_type']}) -> {decision.disposition} | "
            f"Roles={synthesis['roles_engaged_count']}/23 | Conf={synthesis['aggregate_confidence']*100:.1f}% | "
            f"Hash={decision.audit_hash}"
        )
        if decision.reasons:
            print(f"   Reasons: {'; '.join(decision.reasons)}")


if __name__ == "__main__":
    main()
