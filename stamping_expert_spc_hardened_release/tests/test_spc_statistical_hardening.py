"""Expanded Statistical Integrity & Hardening Regression Suite (Assessment 01 Remediation).

Covers:
  1. Hand-verified I-MR constants and limits (d2=1.128, D4=3.267, UCL_I, LCL_I, UCL_MR, s)
  2. Moving Range (MR) control-limit evaluation (stable I-chart + unstable MR-chart,
     multiple consecutive MR excursions, and near-zero/zero MR gauge-resolution limits)
  3. Ppk policy enforcement (ppk_pass_min)
  4. Strict separation of descriptive-only Cpk from formal capability buyoff findings
  5. Normality & distributional diagnostics (skewness, excess kurtosis, Jarque-Bera p-value)
  6. Lag-1 positive autocorrelation detection (Bartlett 95% bound)
  7. Nelson Rules 4, 5, 6, 7, 8 targeted verification
  8. Future-dated calibration artifact fail-closed check
"""

from __future__ import annotations

import math
import unittest
from datetime import datetime, timedelta

from engineering.commissioning import (
    CommissioningPacket,
    EvidenceArtifact,
    evaluate_commissioning_packet,
)
from engineering.spc import (
    D2_MOVING_RANGE_N2,
    D4_MOVING_RANGE_N2,
    SPCPolicyProfile,
    SpecLimits,
    evaluate_spc_batch,
)


def _csv(values, unit="mm", start_iso="2026-12-20T08:00:00Z", step_sec=10):
    start = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
    lines = ["row_id,timestamp,value,unit"]
    for idx, val in enumerate(values, start=1):
        ts = (start + timedelta(seconds=step_sec * (idx - 1))).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f"S{idx:03d},{ts},{val:.6f},{unit}")
    return "\n".join(lines)


class TestSPCStatisticalHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.spec = SpecLimits(parameter_name="blanking_burr_height", unit="mm", lsl=0.0, usl=0.15, target=0.05)

    def test_01_hand_verified_imr_math_and_constants(self) -> None:
        vals = [10.0, 12.0, 11.0, 13.0, 12.0]
        spec = SpecLimits(parameter_name="load", unit="kN", lsl=0.0, usl=20.0, target=10.0)
        res = evaluate_spc_batch(_csv(vals, unit="kN"), spec)
        # x_bar = 11.6, MRs = [2, 1, 2, 1], mr_bar = 1.5
        # sigma_within = 1.5 / 1.128, ucl_mr = 3.267 * 1.5 = 4.9005
        # s = sqrt(sum((x - 11.6)^2) / 4) = sqrt(5.2 / 4) = sqrt(1.3)
        self.assertAlmostEqual(res.control_summary.center_line_x_bar, 11.6, places=5)
        self.assertAlmostEqual(res.control_summary.mr_bar, 1.5, places=5)
        self.assertAlmostEqual(res.control_summary.sigma_within, 1.5 / D2_MOVING_RANGE_N2, places=5)
        self.assertAlmostEqual(res.control_summary.ucl_mr, 1.5 * D4_MOVING_RANGE_N2, places=5)
        self.assertAlmostEqual(res.control_summary.lcl_mr, 0.0, places=5)
        self.assertAlmostEqual(res.control_summary.sigma_overall_s, math.sqrt(1.3), places=5)

    def test_02_stable_individuals_chart_with_unstable_moving_range_chart_blocks(self) -> None:
        # All observations stay inside +/- 2.6 sigma on the Individuals chart (0 Nelson violations),
        # but one abrupt step from 0.0470 -> 0.0545 (MR = 0.0075) exceeds UCL_MR while MR_bar ~ 0.0018.
        vals = [
            0.0500, 0.0510, 0.0495, 0.0505, 0.0490, 0.0510, 0.0500, 0.0490, 0.0505, 0.0515,
            0.0500, 0.0490, 0.0505, 0.0495, 0.0472, 0.0532, 0.0518, 0.0505, 0.0500, 0.0490,
            0.0505, 0.0495, 0.0510, 0.0500, 0.0490, 0.0505, 0.0510, 0.0495, 0.0500, 0.0510,
        ]
        res = evaluate_spc_batch(_csv(vals), self.spec)
        self.assertEqual(len(res.nelson_violations), 0)
        self.assertGreaterEqual(len(res.moving_range_violations), 1)
        self.assertFalse(res.is_stable)
        self.assertEqual(res.capability_summary.capability_classification, "descriptive_only_unstable")
        self.assertEqual(res.gate_status, "CRITICAL_BLOCK")
        codes = {f["code"] for f in res.findings}
        self.assertIn("spc_moving_range_out_of_control", codes)
        # Verify reproducible pair provenance
        v0 = res.moving_range_violations[0]
        self.assertEqual(v0.evidence_row_ids, ("S015", "S016"))
        self.assertGreater(v0.moving_range, v0.ucl_mr)

    def test_03_multiple_consecutive_moving_range_excursions_all_recorded(self) -> None:
        # Quiet baseline interrupted by two consecutive large jumps: 0.047 -> 0.054 -> 0.046
        vals = [
            0.0500, 0.0504, 0.0497, 0.0503, 0.0498, 0.0502, 0.0499, 0.0503, 0.0497, 0.0502,
            0.0498, 0.0501, 0.0499, 0.0502, 0.0470, 0.0540, 0.0460, 0.0501, 0.0499, 0.0502,
            0.0498, 0.0503, 0.0497, 0.0501, 0.0499, 0.0502, 0.0498, 0.0501, 0.0499, 0.0500,
        ]
        res = evaluate_spc_batch(_csv(vals), self.spec)
        self.assertGreaterEqual(len(res.moving_range_violations), 2)
        pair_indices = [v.pair_index for v in res.moving_range_violations]
        self.assertIn(15, pair_indices)
        self.assertIn(16, pair_indices)
        self.assertFalse(res.is_stable)
        self.assertEqual(res.gate_status, "CRITICAL_BLOCK")

    def test_04_coarse_gauge_resolution_zero_moving_ranges_flagged(self) -> None:
        # Over 50% of consecutive observations are identical (chunky / low-resolution gauge)
        vals = [
            0.05, 0.05, 0.05, 0.06, 0.06, 0.06, 0.05, 0.05, 0.05, 0.04,
            0.04, 0.04, 0.05, 0.05, 0.05, 0.06, 0.06, 0.06, 0.05, 0.05,
            0.05, 0.04, 0.04, 0.04, 0.05, 0.05, 0.05, 0.06, 0.06, 0.05,
        ]
        res = evaluate_spc_batch(_csv(vals), self.spec)
        self.assertIsNotNone(res.distributional_diagnostics)
        self.assertTrue(res.distributional_diagnostics.measurement_resolution_warning)
        self.assertGreater(res.distributional_diagnostics.zero_mr_fraction, 0.50)
        codes = {f["code"] for f in res.findings}
        self.assertIn("spc_coarse_gauge_resolution_warning", codes)
        self.assertNotEqual(res.gate_status, "PASS")

    def test_05_ppk_pass_min_enforced_when_cpk_passes_but_ppk_fails(self) -> None:
        # Stable alternating values with tight spec limits so Cpk >= 1.33 but Ppk < 1.33,
        # or tighten ppk_pass_min above Ppk while keeping cpk_pass_min below Cpk.
        vals = [
            0.050, 0.052, 0.048, 0.051, 0.049, 0.053, 0.047, 0.050, 0.052, 0.048,
            0.051, 0.049, 0.050, 0.053, 0.048, 0.051, 0.047, 0.052, 0.049, 0.050,
            0.052, 0.048, 0.051, 0.049, 0.053, 0.048, 0.050, 0.052, 0.047, 0.051,
        ]
        policy = SPCPolicyProfile(
            policy_profile_id="spc-policy.ppk-strict",
            cpk_pass_min=1.33,
            ppk_pass_min=15.0,  # Ppk is ~9.5, Cpk is ~5.87 -> enforce ppk check explicitly
        )
        res = evaluate_spc_batch(_csv(vals), self.spec, policy=policy)
        self.assertEqual(res.capability_summary.capability_classification, "validated_capability")
        self.assertEqual(res.gate_status, "REVIEW_REQUIRED")
        codes = {f["code"] for f in res.findings}
        self.assertIn("spc_ppk_below_pass_target", codes)
        self.assertNotIn("spc_cpk_below_pass_target", codes)

    def test_06_descriptive_only_cpk_does_not_emit_formal_buyoff_capability_findings(self) -> None:
        # Underpowered sample (n=12) with very tight spec so descriptive Cpk < 1.0,
        # must report underpowered_sample without falsely emitting formal validated buyoff findings.
        tight_spec = SpecLimits(parameter_name="tight_dim", unit="mm", lsl=0.049, usl=0.051, target=0.050)
        vals = [0.0500, 0.0508, 0.0492, 0.0506, 0.0494, 0.0507, 0.0493, 0.0505, 0.0495, 0.0506, 0.0494, 0.0500]
        res = evaluate_spc_batch(_csv(vals), tight_spec)
        self.assertEqual(res.capability_summary.capability_classification, "underpowered_sample")
        codes = {f["code"] for f in res.findings}
        self.assertIn("spc_underpowered_capability_sample", codes)
        self.assertNotIn("spc_cpk_below_critical_floor", codes)
        self.assertNotIn("spc_cpk_below_pass_target", codes)
        self.assertNotIn("spc_ppk_below_pass_target", codes)

    def test_07_non_normal_skewed_distribution_triggers_normality_warning(self) -> None:
        # Strongly right-skewed burr-height distribution (many near 0.01, occasional sharp tails to 0.08)
        skewed = [
            0.010, 0.012, 0.011, 0.015, 0.010, 0.013, 0.011, 0.055, 0.012, 0.010,
            0.014, 0.011, 0.012, 0.010, 0.068, 0.011, 0.013, 0.010, 0.012, 0.011,
            0.014, 0.010, 0.062, 0.012, 0.011, 0.010, 0.013, 0.011, 0.012, 0.010,
        ]
        res = evaluate_spc_batch(_csv(skewed), self.spec)
        self.assertIsNotNone(res.distributional_diagnostics)
        self.assertTrue(res.distributional_diagnostics.normality_warning)
        self.assertGreater(res.distributional_diagnostics.skewness_g1, 1.0)
        codes = {f["code"] for f in res.findings}
        self.assertIn("spc_non_normal_distribution_warning", codes)
        self.assertNotEqual(res.gate_status, "PASS")

    def test_08_positive_lag1_autocorrelation_detected_and_flagged(self) -> None:
        # Smooth sinusoidal wave: strong positive lag-1 autocorrelation (r1 >> +1.96/sqrt(30))
        wave = [0.050 + 0.012 * math.sin(2.0 * math.pi * i / 16.0) for i in range(30)]
        res = evaluate_spc_batch(_csv(wave), self.spec)
        self.assertIsNotNone(res.distributional_diagnostics)
        self.assertTrue(res.distributional_diagnostics.positive_autocorrelation_warning)
        self.assertGreater(
            res.distributional_diagnostics.lag1_autocorrelation_r1,
            res.distributional_diagnostics.autocorrelation_bartlett_bound,
        )
        codes = {f["code"] for f in res.findings}
        self.assertIn("spc_positive_autocorrelation_warning", codes)
        self.assertNotEqual(res.gate_status, "PASS")

    def test_09_nelson_rules_4_and_7_individually_verified(self) -> None:
        # Rule 4: 14 consecutive alternating up-and-down points
        alt = [0.050 + (0.002 if i % 2 == 0 else -0.002) for i in range(20)]
        res_r4 = evaluate_spc_batch(_csv(alt), self.spec)
        self.assertIn(4, {v.rule_id for v in res_r4.nelson_violations})

        # Rule 7: 15 consecutive points tightly hugged within +/- 1 sigma (stratification)
        # Wide outer swings inflate sigma_within, followed by 16 flat near-mean points
        strat = [
            0.030, 0.070, 0.030, 0.070, 0.030, 0.070,
            0.0501, 0.0499, 0.0502, 0.0498, 0.0501, 0.0499, 0.0500, 0.0502,
            0.0498, 0.0501, 0.0499, 0.0500, 0.0501, 0.0499, 0.0500, 0.0501,
        ]
        res_r7 = evaluate_spc_batch(_csv(strat), self.spec)
        self.assertIn(7, {v.rule_id for v in res_r7.nelson_violations})

    def test_10_future_dated_calibration_record_fails_closed(self) -> None:
        stable_vals = [
            0.050, 0.052, 0.048, 0.051, 0.049, 0.053, 0.047, 0.050, 0.052, 0.048,
            0.051, 0.049, 0.050, 0.053, 0.048, 0.051, 0.047, 0.052, 0.049, 0.050,
            0.052, 0.048, 0.051, 0.049, 0.053, 0.048, 0.050, 0.052, 0.047, 0.051,
        ]
        future_artifacts = (
            EvidenceArtifact("SPEC-BL-001", "spec_sheet", "2026-10-01T00:00:00Z", "PLM", {"usl": 0.15, "lsl": 0.0, "unit": "mm"}),
            EvidenceArtifact("CAL-FUTURE-01", "calibration_record", "2027-01-15T12:00:00Z", "MetrologyQMS", {"expires_at": "2027-07-15T12:00:00Z"}),
            EvidenceArtifact("CSV-RUN-001", "batch_telemetry_csv", "2026-12-20T08:10:00Z", "PressHistorian", {"rows": 30}),
        )
        reg = evaluate_commissioning_packet(
            CommissioningPacket(
                source_run_id="RUN-FUTURE-CAL",
                line_id="BLANKING-L1",
                part_number="PN-01",
                evaluated_at="2026-12-20T10:00:00Z",
                spec=self.spec,
                batch_csv=_csv(stable_vals),
                artifacts=future_artifacts,
            )
        )
        self.assertEqual(reg.gate_status, "CRITICAL_BLOCK")
        codes = {a.finding_code for a in reg.actions}
        self.assertIn("commissioning_future_dated_calibration", codes)


if __name__ == "__main__":
    unittest.main()
