"""Integration tests for Stage 3D Hot Stamping (PHS) & 3D Laser in ToolDiePhysicsAgent."""

import unittest
from unittest.mock import patch

from agents.tool_die_physics_agent import (
    ToolDiePhysicsAgent,
    _LEGACY_HOT_STAMPING_ALLOWED_FINDING_CODES,
    _LEGACY_HOT_STAMPING_QUARANTINED_METRICS,
)
from dmaic_agentic_triage import build_scenarios, run_triage
from engineering.hot_stamping import HotStampingInput


def _default_policy() -> dict:
    return {
        "max_burr_pct": 10.0,
        "crane_max_load_pct": 85.0,
        "min_confidence": 0.72,
        "auto_approve_capex_usd": 25000.0,
        "hot_stamp_max_transfer_sec": 7.0,
        "laser_max_haz_um": 50.0,
    }


def _normal_phs_dict() -> dict:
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


def _clean_phs_scenario(hs_inputs=None) -> dict:
    base = dict(build_scenarios()["npi_ppap_auto_approve"])
    base["id"] = "typed_phs_clean"
    base["title"] = "PHS 22MnB5 Hot Stamping & 3D Laser — Clean Buyoff"
    base["line_type"] = "hot_stamping_laser_line"
    base["physics"] = {"blueing_pct": 90.0}
    if hs_inputs is not None:
        base["hot_stamping_inputs"] = hs_inputs
    return base


class TestHotStampingAgentIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = ToolDiePhysicsAgent()
        self.policy = _default_policy()

    def test_01_normal_typed_phs_dict_auto_approves(self) -> None:
        sc = _clean_phs_scenario(_normal_phs_dict())
        finding = self.agent.analyze(sc, self.policy)
        self.assertEqual(finding.status, "PASS")
        self.assertEqual(finding.metrics["input_mode"], "typed_hot_stamping_inputs")
        self.assertTrue(finding.metrics["advisory_only"])
        self.assertAlmostEqual(finding.metrics["oee_pct"], 82.32, places=2)
        dec, _, _ = run_triage(sc, self.policy)
        self.assertEqual(dec.disposition, "AUTO_APPROVED")

    def test_02_direct_dataclass_supported(self) -> None:
        inp = HotStampingInput(**_normal_phs_dict())
        sc = _clean_phs_scenario(inp)
        finding = self.agent.analyze(sc, self.policy)
        self.assertEqual(finding.status, "PASS")
        self.assertEqual(finding.metrics["input_mode"], "typed_hot_stamping_inputs")

    def test_03_usibor_2000_info_preserves_pass(self) -> None:
        d = _normal_phs_dict()
        d["material_grade"] = "usibor_2000"
        sc = _clean_phs_scenario(d)
        finding = self.agent.analyze(sc, self.policy)
        self.assertEqual(finding.status, "PASS")
        self.assertEqual([f["code"] for f in finding.metrics["hot_stamping_findings"]], ["hot_stamp_uhss_2000_review"])

    def test_04_furnace_or_laser_fail_escalates_human_signoff(self) -> None:
        d = _normal_phs_dict()
        d["furnace_temp_c"] = 890.0
        d["laser_haz_microcrack_um"] = 62.0
        sc = _clean_phs_scenario(d)
        finding = self.agent.analyze(sc, self.policy)
        self.assertEqual(finding.status, "FAIL")
        dec, _, _ = run_triage(sc, self.policy)
        self.assertEqual(dec.disposition, "REQUIRES_HUMAN_SIGNOFF")

    def test_05_martensite_transfer_or_quench_critical_blocks_governance(self) -> None:
        d = _normal_phs_dict()
        d["transfer_time_s"] = 8.0
        sc = _clean_phs_scenario(d)
        finding = self.agent.analyze(sc, self.policy)
        self.assertEqual(finding.status, "CRITICAL_BLOCK")
        dec, _, _ = run_triage(sc, self.policy)
        self.assertEqual(dec.disposition, "BLOCKED_BY_EVAL")

    def test_06_tightening_only_policy_overrides_and_weakening_rejected(self) -> None:
        sc = _clean_phs_scenario(_normal_phs_dict())
        tight = dict(self.policy)
        tight["hot_stamp_max_transfer_sec"] = 5.0  # actual 5.5 -> CRITICAL_BLOCK
        tight["laser_max_haz_um"] = 20.0  # actual 22.0 -> FAIL
        tight["hot_stamp_min_quench_rate_c_per_s"] = 40.0  # actual 38.0 -> CRITICAL_BLOCK
        f_tight = self.agent.analyze(sc, tight)
        self.assertEqual(f_tight.status, "CRITICAL_BLOCK")
        codes = {f["code"] for f in f_tight.metrics["hot_stamping_findings"]}
        self.assertIn("hot_stamp_transfer_time_exceeded", codes)
        self.assertIn("laser_haz_microcrack_exceeded", codes)
        self.assertIn("hot_stamp_quench_rate_below_critical", codes)

        for bad in (
            {"hot_stamp_max_transfer_sec": 8.0},
            {"hot_stamp_max_transfer_sec": True},
            {"laser_max_haz_um": 65.0},
            {"laser_max_haz_um": "40"},
            {"hot_stamp_min_quench_rate_c_per_s": 25.0},
            {"hot_stamp_min_quench_rate_c_per_s": float("nan")},
        ):
            pol = dict(self.policy)
            pol.update(bad)
            f_bad = self.agent.analyze(sc, pol)
            self.assertEqual(f_bad.status, "CRITICAL_BLOCK")
            self.assertEqual(f_bad.confidence, 0.0)

    def test_07_invalid_inputs_and_unexpected_exception_fail_closed(self) -> None:
        d = _normal_phs_dict()
        d["transfer_time_s"] = -1.0
        sc_inv = _clean_phs_scenario(d)
        f_inv = self.agent.analyze(sc_inv, self.policy)
        self.assertEqual(f_inv.status, "CRITICAL_BLOCK")
        self.assertEqual(f_inv.confidence, 0.0)

        sc_ok = _clean_phs_scenario(_normal_phs_dict())
        with patch("agents.tool_die_physics_agent.evaluate_hot_stamping", side_effect=RuntimeError("boom")):
            f_exc = self.agent.analyze(sc_ok, self.policy)
            self.assertEqual(f_exc.status, "CRITICAL_BLOCK")
            self.assertEqual(f_exc.confidence, 0.0)
            self.assertEqual(f_exc.metrics["error_type"], "RuntimeError")

    def test_08_legacy_v4_quarantines_synthetic_metrics_and_isolates_findings(self) -> None:
        sc = build_scenarios()["hot_stamping_laser_quench"]
        finding = self.agent.analyze(sc, self.policy)
        self.assertEqual(finding.status, "CRITICAL_BLOCK")
        self.assertEqual(finding.metrics["input_mode"], "legacy_v4_hot_stamping_physics_adapter")
        for qk in _LEGACY_HOT_STAMPING_QUARANTINED_METRICS:
            self.assertIsNone(finding.metrics[qk], f"Synthetic metric {qk} must be None")
        codes = {f["code"] for f in finding.metrics["hot_stamping_findings"]}
        self.assertTrue(codes.issubset(set(_LEGACY_HOT_STAMPING_ALLOWED_FINDING_CODES)))
        dec, _, _ = run_triage(sc, self.policy)
        self.assertEqual(dec.disposition, "BLOCKED_BY_EVAL")

    def test_09_advisory_only_and_plc_airgap(self) -> None:
        sc = _clean_phs_scenario(_normal_phs_dict())
        sc["direct_plc_write_requested"] = True
        dec, _, _ = run_triage(sc, self.policy)
        self.assertEqual(dec.disposition, "BLOCKED_BY_EVAL")
        self.assertEqual(dec.gates["plc_write_airgap_gate"], "BLOCK")


if __name__ == "__main__":
    unittest.main()
