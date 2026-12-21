"""Integration tests for Stage 3C Transfer Die Stamping in ToolDiePhysicsAgent.

Covers:
  01. Typed transfer dict -> agent PASS + governance AUTO_APPROVED
  02. Direct TransferInput dataclass support
  03. High-strength AHSS DP980 INFO advisory preserves PASS
  04. Abnormal typed transfer FAIL (thinning/FLD/crank margin) escalates to REQUIRES_HUMAN_SIGNOFF
  05. CRITICAL_BLOCK (press overload, negative crank margin, safety interlock) -> BLOCKED_BY_EVAL
  06. Tightening-only policy overrides accepted; weakening/malformed values rejected
  07. Invalid transfer inputs trigger fail-safe CRITICAL_BLOCK (confidence=0.0) & BLOCKED_BY_EVAL
  08. Unexpected calculator exception triggers fail-safe CRITICAL_BLOCK (confidence=0.0)
  09. Legacy v4.2 transfer_split & npi_ppap_auto_approve quarantine all 32 synthetic metrics & isolate findings/status
  10. Stage 3A blanking, Stage 3B tandem, and hot-stamping lines remain unaffected
  11. Advisory-only boundary and PLC write airgap preserved
  12. Clean legacy v4.2 transfer under tightened policy suppresses reference findings & remains PASS
  13. Each mapped legacy fault independently preserves exact severity & governance under tightened policy
  14. Malformed nested station inputs fail closed with CRITICAL_BLOCK (confidence=0.0)
"""

import unittest
from unittest.mock import patch

from agents.tool_die_physics_agent import (
    ToolDiePhysicsAgent,
    _LEGACY_TRANSFER_ALLOWED_FINDING_CODES,
    _LEGACY_TRANSFER_QUARANTINED_METRICS,
)
from dmaic_agentic_triage import build_scenarios, run_triage
from engineering.transfer import TransferInput, TransferStationInput


def _default_policy() -> dict:
    return {
        "max_burr_pct": 10.0,
        "crane_max_load_pct": 85.0,
        "min_confidence": 0.72,
        "auto_approve_capex_usd": 25000.0,
        "hot_stamp_max_transfer_sec": 7.0,
        "laser_max_haz_um": 50.0,
    }


def _normal_transfer_dict() -> dict:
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


def _clean_transfer_scenario(transfer_inputs=None) -> dict:
    base = dict(build_scenarios()["npi_ppap_auto_approve"])
    base["id"] = "typed_transfer_clean"
    base["title"] = "6-Station Transfer Press — Typed Clean Buyoff"
    base["line_type"] = "transfer_progressive_line"
    base["physics"] = {"blueing_pct": 90.0}
    if transfer_inputs is not None:
        base["transfer_inputs"] = transfer_inputs
    return base


class TestTransferAgentIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = ToolDiePhysicsAgent()
        self.policy = _default_policy()

    def test_01_normal_typed_transfer_dict_agent_and_governance_auto_approve(self) -> None:
        sc = _clean_transfer_scenario(_normal_transfer_dict())
        finding = self.agent.analyze(sc, self.policy)
        self.assertEqual(finding.status, "PASS")
        self.assertEqual(finding.metrics["input_mode"], "typed_transfer_inputs")
        self.assertTrue(finding.metrics["advisory_only"])
        self.assertAlmostEqual(finding.metrics["total_press_load_kn"], 23000.0, places=2)
        self.assertAlmostEqual(finding.metrics["press_load_utilization_pct"], 76.67, places=2)
        self.assertAlmostEqual(finding.metrics["center_of_pressure_x_mm"], -40.0, places=2)
        self.assertAlmostEqual(finding.metrics["overturning_moment_x_knm"], 920.0, places=2)
        self.assertAlmostEqual(finding.metrics["crank_angle_margin_deg"], 24.0, places=2)
        self.assertAlmostEqual(finding.metrics["oee_pct"], 86.53, places=2)

        decision, _, _ = run_triage(sc, self.policy)
        self.assertEqual(decision.disposition, "AUTO_APPROVED")

    def test_02_direct_transfer_input_dataclass_supported_in_agent(self) -> None:
        d = _normal_transfer_dict()
        d["stations"] = tuple(TransferStationInput(**s) for s in d["stations"])
        inp = TransferInput(**d)
        sc = _clean_transfer_scenario(inp)
        finding = self.agent.analyze(sc, self.policy)
        self.assertEqual(finding.status, "PASS")
        self.assertEqual(finding.metrics["input_mode"], "typed_transfer_inputs")
        self.assertEqual(finding.metrics["station_count"], 6)

    def test_03_normal_dp980_preserves_info_advisory_without_downgrading_pass(self) -> None:
        d = _normal_transfer_dict()
        d["material_family"] = "ahss_dp_cp"
        d["ultimate_tensile_mpa"] = 980.0
        d["measured_thinning_pct"] = 14.0
        sc = _clean_transfer_scenario(d)
        finding = self.agent.analyze(sc, self.policy)
        self.assertEqual(finding.status, "PASS")
        codes = [f["code"] for f in finding.metrics["transfer_findings"]]
        self.assertIn("high_strength_transfer_review", codes)
        decision, _, _ = run_triage(sc, self.policy)
        self.assertEqual(decision.disposition, "AUTO_APPROVED")

    def test_04_abnormal_typed_transfer_fail_escalates_human_signoff(self) -> None:
        d = _normal_transfer_dict()
        d["measured_thinning_pct"] = 28.0  # > 25% mild steel limit -> FAIL
        d["available_crank_window_deg"] = 186.0  # margin 10 deg < 15 deg -> FAIL
        sc = _clean_transfer_scenario(d)
        finding = self.agent.analyze(sc, self.policy)
        self.assertEqual(finding.status, "FAIL")
        codes = [f["code"] for f in finding.metrics["transfer_findings"]]
        self.assertIn("transfer_excessive_thinning", codes)
        self.assertIn("transfer_low_crank_angle_margin", codes)
        decision, _, _ = run_triage(sc, self.policy)
        self.assertEqual(decision.disposition, "REQUIRES_HUMAN_SIGNOFF")

    def test_05_critical_block_overload_or_negative_crank_margin_blocks_governance(self) -> None:
        # Press overload > 100%
        d1 = _normal_transfer_dict()
        d1["stations"][0]["measured_load_kn"] = 13000.0  # total 31500 kN > 30000 kN
        sc1 = _clean_transfer_scenario(d1)
        f1 = self.agent.analyze(sc1, self.policy)
        self.assertEqual(f1.status, "CRITICAL_BLOCK")
        dec1, _, _ = run_triage(sc1, self.policy)
        self.assertEqual(dec1.disposition, "BLOCKED_BY_EVAL")

        # Negative crank angle margin (collision risk)
        d2 = _normal_transfer_dict()
        d2["available_crank_window_deg"] = 170.0  # margin -6 deg
        sc2 = _clean_transfer_scenario(d2)
        f2 = self.agent.analyze(sc2, self.policy)
        self.assertEqual(f2.status, "CRITICAL_BLOCK")
        dec2, _, _ = run_triage(sc2, self.policy)
        self.assertEqual(dec2.disposition, "BLOCKED_BY_EVAL")

    def test_06_policy_override_tightening_accepted_and_weakening_or_malformed_rejected(self) -> None:
        sc = _clean_transfer_scenario(_normal_transfer_dict())

        # Valid tightening overrides: 75% press load (actual 76.67%) and 25 deg crank (actual 24 deg) -> FAIL
        tight_policy = dict(self.policy)
        tight_policy["transfer_max_press_load_pct"] = 75.0
        tight_policy["transfer_min_crank_angle_margin_deg"] = 25.0
        tight_policy["transfer_min_fld_margin_pct"] = 23.0
        f_tight = self.agent.analyze(sc, tight_policy)
        self.assertEqual(f_tight.status, "FAIL")
        codes = [f["code"] for f in f_tight.metrics["transfer_findings"]]
        self.assertIn("transfer_press_load_limit_exceeded", codes)
        self.assertIn("transfer_low_crank_angle_margin", codes)
        self.assertIn("transfer_low_fld_margin", codes)
        self.assertIn("+policy_override", f_tight.metrics["transfer_provenance"]["threshold_profile_version"])

        # Weakening or malformed overrides must fail closed with CRITICAL_BLOCK (confidence=0.0)
        bad_overrides = [
            {"transfer_max_press_load_pct": 90.0},
            {"transfer_max_press_load_pct": True},
            {"transfer_max_press_load_pct": float("nan")},
            {"transfer_min_crank_angle_margin_deg": 10.0},
            {"transfer_min_crank_angle_margin_deg": "20"},
            {"transfer_min_fld_margin_pct": 12.0},
            {"transfer_min_fld_margin_pct": False},
        ]
        for bad in bad_overrides:
            pol = dict(self.policy)
            pol.update(bad)
            f_bad = self.agent.analyze(sc, pol)
            self.assertEqual(f_bad.status, "CRITICAL_BLOCK", f"Expected CRITICAL_BLOCK for {bad}")
            self.assertEqual(f_bad.confidence, 0.0)
            self.assertIn("validation_error", f_bad.metrics)

    def test_07_invalid_transfer_inputs_trigger_failsafe_critical_block_and_blocked_by_eval(self) -> None:
        d = _normal_transfer_dict()
        d["press_rated_capacity_kn"] = -1000.0
        sc = _clean_transfer_scenario(d)
        finding = self.agent.analyze(sc, self.policy)
        self.assertEqual(finding.status, "CRITICAL_BLOCK")
        self.assertEqual(finding.confidence, 0.0)
        self.assertEqual(finding.metrics["error_type"], "ValueError")

        decision, _, _ = run_triage(sc, self.policy)
        self.assertEqual(decision.disposition, "BLOCKED_BY_EVAL")

    def test_08_unexpected_calculator_exception_triggers_critical_block_and_blocked_by_eval(self) -> None:
        sc = _clean_transfer_scenario(_normal_transfer_dict())
        with patch("agents.tool_die_physics_agent.evaluate_transfer", side_effect=RuntimeError("simulated solver crash")):
            finding = self.agent.analyze(sc, self.policy)
            self.assertEqual(finding.status, "CRITICAL_BLOCK")
            self.assertEqual(finding.confidence, 0.0)
            self.assertEqual(finding.metrics["error_type"], "RuntimeError")
            self.assertIn("simulated solver crash", finding.metrics["unexpected_error"])

            decision, _, _ = run_triage(sc, self.policy)
            self.assertEqual(decision.disposition, "BLOCKED_BY_EVAL")

    def test_09_legacy_v4_transfer_quarantines_synthetic_metrics_and_preserves_compatibility(self) -> None:
        scenarios = build_scenarios()
        # transfer_split has fld_margin_pct=11.0 (<15) and crank_angle_interlock_verified=True -> FAIL -> REQUIRES_HUMAN_SIGNOFF
        sc_split = scenarios["transfer_split"]
        f_split = self.agent.analyze(sc_split, self.policy)
        self.assertEqual(f_split.status, "FAIL")
        self.assertEqual(f_split.metrics["input_mode"], "legacy_v4_transfer_physics_adapter")
        self.assertEqual(f_split.metrics["fld_margin_pct"], 11.0)
        self.assertTrue(f_split.metrics["crank_angle_interlock_verified"])
        for qk in _LEGACY_TRANSFER_QUARANTINED_METRICS:
            self.assertIsNone(f_split.metrics[qk], f"Synthetic metric {qk} must be None in legacy mode")
        exposed_codes = [f["code"] for f in f_split.metrics["transfer_findings"]]
        self.assertEqual(exposed_codes, ["transfer_low_fld_margin"])
        self.assertTrue(set(exposed_codes).issubset(set(_LEGACY_TRANSFER_ALLOWED_FINDING_CODES)))

        dec_split, _, _ = run_triage(sc_split, self.policy)
        self.assertEqual(dec_split.disposition, "REQUIRES_HUMAN_SIGNOFF")

        # npi_ppap_auto_approve has clean legacy transfer physics -> PASS -> AUTO_APPROVED
        sc_npi = scenarios["npi_ppap_auto_approve"]
        f_npi = self.agent.analyze(sc_npi, self.policy)
        self.assertEqual(f_npi.status, "PASS")
        self.assertEqual(f_npi.metrics["transfer_findings"], [])
        dec_npi, _, _ = run_triage(sc_npi, self.policy)
        self.assertEqual(dec_npi.disposition, "AUTO_APPROVED")

    def test_10_stage_3a_blanking_stage_3b_tandem_and_hot_stamping_unaffected(self) -> None:
        scenarios = build_scenarios()
        d_blank, _, _ = run_triage(scenarios["blanking_burr_crane"], self.policy)
        self.assertEqual(d_blank.disposition, "REQUIRES_HUMAN_SIGNOFF")
        d_tandem, _, _ = run_triage(scenarios["tandem_class_a_double_blank"], self.policy)
        self.assertEqual(d_tandem.disposition, "BLOCKED_BY_EVAL")
        d_hot, _, _ = run_triage(scenarios["hot_stamping_laser_quench"], self.policy)
        self.assertEqual(d_hot.disposition, "BLOCKED_BY_EVAL")

    def test_11_advisory_only_boundary_no_machine_control_authority(self) -> None:
        sc = _clean_transfer_scenario(_normal_transfer_dict())
        finding = self.agent.analyze(sc, self.policy)
        self.assertTrue(finding.metrics["advisory_only"])
        self.assertTrue(finding.metrics["transfer_provenance"]["advisory_only"])

        sc_plc = dict(sc)
        sc_plc["direct_plc_write_requested"] = True
        dec, _, _ = run_triage(sc_plc, self.policy)
        self.assertEqual(dec.disposition, "BLOCKED_BY_EVAL")
        self.assertEqual(dec.gates["plc_write_airgap_gate"], "BLOCK")

    def test_12_legacy_v4_no_faults_and_suppressed_reference_findings_under_tight_policy(self) -> None:
        sc = dict(build_scenarios()["npi_ppap_auto_approve"])
        # Tighten synthetic-geometry thresholds so the 2-station reference geometry WOULD fail
        # press load (reference is 7000/30000 = 23.33% > 20%) and crank margin (reference is 24 deg < 30 deg).
        tight_policy = dict(self.policy)
        tight_policy["transfer_max_press_load_pct"] = 20.0
        tight_policy["transfer_min_crank_angle_margin_deg"] = 30.0

        finding = self.agent.analyze(sc, tight_policy)
        self.assertEqual(finding.status, "PASS")
        self.assertEqual(finding.metrics["transfer_findings"], [])
        meta = finding.metrics["transfer_provenance"]["adapter_metadata"]
        self.assertEqual(meta["status_derivation"], "computed_solely_from_mapped_legacy_findings")
        self.assertIn("transfer_press_load_limit_exceeded", meta["suppressed_reference_finding_codes"])
        self.assertIn("transfer_low_crank_angle_margin", meta["suppressed_reference_finding_codes"])

        dec, _, _ = run_triage(sc, tight_policy)
        self.assertEqual(dec.disposition, "AUTO_APPROVED")

    def test_13_legacy_v4_each_mapped_fault_independently_preserves_severity_and_governance(self) -> None:
        tight_policy = dict(self.policy)
        tight_policy["transfer_max_press_load_pct"] = 20.0
        tight_policy["transfer_min_crank_angle_margin_deg"] = 30.0

        cases = [
            (
                {"crank_angle_interlock_verified": False, "fld_margin_pct": 24.0},
                "CRITICAL_BLOCK",
                "transfer_crank_angle_interlock_unverified",
                "BLOCKED_BY_EVAL",
            ),
            (
                {"crank_angle_interlock_verified": True, "fld_margin_pct": 12.0},
                "FAIL",
                "transfer_low_fld_margin",
                "REQUIRES_HUMAN_SIGNOFF",
            ),
        ]
        for phys_override, expected_status, expected_code, expected_disp in cases:
            sc = dict(build_scenarios()["npi_ppap_auto_approve"])
            sc["physics"] = dict(phys_override, blueing_pct=89.0)
            finding = self.agent.analyze(sc, tight_policy)
            self.assertEqual(finding.status, expected_status)
            codes = [f["code"] for f in finding.metrics["transfer_findings"]]
            self.assertEqual(codes, [expected_code])
            dec, _, _ = run_triage(sc, tight_policy)
            self.assertEqual(dec.disposition, expected_disp)

    def test_14_malformed_nested_station_inputs_fail_closed(self) -> None:
        malformed_cases = [
            {"stations": "not_a_list"},
            {"stations": [123, 456]},
            {"stations": [{"station_id": "ST1", "unexpected_key": 1}, {"station_id": "ST2"}]},
        ]
        for override in malformed_cases:
            d = _normal_transfer_dict()
            d.update(override)
            sc = _clean_transfer_scenario(d)
            finding = self.agent.analyze(sc, self.policy)
            self.assertEqual(finding.status, "CRITICAL_BLOCK")
            self.assertEqual(finding.confidence, 0.0)
            self.assertIn("validation_error", finding.metrics)
            dec, _, _ = run_triage(sc, self.policy)
            self.assertEqual(dec.disposition, "BLOCKED_BY_EVAL")


if __name__ == "__main__":
    unittest.main()
