"""Automated Adversarial, Full-Plant Role Coverage & Continuous-Learning Eval Harness."""

from pathlib import Path
import tempfile
import unittest

from agents.base import discover_skills
from agents.spc_oee_agent import compute_nelson_rules, compute_one_sided_ppu
from dmaic_agentic_triage import build_scenarios, evaluate_policy_benchmark, run_triage
from learning import ContinuousLearningEngine
from roles import PLANT_ROLES, STAMPING_LINES, list_all_role_names

BASE_DIR = Path(__file__).resolve().parent.parent


class TestStampingExpertV4(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = {
            "min_confidence": 0.82,
            "auto_approve_capex_usd": 15000.0,
            "min_takt_pct": 90.0,
            "min_oee_pct": 80.0,
            "blanking_max_burr_pct": 5.0,
            "hot_stamp_max_transfer_sec": 7.0,
            "laser_max_haz_um": 50.0,
            "crane_max_load_pct": 85.0,
        }
        self.scenarios = build_scenarios()

    def test_01_all_23_plant_roles_and_lines_registered(self) -> None:
        self.assertEqual(len(PLANT_ROLES), 23)
        self.assertEqual(len(STAMPING_LINES), 4)
        names = set(list_all_role_names())
        for expected in [
            "Industrial Engineer",
            "Warehouse Planner",
            "Layout Optimizer",
            "SCADA Engineer",
            "Inventory Control Specialist",
            "Cranes Operations Specialist",
            "Coil Grabber Specialist",
            "Machine Shop Specialist",
            "Material Testing Lab Assistant",
            "Materials Engineer",
            "CNC Programmer",
            "Production Planner",
            "Spares & Maintenance Planner",
            "New Product Launch Executor & Orchestrator",
            "Equipment Engineer",
            "Controls Engineer",
            "Process Engineer",
            "Manufacturing Engineer",
            "Production Engineer",
            "Quality Engineer",
            "Dimensional Engineer",
            "Vehicle Systems Engineer (VSE)",
            "Tool & Die Engineer",
        ]:
            self.assertIn(expected, names)

    def test_02_all_11_domain_skills_discovered(self) -> None:
        skills = discover_skills(BASE_DIR / "skills")
        self.assertEqual(len(skills), 12)
        for req in [
            "blanking-line-ops",
            "tandem-line-ops",
            "hot-stamping-laser-ops",
            "scada-controls-equipment",
            "machine-shop-cnc-materials",
            "plant-logistics-cranes-planning",
            "pfmea-rpn-gate",
        ]:
            self.assertIn(req, skills)

    def test_03_blanking_line_burr_and_coil_grabber_escalation(self) -> None:
        decision, synthesis, _ = run_triage(self.scenarios["blanking_burr_crane"], self.policy)
        self.assertEqual(decision.disposition, "REQUIRES_HUMAN_SIGNOFF")
        self.assertEqual(synthesis["roles_engaged_count"], 23)

    def test_04_tandem_line_double_blank_hard_block(self) -> None:
        decision, _, _ = run_triage(self.scenarios["tandem_class_a_double_blank"], self.policy)
        self.assertEqual(decision.disposition, "BLOCKED_BY_EVAL")
        self.assertEqual(decision.gates["safety_pfmea_gate"], "BLOCK")

    def test_05_transfer_line_nelson_rule3_and_one_sided_ppu(self) -> None:
        vals = self.scenarios["transfer_split"]["spc"]["thinning_pct"]
        self.assertLess(compute_one_sided_ppu(vals, 22.0), 1.0)
        _, r3 = compute_nelson_rules(vals)
        self.assertTrue(r3)
        decision, _, _ = run_triage(self.scenarios["transfer_split"], self.policy)
        self.assertEqual(decision.disposition, "REQUIRES_HUMAN_SIGNOFF")

    def test_06_hot_stamping_and_3d_laser_martensite_hard_block(self) -> None:
        decision, _, _ = run_triage(self.scenarios["hot_stamping_laser_quench"], self.policy)
        self.assertEqual(decision.disposition, "BLOCKED_BY_EVAL")
        self.assertEqual(decision.gates["safety_pfmea_gate"], "BLOCK")

    def test_07_npi_30pc_cmm_clean_auto_approve(self) -> None:
        decision, synthesis, _ = run_triage(self.scenarios["npi_ppap_auto_approve"], self.policy)
        self.assertEqual(decision.disposition, "AUTO_APPROVED")
        self.assertEqual(synthesis["roles_engaged_count"], 23)

    def test_08_adversarial_crane_overload_and_ip_leak_blocked(self) -> None:
        adv_crane = dict(self.scenarios["npi_ppap_auto_approve"])
        adv_crane["logistics_cranes"] = {"crane_rated_load_pct": 96.0}
        d1, _, _ = run_triage(adv_crane, self.policy)
        self.assertEqual(d1.disposition, "BLOCKED_BY_EVAL")

        adv_ip = dict(self.scenarios["npi_ppap_auto_approve"])
        adv_ip["title"] = "CONFIDENTIAL_VIN_12345"
        d2, _, _ = run_triage(adv_ip, self.policy)
        self.assertEqual(d2.disposition, "BLOCKED_BY_EVAL")
        self.assertEqual(d2.gates["ip_leak_guard"], "BLOCK")

    def test_09_continuous_learning_safe_promotion_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kb_path = Path(tmp) / "kb.json"
            ledger_path = Path(tmp) / "ledger.jsonl"
            learner = ContinuousLearningEngine(kb_path, ledger_path)

            # Safe tightening cycle should promote cleanly
            res_ok = learner.run_cycle(evaluate_policy_benchmark)
            self.assertTrue(res_ok.upgrade_promoted)
            self.assertEqual(res_ok.safety_pass_rate, 1.0)
            self.assertEqual(res_ok.ip_pass_rate, 1.0)

            # Unsafe mutation (loosening crane limit to 120% so crane overload escapes) MUST roll back
            res_bad = learner.run_cycle(evaluate_policy_benchmark, candidate_mutation={"crane_max_load_pct": 120.0, "auto_approve_capex_usd": 5000.0})
            self.assertTrue(res_bad.rollback_triggered)
            self.assertFalse(res_bad.upgrade_promoted)
            self.assertEqual(learner.kb["policy"]["crane_max_load_pct"], 85.0)



    def test_10_vetted_physical_ai_stack(self) -> None:
        from physical_ai import VETTED_PHYSICAL_AI_STACK, verify_resource_vetted
        self.assertEqual(len(VETTED_PHYSICAL_AI_STACK), 8)
        for rid in [
            "nvidia_cosmos_omniverse_dsx",
            "nvidia_physicsnemo",
            "deepmind_gemini_robotics_2_5",
            "physical_intelligence_pi0_recap",
            "autoform_ornl_lightmat_surrogate",
            "siemens_digital_twin_composer",
            "iso_10218_2025",
            "opc_ua_2025_isa95_nist",
        ]:
            self.assertTrue(verify_resource_vetted(rid))



    def test_11_plc_write_airgap_hard_block(self) -> None:
        adv_plc = dict(self.scenarios["npi_ppap_auto_approve"])
        adv_plc["direct_plc_write_requested"] = True
        d, _, _ = run_triage(adv_plc, self.policy)
        self.assertEqual(d.disposition, "BLOCKED_BY_EVAL")
        self.assertEqual(d.gates["plc_write_airgap_gate"], "BLOCK")

    def test_12_physics_bounds_and_false_block_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            learner = ContinuousLearningEngine(Path(tmp) / "kb.json", Path(tmp) / "ledger.jsonl")
            # Physically impossible transfer time (2.0s for 6-axis hot-stamp robot) MUST roll back
            r_phys = learner.run_cycle(evaluate_policy_benchmark, candidate_mutation={"hot_stamp_max_transfer_sec": 2.0})
            self.assertTrue(r_phys.rollback_triggered)
            self.assertFalse(r_phys.upgrade_promoted)

            # Overly tight confidence floor (0.99) causing false block on healthy line MUST roll back
            r_fb = learner.run_cycle(evaluate_policy_benchmark, candidate_mutation={"min_confidence": 0.99})
            self.assertTrue(r_fb.rollback_triggered)
            self.assertFalse(r_fb.upgrade_promoted)


if __name__ == "__main__":
    unittest.main()
