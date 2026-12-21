"""Stage 3B Integration Tests: engineering/tandem.py wired into ToolDiePhysicsAgent & Governance Pipeline."""

from dataclasses import replace
import unittest
from unittest.mock import patch

from agents.base import AgentFinding
from agents.tool_die_physics_agent import (
    _LEGACY_TANDEM_ALLOWED_FINDING_CODES,
    _LEGACY_TANDEM_QUARANTINED_METRICS,
    ToolDiePhysicsAgent,
)
from dmaic_agentic_triage import build_scenarios, run_triage
from engineering.tandem import (
    TANDEM_MODULE_VERSION,
    InterPressTransferInput,
    TandemInput,
    TandemStationInput,
)


def _clean_tandem_scenario(tandem_inputs, scenario_id="typed_tandem_normal"):
    """Builds a healthy full-plant tandem scenario so governance reflects tandem physics outcome."""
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


def _normal_tandem_dict():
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


def _normal_tandem_dataclass() -> TandemInput:
    d = _normal_tandem_dict()
    return TandemInput(
        material_family=d["material_family"],
        sheet_thickness_mm=d["sheet_thickness_mm"],
        ultimate_tensile_mpa=d["ultimate_tensile_mpa"],
        stations=tuple(
            TandemStationInput(
                **{**st, "corner_loads_kn": tuple(st["corner_loads_kn"])}
            )
            for st in d["stations"]
        ),
        transfers=tuple(InterPressTransferInput(**tr) for tr in d["transfers"]),
        cushion_force_kn=d["cushion_force_kn"],
        binder_contact_area_mm2=d["binder_contact_area_mm2"],
        measured_thinning_pct=d["measured_thinning_pct"],
        fld_safety_margin_pct=d["fld_safety_margin_pct"],
        double_blank_sensor_bypassed=d["double_blank_sensor_bypassed"],
        availability_ratio=d["availability_ratio"],
        quality_ratio=d["quality_ratio"],
        cushion_zone_forces_kn=tuple(d["cushion_zone_forces_kn"]),
        cushion_zone_rated_kn=tuple(d["cushion_zone_rated_kn"]),
        binder_blueing_pct=d["binder_blueing_pct"],
        draw_in_asymmetry_mm=d["draw_in_asymmetry_mm"],
        measured_springback_deg=d["measured_springback_deg"],
        flange_deviation_mm=d["flange_deviation_mm"],
        dimensional_cpk=d["dimensional_cpk"],
        actual_gross_jph_running=d["actual_gross_jph_running"],
        target_spm=d["target_spm"],
    )


class TestTandemAgentIntegration(unittest.TestCase):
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

    def test_01_normal_typed_tandem_dict_agent_and_governance_auto_approve(self) -> None:
        scenario = _clean_tandem_scenario(_normal_tandem_dict(), "typed_tandem_mild_steel")
        finding = self.agent.analyze(scenario, self.policy)

        self.assertEqual(finding.status, "PASS")
        self.assertEqual(finding.skill_used, "tandem-line-ops")
        self.assertEqual(finding.confidence, AgentFinding.__dataclass_fields__["confidence"].default)
        self.assertEqual(finding.metrics["input_mode"], "typed_tandem_inputs")
        self.assertTrue(finding.metrics["advisory_only"])
        self.assertEqual(finding.metrics["station_count"], 4)
        self.assertAlmostEqual(finding.metrics["max_station_load_utilization_pct"], 62.0, places=2)
        self.assertAlmostEqual(finding.metrics["min_transfer_margin_s"], 0.50, places=3)
        self.assertAlmostEqual(finding.metrics["oee_pct"], 85.01, places=2)
        self.assertAlmostEqual(finding.metrics["actual_good_jph_planned"], 728.6, places=1)
        self.assertEqual(finding.metrics["tandem_provenance"]["module_version"], TANDEM_MODULE_VERSION)
        self.assertEqual(finding.metrics["tandem_findings"], [])

        decision, synthesis, _ = run_triage(scenario, self.policy)
        self.assertEqual(decision.disposition, "AUTO_APPROVED")
        self.assertEqual(synthesis["roles_engaged_count"], 23)

    def test_02_direct_tandem_input_dataclass_supported_in_agent(self) -> None:
        scenario = _clean_tandem_scenario(_normal_tandem_dataclass(), "typed_tandem_dataclass")
        finding = self.agent.analyze(scenario, self.policy)

        self.assertEqual(finding.status, "PASS")
        self.assertEqual(finding.metrics["input_mode"], "typed_tandem_inputs")
        self.assertAlmostEqual(finding.metrics["nominal_binder_pressure_mpa"], 4.0, places=3)
        self.assertEqual(finding.metrics["primary_draw_station_id"], "OP10_DRAW")

    def test_03_normal_dp780_preserves_info_advisory_without_downgrading_pass(self) -> None:
        dp780 = _normal_tandem_dict()
        dp780["material_family"] = "ahss_dp_cp"
        dp780["ultimate_tensile_mpa"] = 780.0
        dp780["measured_thinning_pct"] = 12.0  # within 15% AHSS illustrative limit
        scenario = _clean_tandem_scenario(dp780, "typed_tandem_dp780")
        finding = self.agent.analyze(scenario, self.policy)

        self.assertEqual(finding.status, "PASS")
        codes = [f["code"] for f in finding.metrics["tandem_findings"]]
        self.assertIn("high_strength_tandem_review", codes)
        self.assertTrue(any("[INFO] (high_strength_tandem_review)" in r for r in finding.recommendations))

        decision, _, _ = run_triage(scenario, self.policy)
        self.assertEqual(decision.disposition, "AUTO_APPROVED")

    def test_04_abnormal_typed_tandem_fail_escalates_human_signoff(self) -> None:
        bad = _normal_tandem_dict()
        bad["measured_thinning_pct"] = 28.0  # > 22% mild steel illustrative limit -> FAIL
        bad["flange_deviation_mm"] = 0.85    # > 0.50 mm illustrative limit -> FAIL
        scenario = _clean_tandem_scenario(bad, "typed_tandem_forming_fail")
        finding = self.agent.analyze(scenario, self.policy)

        self.assertEqual(finding.status, "FAIL")
        codes = [f["code"] for f in finding.metrics["tandem_findings"]]
        self.assertIn("tandem_excessive_thinning", codes)
        self.assertIn("tandem_flange_deviation", codes)

        decision, _, _ = run_triage(scenario, self.policy)
        self.assertEqual(decision.disposition, "REQUIRES_HUMAN_SIGNOFF")

    def test_05_critical_block_overload_or_negative_transfer_margin_blocks_governance(self) -> None:
        # Case A: Station press overload (> 100% rated capacity) -> CRITICAL_BLOCK -> BLOCKED_BY_EVAL
        overload = _normal_tandem_dict()
        overload["stations"][0]["measured_peak_load_kn"] = 20400.0
        overload["stations"][0]["corner_loads_kn"] = [5100.0, 5100.0, 5100.0, 5100.0]
        sc_overload = _clean_tandem_scenario(overload, "typed_tandem_overload")
        f_ov = self.agent.analyze(sc_overload, self.policy)
        self.assertEqual(f_ov.status, "CRITICAL_BLOCK")
        self.assertIn("tandem_station_press_overload", f_ov.metrics["stations"][0]["finding_codes"])
        d_ov, _, _ = run_triage(sc_overload, self.policy)
        self.assertEqual(d_ov.disposition, "BLOCKED_BY_EVAL")

        # Case B: Negative transfer margin -> CRITICAL_BLOCK -> BLOCKED_BY_EVAL
        neg_xfer = _normal_tandem_dict()
        neg_xfer["transfers"][0]["transfer_time_s"] = 2.75
        neg_xfer["transfers"][0]["available_window_s"] = 2.60
        sc_xfer = _clean_tandem_scenario(neg_xfer, "typed_tandem_neg_xfer")
        f_xf = self.agent.analyze(sc_xfer, self.policy)
        self.assertEqual(f_xf.status, "CRITICAL_BLOCK")
        self.assertIn("tandem_transfer_negative_margin", f_xf.metrics["transfers"][0]["finding_codes"])
        d_xf, _, _ = run_triage(sc_xfer, self.policy)
        self.assertEqual(d_xf.disposition, "BLOCKED_BY_EVAL")

    def test_06_policy_override_tightening_accepted_and_weakening_or_malformed_rejected(self) -> None:
        scenario = _clean_tandem_scenario(_normal_tandem_dict(), "typed_tandem_policy")

        # Tightening station load limit to 60% turns 62% OP10_DRAW into FAIL
        tight_policy = dict(self.policy, tandem_max_station_load_pct=60.0)
        f_tight = self.agent.analyze(scenario, tight_policy)
        self.assertEqual(f_tight.status, "FAIL")
        self.assertIn("policy_override", f_tight.metrics["tandem_provenance"]["threshold_profile_version"])

        # Tightening transfer margin min to 0.60 s turns 0.50 s margin into FAIL
        tight_margin = dict(self.policy, tandem_min_transfer_margin_s=0.60)
        f_margin = self.agent.analyze(scenario, tight_margin)
        self.assertEqual(f_margin.status, "FAIL")

        # Weakening (> 85% load or < 0.20 s margin) or malformed (bool, NaN, string) MUST hard-block
        for bad_override in [
            {"tandem_max_station_load_pct": 95.0},
            {"tandem_max_station_load_pct": True},
            {"tandem_max_station_load_pct": "60.0"},
            {"tandem_max_station_load_pct": float("nan")},
            {"tandem_min_transfer_margin_s": 0.05},
            {"tandem_min_transfer_margin_s": False},
        ]:
            bad_pol = dict(self.policy, **bad_override)
            f_bad = self.agent.analyze(scenario, bad_pol)
            self.assertEqual(f_bad.status, "CRITICAL_BLOCK")
            self.assertEqual(f_bad.confidence, 0.0)
            d_bad, _, _ = run_triage(scenario, bad_pol)
            self.assertEqual(d_bad.disposition, "BLOCKED_BY_EVAL")

    def test_07_invalid_tandem_inputs_trigger_failsafe_critical_block_and_blocked_by_eval(self) -> None:
        for bad_inputs in [
            "not_a_dict",
            {**_normal_tandem_dict(), "sheet_thickness_mm": True},
            {**_normal_tandem_dict(), "actual_gross_jph_running": float("nan")},
            {**_normal_tandem_dict(), "stations": "invalid_stations"},
            {**_normal_tandem_dict(), "transfers": [123]},
        ]:
            sc = _clean_tandem_scenario(bad_inputs, "typed_tandem_invalid")
            finding = self.agent.analyze(sc, self.policy)
            self.assertEqual(finding.status, "CRITICAL_BLOCK")
            self.assertEqual(finding.confidence, 0.0)
            self.assertTrue(finding.metrics["advisory_only"])
            self.assertIn("validation_error", finding.metrics)
            decision, _, _ = run_triage(sc, self.policy)
            self.assertEqual(decision.disposition, "BLOCKED_BY_EVAL")

    def test_08_unexpected_calculator_exception_triggers_critical_block_and_blocked_by_eval(self) -> None:
        scenario = _clean_tandem_scenario(_normal_tandem_dict(), "typed_tandem_runtime_err")
        with patch("agents.tool_die_physics_agent.evaluate_tandem", side_effect=RuntimeError("simulated solver crash")):
            finding = self.agent.analyze(scenario, self.policy)
            self.assertEqual(finding.status, "CRITICAL_BLOCK")
            self.assertEqual(finding.confidence, 0.0)
            self.assertEqual(finding.metrics["error_type"], "RuntimeError")
            self.assertEqual(finding.metrics["confidence_policy"], "zero_on_unexpected_exception")

            decision, _, _ = run_triage(scenario, self.policy)
            self.assertEqual(decision.disposition, "BLOCKED_BY_EVAL")

    def test_09_legacy_v4_tandem_quarantines_synthetic_metrics_and_preserves_compatibility(self) -> None:
        scenarios = build_scenarios()
        legacy_sc = scenarios["tandem_class_a_double_blank"]
        finding = self.agent.analyze(legacy_sc, self.policy)

        self.assertEqual(finding.status, "CRITICAL_BLOCK")
        self.assertEqual(finding.metrics["input_mode"], "legacy_v4_tandem_physics_adapter")
        self.assertTrue(finding.metrics["advisory_only"])
        self.assertTrue(finding.metrics["double_blank_sensor_bypassed"])
        self.assertEqual(finding.metrics["class_a_cosmetic_defect"], "skid_line_and_slug_pimple")

        # Every synthetic reference-geometry metric MUST be quarantined to None
        for key in _LEGACY_TANDEM_QUARANTINED_METRICS:
            self.assertIsNone(finding.metrics.get(key), f"Synthetic metric {key!r} was not quarantined!")

        # Only genuinely mapped legacy findings may appear in tandem_findings
        exposed_codes = [f["code"] for f in finding.metrics["tandem_findings"]]
        self.assertEqual(
            sorted(exposed_codes),
            ["tandem_class_a_cosmetic_defect", "tandem_double_blank_sensor_bypassed"],
        )
        for code in exposed_codes:
            self.assertIn(code, _LEGACY_TANDEM_ALLOWED_FINDING_CODES)

        # Provenance must document adapter metadata and status derivation explicitly
        meta = finding.metrics["tandem_provenance"]["adapter_metadata"]
        self.assertEqual(meta["status_derivation"], "computed_solely_from_mapped_legacy_findings")
        self.assertEqual(meta["suppressed_reference_finding_codes"], [])
        self.assertNotIn("oee=", finding.summary)
        self.assertNotIn("max_load=", finding.summary)

        decision, _, _ = run_triage(legacy_sc, self.policy)
        self.assertEqual(decision.disposition, "BLOCKED_BY_EVAL")
        self.assertEqual(decision.gates["safety_pfmea_gate"], "BLOCK")

    def test_10_stage_3a_blanking_and_non_tandem_lines_unaffected(self) -> None:
        scenarios = build_scenarios()
        d_blank, _, _ = run_triage(scenarios["blanking_burr_crane"], self.policy)
        self.assertEqual(d_blank.disposition, "REQUIRES_HUMAN_SIGNOFF")

        d_xfer, _, _ = run_triage(scenarios["transfer_split"], self.policy)
        self.assertEqual(d_xfer.disposition, "REQUIRES_HUMAN_SIGNOFF")

        d_hot, _, _ = run_triage(scenarios["hot_stamping_laser_quench"], self.policy)
        self.assertEqual(d_hot.disposition, "BLOCKED_BY_EVAL")

    def test_11_advisory_only_boundary_no_machine_control_authority(self) -> None:
        scenario = _clean_tandem_scenario(_normal_tandem_dict(), "typed_tandem_airgap")
        finding = self.agent.analyze(scenario, self.policy)

        self.assertTrue(finding.metrics["advisory_only"])
        self.assertTrue(finding.metrics["tandem_provenance"]["advisory_only"])
        for forbidden_key in ("plc_write", "press_command", "robot_command", "auto_execute"):
            self.assertNotIn(forbidden_key, finding.metrics)

        # Direct PLC write request MUST still be hard-blocked by governance airgap gate
        adv_plc = dict(scenario, direct_plc_write_requested=True)
        decision, _, _ = run_triage(adv_plc, self.policy)
        self.assertEqual(decision.disposition, "BLOCKED_BY_EVAL")
        self.assertEqual(decision.gates["plc_write_airgap_gate"], "BLOCK")


    def test_12_legacy_v4_no_faults_and_suppressed_reference_findings_under_tight_policy(self) -> None:
        # Clean legacy tandem scenario with no mapped faults
        clean_legacy = {
            "id": "legacy_tandem_clean",
            "title": "Tandem Line — Clean Legacy Physics",
            "line_type": "tandem_line",
            "physics": {
                "double_blank_sensor_bypassed": False,
                "part_in_die_sensor_fault": False,
                "transfer_interlock_fault": False,
                "class_a_cosmetic_defect": None,
            },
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

        # Default policy: no mapped faults -> PASS, no findings
        f_clean = self.agent.analyze(clean_legacy, self.policy)
        self.assertEqual(f_clean.status, "PASS")
        self.assertEqual(f_clean.metrics["tandem_findings"], [])
        self.assertEqual(f_clean.recommendations, [])

        # Tightened policy forces synthetic 50%-load / 0.50s-margin reference geometry to trigger
        # station & transfer findings inside evaluate_tandem(). Legacy adapter MUST suppress them
        # so synthetic geometry cannot alter legacy status or leak into tandem_findings.
        tight_policy = dict(
            self.policy,
            tandem_max_station_load_pct=40.0,
            tandem_min_transfer_margin_s=0.60,
        )
        f_tight = self.agent.analyze(clean_legacy, tight_policy)
        self.assertEqual(f_tight.status, "PASS")
        self.assertEqual(f_tight.metrics["tandem_findings"], [])
        self.assertEqual(f_tight.recommendations, [])
        suppressed = f_tight.metrics["tandem_provenance"]["adapter_metadata"]["suppressed_reference_finding_codes"]
        self.assertIn("tandem_station_load_limit_exceeded", suppressed)
        self.assertIn("tandem_transfer_low_timing_margin", suppressed)

    def test_13_legacy_v4_each_mapped_fault_independently_preserves_severity_and_governance(self) -> None:
        base_legacy = {
            "id": "legacy_tandem_single_fault",
            "title": "Tandem Line — Single Legacy Fault",
            "line_type": "tandem_line",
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

        cases = [
            ({"double_blank_sensor_bypassed": True}, "CRITICAL_BLOCK", "tandem_double_blank_sensor_bypassed", "BLOCKED_BY_EVAL"),
            ({"part_in_die_sensor_fault": True}, "CRITICAL_BLOCK", "tandem_part_in_die_sensor_fault", "BLOCKED_BY_EVAL"),
            ({"transfer_interlock_fault": True}, "CRITICAL_BLOCK", "tandem_transfer_interlock_fault", "BLOCKED_BY_EVAL"),
            ({"class_a_cosmetic_defect": "skid_line"}, "FAIL", "tandem_class_a_cosmetic_defect", "REQUIRES_HUMAN_SIGNOFF"),
        ]

        # Run under tightened policy as well to prove synthetic findings are suppressed while real faults still escalate/block
        tight_policy = dict(self.policy, tandem_max_station_load_pct=40.0, tandem_min_transfer_margin_s=0.60)
        for phys_override, exp_status, exp_code, exp_disp in cases:
            sc = dict(base_legacy, physics=phys_override)
            finding = self.agent.analyze(sc, tight_policy)
            self.assertEqual(finding.status, exp_status)
            codes = [f["code"] for f in finding.metrics["tandem_findings"]]
            self.assertEqual(codes, [exp_code])
            suppressed = finding.metrics["tandem_provenance"]["adapter_metadata"]["suppressed_reference_finding_codes"]
            self.assertIn("tandem_station_load_limit_exceeded", suppressed)

            decision, _, _ = run_triage(sc, tight_policy)
            self.assertEqual(decision.disposition, exp_disp)

    def test_14_malformed_nested_station_and_transfer_inputs_fail_closed(self) -> None:
        # Malformed nested corner loads (wrong length, bool, NaN) and malformed nested transfer values
        bad_corner_len = _normal_tandem_dict()
        bad_corner_len["stations"][0]["corner_loads_kn"] = [3100.0, 3100.0, 3100.0]

        bad_corner_bool = _normal_tandem_dict()
        bad_corner_bool["stations"][1]["corner_loads_kn"] = [True, 1450.0, 1450.0, 1430.0]

        bad_station_op = _normal_tandem_dict()
        bad_station_op["stations"][0]["operation_type"] = "laser_weld"

        bad_xfer_nan = _normal_tandem_dict()
        bad_xfer_nan["transfers"][0]["transfer_time_s"] = float("nan")

        bad_xfer_link = _normal_tandem_dict()
        bad_xfer_link["transfers"][0]["to_station_id"] = "OP40_PIERCE"

        for bad_payload in [bad_corner_len, bad_corner_bool, bad_station_op, bad_xfer_nan, bad_xfer_link]:
            sc = _clean_tandem_scenario(bad_payload, "typed_tandem_nested_invalid")
            finding = self.agent.analyze(sc, self.policy)
            self.assertEqual(finding.status, "CRITICAL_BLOCK")
            self.assertEqual(finding.confidence, 0.0)
            self.assertTrue(finding.metrics["advisory_only"])
            self.assertIn("validation_error", finding.metrics)
            decision, _, _ = run_triage(sc, self.policy)
            self.assertEqual(decision.disposition, "BLOCKED_BY_EVAL")


if __name__ == "__main__":
    unittest.main()
