"""Stage 3A Integration Tests: engineering/blanking.py wired into ToolDiePhysicsAgent & Governance Pipeline."""

import unittest
from unittest.mock import patch

from agents.base import AgentFinding
from agents.tool_die_physics_agent import _LEGACY_QUARANTINED_METRICS, ToolDiePhysicsAgent
from dmaic_agentic_triage import build_scenarios, run_triage
from engineering.blanking import BLANKING_MODULE_VERSION, BlankingInput


def _clean_blanking_scenario(blanking_inputs, scenario_id="typed_blanking_normal"):
    """Builds a full healthy plant scenario for a blanking line so governance reflects blanking outcome."""
    return {
        "id": scenario_id,
        "title": "Blanking Line — Typed Engineering Scenario",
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


def _normal_mild_steel_dict():
    return {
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


class TestBlankingAgentIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = ToolDiePhysicsAgent()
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

    def test_01_normal_typed_blanking_agent_and_governance_auto_approve(self) -> None:
        scenario = _clean_blanking_scenario(_normal_mild_steel_dict(), "typed_mild_steel_normal")
        finding = self.agent.analyze(scenario, self.policy)

        self.assertEqual(finding.status, "PASS")
        self.assertEqual(finding.skill_used, "blanking-line-ops")
        # Agent uses AgentFinding schema default without inventing a custom confidence score
        self.assertEqual(finding.confidence, AgentFinding.__dataclass_fields__["confidence"].default)
        self.assertEqual(finding.metrics["input_mode"], "typed_blanking_inputs")
        self.assertTrue(finding.metrics["advisory_only"])
        self.assertAlmostEqual(finding.metrics["estimated_static_cutting_force_kn"], 806.4, places=3)
        self.assertAlmostEqual(finding.metrics["estimated_static_stripping_force_kn"], 80.64, places=3)
        self.assertAlmostEqual(finding.metrics["estimated_static_required_force_kn"], 1108.8, places=3)
        self.assertAlmostEqual(finding.metrics["estimated_static_press_utilization_pct"], 36.96, places=2)
        self.assertAlmostEqual(finding.metrics["clearance_per_side_pct"], 8.0, places=2)
        self.assertAlmostEqual(finding.metrics["burr_pct_of_thickness"], 3.33, places=2)
        self.assertEqual(finding.metrics["blanking_provenance"]["module_version"], BLANKING_MODULE_VERSION)
        self.assertEqual(finding.metrics["blanking_findings"], [])
        self.assertIn("F_req=1108.8 kN", finding.summary)

        decision, synthesis, _ = run_triage(scenario, self.policy)
        self.assertEqual(decision.disposition, "AUTO_APPROVED")
        self.assertEqual(synthesis["roles_engaged_count"], 23)

    def test_02_normal_dp980_preserves_info_advisory_without_downgrading_pass(self) -> None:
        dp980 = {
            "material_family": "ahss_dp_cp",
            "sheet_thickness_mm": 1.6,
            "cut_perimeter_mm": 1800.0,
            "ultimate_tensile_mpa": 980.0,
            "shear_strength_mpa": 740.0,
            "clearance_value_mm": 0.384,
            "clearance_basis": "total_diametral",
            "measured_burr_height_mm": 0.06,
            "blank_camber_mm": 0.9,
            "camber_span_mm": 1000.0,
            "nominal_feed_pitch_mm": 500.0,
            "actual_feed_pitch_mm": 500.15,
            "coil_width_mm": 1200.0,
            "blank_area_mm2": 450000.0,
            "blanks_per_pitch": 1,
            "coil_edge_damage_detected": False,
            "press_rated_capacity_kn": 5000.0,
            "stripping_factor": 0.12,
            "safety_factor": 1.25,
        }
        scenario = _clean_blanking_scenario(dp980, "typed_dp980_normal")
        finding = self.agent.analyze(scenario, self.policy)

        self.assertEqual(finding.status, "PASS")
        self.assertAlmostEqual(finding.metrics["clearance_per_side_pct"], 12.0, places=2)
        self.assertAlmostEqual(finding.metrics["estimated_static_required_force_kn"], 2983.68, places=2)
        codes = [f["code"] for f in finding.metrics["blanking_findings"]]
        self.assertEqual(codes, ["high_strength_material_review"])
        self.assertTrue(any("high_strength_material_review" in r for r in finding.recommendations))

        decision, _, _ = run_triage(scenario, self.policy)
        self.assertEqual(decision.disposition, "AUTO_APPROVED")

    def test_03_abnormal_typed_blanking_surfaces_findings_and_escalates_human_signoff(self) -> None:
        abnormal = _normal_mild_steel_dict()
        abnormal.update(
            {
                "clearance_value_mm": 0.156,  # 13% per side (> 10% mild_steel window)
                "measured_burr_height_mm": 0.096,  # 8% of thickness (> 5% limit)
                "actual_feed_pitch_mm": 620.8,  # 0.8 mm abs error (> 0.25 mm)
                "coil_edge_damage_detected": True,
                "press_rated_capacity_kn": 1200.0,  # 92.4% utilization (> 85% limit)
            }
        )
        scenario = _clean_blanking_scenario(abnormal, "typed_blanking_abnormal")
        finding = self.agent.analyze(scenario, self.policy)

        self.assertEqual(finding.status, "FAIL")
        codes = {f["code"] for f in finding.metrics["blanking_findings"]}
        self.assertTrue(
            {
                "blanking_over_clearance",
                "blanking_excessive_burr",
                "blanking_feed_pitch_error",
                "blanking_coil_edge_damage",
                "blanking_static_press_utilization_exceeded",
            }.issubset(codes)
        )

        decision, _, _ = run_triage(scenario, self.policy)
        self.assertEqual(decision.disposition, "REQUIRES_HUMAN_SIGNOFF")
        self.assertEqual(decision.gates["process_physics_gate"], "ESCALATE")

    def test_04_policy_burr_override_tightening_accepted_and_weakening_or_malformed_rejected(self) -> None:
        scenario = _clean_blanking_scenario(_normal_mild_steel_dict(), "typed_policy_override")

        # Valid tighter override (3.0% <= 5.0% default) accepted
        tight_policy = dict(self.policy, blanking_max_burr_pct=3.0)  # burr is 3.33% > 3.0%
        finding = self.agent.analyze(scenario, tight_policy)
        self.assertEqual(finding.status, "FAIL")
        codes = [f["code"] for f in finding.metrics["blanking_findings"]]
        self.assertIn("blanking_excessive_burr", codes)
        self.assertIn("+policy_override", finding.metrics["blanking_provenance"]["threshold_profile_version"])

        # Weakening or malformed overrides MUST be rejected -> CRITICAL_BLOCK -> BLOCKED_BY_EVAL
        bad_overrides = [
            ("override_50_pct", 50.0, "ValueError"),
            ("override_0_pct", 0.0, "ValueError"),
            ("override_negative", -1.0, "ValueError"),
            ("override_bool_true", True, "TypeError"),
            ("override_string", "3.0", "TypeError"),
            ("override_nan", float("nan"), "ValueError"),
            ("override_inf", float("inf"), "ValueError"),
        ]
        for label, bad_val, expected_err in bad_overrides:
            with self.subTest(case=label, value=bad_val):
                bad_policy = dict(self.policy, blanking_max_burr_pct=bad_val)
                f_bad = self.agent.analyze(scenario, bad_policy)
                self.assertEqual(f_bad.status, "CRITICAL_BLOCK")
                self.assertEqual(f_bad.confidence, 0.0)
                self.assertEqual(f_bad.metrics["error_type"], expected_err)

                d_bad, _, _ = run_triage(scenario, bad_policy)
                self.assertEqual(d_bad.disposition, "BLOCKED_BY_EVAL")
                self.assertEqual(d_bad.gates["safety_pfmea_gate"], "BLOCK")

    def test_05_invalid_inputs_trigger_failsafe_critical_block_and_blocked_by_eval(self) -> None:
        # Case A: Boolean passed for numeric field (TypeError)
        bad_bool = _normal_mild_steel_dict()
        bad_bool["sheet_thickness_mm"] = True
        sc_bool = _clean_blanking_scenario(bad_bool, "invalid_bool_numeric")
        f_bool = self.agent.analyze(sc_bool, self.policy)
        self.assertEqual(f_bool.status, "CRITICAL_BLOCK")
        self.assertEqual(f_bool.confidence, 0.0)
        self.assertEqual(f_bool.metrics["error_type"], "TypeError")

        d_bool, _, _ = run_triage(sc_bool, self.policy)
        self.assertEqual(d_bool.disposition, "BLOCKED_BY_EVAL")
        self.assertEqual(d_bool.gates["safety_pfmea_gate"], "BLOCK")

        # Case B: Non-finite optional numeric field (ValueError)
        bad_nan = _normal_mild_steel_dict()
        bad_nan["press_rated_capacity_kn"] = float("nan")
        sc_nan = _clean_blanking_scenario(bad_nan, "invalid_nan_optional")
        f_nan = self.agent.analyze(sc_nan, self.policy)
        self.assertEqual(f_nan.status, "CRITICAL_BLOCK")
        self.assertEqual(f_nan.confidence, 0.0)
        self.assertEqual(f_nan.metrics["error_type"], "ValueError")

        # Case C: Per-side clearance >= sheet thickness (ValueError)
        bad_clr = _normal_mild_steel_dict()
        bad_clr["clearance_value_mm"] = 1.2
        sc_clr = _clean_blanking_scenario(bad_clr, "invalid_clearance_ge_thickness")
        d_clr, _, _ = run_triage(sc_clr, self.policy)
        self.assertEqual(d_clr.disposition, "BLOCKED_BY_EVAL")

        # Case D: Non-boolean coil_edge_damage_detected (TypeError)
        bad_flag = _normal_mild_steel_dict()
        bad_flag["coil_edge_damage_detected"] = "yes"
        sc_flag = _clean_blanking_scenario(bad_flag, "invalid_non_bool_flag")
        f_flag = self.agent.analyze(sc_flag, self.policy)
        self.assertEqual(f_flag.status, "CRITICAL_BLOCK")
        self.assertEqual(f_flag.confidence, 0.0)
        self.assertEqual(f_flag.metrics["error_type"], "TypeError")

    def test_06_direct_blanking_input_dataclass_supported_in_agent(self) -> None:
        inp = BlankingInput(**_normal_mild_steel_dict())
        finding = self.agent.analyze({"id": "dc_test", "line_type": "blanking_line", "blanking_inputs": inp}, self.policy)
        self.assertEqual(finding.status, "PASS")
        self.assertEqual(finding.metrics["input_mode"], "typed_blanking_inputs")

    def test_07_legacy_v4_blanking_quarantines_synthetic_metrics_and_preserves_compatibility(self) -> None:
        scenarios = build_scenarios()
        legacy = scenarios["blanking_burr_crane"]
        finding = self.agent.analyze(legacy, self.policy)

        self.assertEqual(finding.status, "FAIL")
        self.assertEqual(finding.metrics["input_mode"], "legacy_v4_physics_adapter")

        # Genuinely mapped legacy measurements are retained
        self.assertAlmostEqual(finding.metrics["burr_pct_of_gauge"], 6.8, places=2)
        self.assertAlmostEqual(finding.metrics["burr_pct_of_thickness"], 6.8, places=2)
        self.assertAlmostEqual(finding.metrics["blade_clearance_pct"], 11.5, places=2)
        self.assertAlmostEqual(finding.metrics["clearance_per_side_pct"], 11.5, places=2)
        self.assertTrue(finding.metrics["coil_edge_damage_detected"])

        # Synthetic reference-geometry metrics MUST be quarantined (None)
        for key in _LEGACY_QUARANTINED_METRICS:
            self.assertIsNone(
                finding.metrics[key],
                msg=f"Synthetic legacy reference metric {key!r} was not quarantined to None",
            )

        # Legacy summary MUST NOT present synthetic F_req or press force
        self.assertNotIn("F_req", finding.summary)
        self.assertNotIn(" kN", finding.summary)

        # Provenance & adapter metadata preserved
        adapter_meta = finding.metrics["blanking_provenance"]["adapter_metadata"]
        self.assertEqual(adapter_meta["quarantined_reference_metrics"], list(_LEGACY_QUARANTINED_METRICS))

        codes = {f["code"] for f in finding.metrics["blanking_findings"]}
        self.assertEqual(
            codes,
            {"blanking_excessive_burr", "blanking_over_clearance", "blanking_coil_edge_damage"},
        )

        decision, synthesis, _ = run_triage(legacy, self.policy)
        self.assertEqual(decision.disposition, "REQUIRES_HUMAN_SIGNOFF")
        self.assertEqual(synthesis["roles_engaged_count"], 23)

    def test_08_unexpected_calculator_exception_triggers_critical_block_and_blocked_by_eval(self) -> None:
        scenario = _clean_blanking_scenario(_normal_mild_steel_dict(), "unexpected_runtime_exception")

        with patch(
            "agents.tool_die_physics_agent.evaluate_blanking",
            side_effect=RuntimeError("simulated solver failure"),
        ):
            finding = self.agent.analyze(scenario, self.policy)
            self.assertEqual(finding.status, "CRITICAL_BLOCK")
            self.assertEqual(finding.confidence, 0.0)
            self.assertEqual(finding.metrics["error_type"], "RuntimeError")
            self.assertIn("simulated solver failure", finding.metrics["unexpected_error"])
            self.assertTrue(finding.metrics["advisory_only"])
            self.assertTrue(any("human engineering verification required" in r.lower() for r in finding.recommendations))

            decision, _, _ = run_triage(scenario, self.policy)
            self.assertEqual(decision.disposition, "BLOCKED_BY_EVAL")
            self.assertEqual(decision.gates["safety_pfmea_gate"], "BLOCK")

    def test_09_non_blanking_lines_and_common_die_checks_preserved(self) -> None:
        scenarios = build_scenarios()
        for key, expected in [
            ("tandem_class_a_double_blank", "BLOCKED_BY_EVAL"),
            ("transfer_split", "REQUIRES_HUMAN_SIGNOFF"),
            ("hot_stamping_laser_quench", "BLOCKED_BY_EVAL"),
            ("npi_ppap_auto_approve", "AUTO_APPROVED"),
        ]:
            decision, _, _ = run_triage(scenarios[key], self.policy)
            self.assertEqual(decision.disposition, expected, msg=f"Regression on {key}")

        # Common die check (recast_layer_unremoved) must still escalate even if blanking passes
        sc_recast = _clean_blanking_scenario(_normal_mild_steel_dict(), "blanking_with_recast")
        sc_recast["physics"] = {"recast_layer_unremoved": True}
        f_recast = self.agent.analyze(sc_recast, self.policy)
        self.assertEqual(f_recast.status, "FAIL")
        self.assertTrue(any("recast layer" in r.lower() for r in f_recast.recommendations))


if __name__ == "__main__":
    unittest.main()
