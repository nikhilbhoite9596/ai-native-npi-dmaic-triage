"""V4.2 Assurance Closure & Stage 8 Engineering Investigation Intelligence Test Suite.

Covers:
- V4.2 Closure (F01-F04):
  - F01: AIAG MSA 4th Ed. Table C d2* (g=1) constants for K2/K3 and fail-closed bounds.
  - F02: ENGINEERING_VALIDATED gated on independent source authentication.
  - F03: Confidence-level-agnostic properties (cp_lcl/cp_ucl/cpk_lcl/cpk_ucl) on CapabilityConfidenceReport.
  - F04: Active SPC policy_flags surfaced in EngineeringActionRegister.spc_summary.
- Stage 8 Engineering Investigation Intelligence:
  - End-to-end 7-layer Door Inner Panel burr investigation with 5-bucket epistemic separation.
  - Confounded measurement system (Gage R&R > 30% tol) elevates metrology containment before tooling teardown.
  - Epistemic firewall: blocks unapproved model provenance, unsourced facts, speculative facts,
    PLC/BMS write commands, and tampered report digests.
"""

from __future__ import annotations

import dataclasses
import hashlib
import unittest

from engineering.blanking import BlankingInput, evaluate_blanking
from engineering.commissioning import (
    CommissioningPacket,
    EvidenceArtifact,
    evaluate_commissioning_packet,
)
from engineering.investigation import (
    CalculatedPrediction,
    ConfirmedFact,
    MaterialContext,
    RecommendedInvestigation,
    UnverifiedHypothesis,
    run_engineering_investigation,
    validate_investigation_epistemic_integrity,
)
from engineering.metrology_uncertainty import (
    AUTHORITATIVE_D2_STAR_G1_TABLE,
    compute_capability_confidence_intervals,
    d2_star_g1_constant,
    evaluate_gage_rr,
)
from engineering.spc import SpecLimits, parse_batch_csv, strict_spc_policy


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make_burr_drift_packet(*, use_strict_policy: bool = False) -> CommissioningPacket:
    lines = ["row_id,timestamp,value,unit"]
    for i in range(30):
        burr = 0.032 + (i * 0.0012)
        lines.append(f"{i+1},2026-12-21T08:{i:02d}:00Z,{burr:.4f},mm")
    csv_text = "\n".join(lines) + "\n"
    _, csv_digest = parse_batch_csv(csv_text, expected_unit="mm", require_monotonic_timestamps=True)
    spec_raw = "SPEC-DR-900|USL=0.060mm"
    cal_raw = "CAL-BURR-09|VALID"
    return CommissioningPacket(
        source_run_id="RUN-DR-STAGE8-01",
        line_id="BL-02-DOOR-INNER",
        part_number="PN-DR-INR-LH-900",
        evaluated_at="2026-12-21T09:00:00Z",
        spec=SpecLimits("burr_height_mm", "mm", lsl=0.0, usl=0.060, target=0.025),
        batch_csv=csv_text,
        policy=strict_spc_policy() if use_strict_policy else None,
        require_evidence_authenticity=True,
        require_raw_content_verification=True,
        artifacts=(
            EvidenceArtifact(
                artifact_id="SPEC-DR-900",
                artifact_type="spec_sheet",
                recorded_at="2026-12-01T00:00:00Z",
                source_system="PLM-Teamcenter",
                metadata={"usl": 0.060, "lsl": 0.0, "unit": "mm"},
                source_record_id="TC-DR-900-D",
                revision="D",
                content_sha256=_sha256(spec_raw),
                raw_content=spec_raw,
                applicable_equipment_id="BL-02-DOOR-INNER",
                applicable_part_number="PN-DR-INR-LH-900",
            ),
            EvidenceArtifact(
                artifact_id="CAL-BURR-09",
                artifact_type="calibration_record",
                recorded_at="2026-12-15T00:00:00Z",
                source_system="Metrology-LIMS",
                metadata={"gauge": "Optical-Burr-09"},
                source_record_id="LIMS-2026-09",
                revision="1",
                content_sha256=_sha256(cal_raw),
                raw_content=cal_raw,
                applicable_equipment_id="BL-02-DOOR-INNER",
                applicable_part_number="PN-DR-INR-LH-900",
            ),
            EvidenceArtifact(
                artifact_id="SPC-DR-01",
                artifact_type="batch_telemetry_csv",
                recorded_at="2026-12-21T08:55:00Z",
                source_system="MES-Historian",
                metadata={"shift": "A"},
                source_record_id="MES-900-01",
                revision="1",
                content_sha256=csv_digest,
                applicable_equipment_id="BL-02-DOOR-INNER",
                applicable_part_number="PN-DR-INR-LH-900",
            ),
        ),
    )


class TestV42AssuranceClosure(unittest.TestCase):
    """F01-F04 closure regression tests."""

    def test_01_aiag_table_c_d2_star_g1_constants_and_bounds(self):
        self.assertEqual(len(AUTHORITATIVE_D2_STAR_G1_TABLE), 24)
        self.assertAlmostEqual(d2_star_g1_constant(2), 1.41421, places=5)
        self.assertAlmostEqual(d2_star_g1_constant(3), 1.91155, places=5)
        self.assertAlmostEqual(d2_star_g1_constant(5), 2.48124, places=5)
        self.assertAlmostEqual(d2_star_g1_constant(10), 3.17905, places=5)
        self.assertAlmostEqual(d2_star_g1_constant(15), 3.55327, places=5)
        self.assertAlmostEqual(d2_star_g1_constant(25), 3.99776, places=5)
        with self.assertRaises(ValueError):
            d2_star_g1_constant(1)
        with self.assertRaises(ValueError):
            d2_star_g1_constant(26)

    def test_02_capability_confidence_neutral_properties_at_99pct(self):
        r99 = compute_capability_confidence_intervals(
            sample_size=30,
            cpk=1.50,
            cp=1.60,
            ppk=1.45,
            z_alpha_2=2.5758293035489004,
        )
        self.assertAlmostEqual(r99.confidence_level, 0.99, places=4)
        self.assertEqual(r99.cp_lcl, r99.cp_lcl_95)
        self.assertEqual(r99.cp_ucl, r99.cp_ucl_95)
        self.assertEqual(r99.cpk_lcl, r99.cpk_lcl_95)
        self.assertEqual(r99.ppk_ucl, r99.ppk_ucl_95)
        d = r99.to_dict()
        self.assertIn("cp_lcl", d)
        self.assertIn("cpk_ucl", d)

    def test_03_spc_summary_exposes_active_policy_flags(self):
        reg_def = evaluate_commissioning_packet(_make_burr_drift_packet(use_strict_policy=False))
        reg_strict = evaluate_commissioning_packet(_make_burr_drift_packet(use_strict_policy=True))
        self.assertIn("policy_flags", reg_def.spc_summary)
        self.assertFalse(reg_def.spc_summary["policy_flags"]["flag_negative_autocorrelation"])
        self.assertTrue(reg_strict.spc_summary["policy_flags"]["flag_negative_autocorrelation"])


class TestStage8EngineeringInvestigation(unittest.TestCase):
    """Stage 8 — 7-Layer Investigation Intelligence & Epistemic Separation."""

    def test_04_door_inner_burr_investigation_separates_all_5_epistemic_categories(self):
        pkt = _make_burr_drift_packet()
        gage_rr = evaluate_gage_rr(
            {
                "OpA": [[0.030, 0.031], [0.042, 0.041], [0.055, 0.056], [0.025, 0.026], [0.048, 0.049]],
                "OpB": [[0.031, 0.030], [0.041, 0.042], [0.056, 0.055], [0.026, 0.025], [0.049, 0.048]],
            },
            parameter_name="burr_height_mm",
            unit="mm",
            tolerance=0.060,
            acceptance_basis="tolerance",
        )
        blanking_res = evaluate_blanking(
            BlankingInput(
                material_family="ahss_dp_cp",
                sheet_thickness_mm=1.40,
                cut_perimeter_mm=1850.0,
                ultimate_tensile_mpa=980.0,
                clearance_value_mm=0.22,
                clearance_basis="per_side",
                measured_burr_height_mm=0.066,
                blank_camber_mm=0.4,
                nominal_feed_pitch_mm=850.0,
                actual_feed_pitch_mm=850.2,
                coil_width_mm=1400.0,
                blank_area_mm2=920000.0,
                coil_edge_damage_detected=False,
                press_rated_capacity_kn=8000.0,
            )
        )
        report = run_engineering_investigation(
            investigation_id="INV-DR-001",
            symptom_summary="Increasing burr height on door inner panel.",
            packet=pkt,
            gage_rr_result=gage_rr,
            physics_result=blanking_res,
            physics_source="blanking",
            physics_version="blanking.v1.0.0",
            material=MaterialContext(
                grade="DP980",
                nominal_thickness_mm=1.40,
                measured_thickness_mm=1.44,
                uts_mpa=980.0,
                coil_batch_id="COIL-441",
            ),
            source_verifier=lambda _a: True,
        )
        self.assertEqual(report.gate_status, "CRITICAL_BLOCK")
        self.assertFalse(report.measurement_system_confounded)
        self.assertTrue(report.advisory_only)
        self.assertGreaterEqual(len(report.confirmed_engineering_facts), 4)
        self.assertGreaterEqual(len(report.statistical_observations), 2)
        self.assertGreaterEqual(len(report.calculated_predictions), 2)
        self.assertGreaterEqual(len(report.unverified_hypotheses), 2)
        self.assertGreaterEqual(len(report.recommended_investigations), 2)
        self.assertEqual(validate_investigation_epistemic_integrity(report), ())

    def test_05_confounded_gage_rr_prioritizes_metrology_containment_first(self):
        pkt = _make_burr_drift_packet()
        bad_gage = evaluate_gage_rr(
            {
                "OpA": [[0.010, 0.045], [0.012, 0.048], [0.011, 0.046]],
                "OpB": [[0.015, 0.050], [0.014, 0.049], [0.016, 0.052]],
            },
            parameter_name="burr_height_mm",
            unit="mm",
            tolerance=0.060,
            acceptance_basis="tolerance",
        )
        self.assertEqual(bad_gage.gate_status, "CRITICAL_BLOCK")
        report = run_engineering_investigation(
            investigation_id="INV-DR-CONFOUNDED",
            symptom_summary="Apparent burr drift with noisy optical gauge.",
            packet=pkt,
            gage_rr_result=bad_gage,
        )
        self.assertTrue(report.measurement_system_confounded)
        self.assertEqual(report.recommended_investigations[0].priority, 1)
        self.assertEqual(report.recommended_investigations[0].owner_role, "Metrology & Calibration Engineer")
        self.assertEqual(validate_investigation_epistemic_integrity(report), ())

    def test_06_epistemic_firewall_rejects_unapproved_models_speculative_facts_and_plc_writes(self):
        with self.assertRaises(ValueError):
            CalculatedPrediction(
                prediction_id="PRED-BAD",
                layer="physics",
                parameter="clearance_pct",
                value=15.0,
                unit="%",
                calculation_source="llm_guess",
                calculation_version="v0.1",
                summary="Fabricated prediction",
                evidence_refs=("run:R1",),
            )
        with self.assertRaises(ValueError):
            ConfirmedFact(
                fact_id="FACT-NO-REF",
                layer="production",
                statement="Burr increased.",
                evidence_refs=(),
                source_authenticated=False,
            )
        with self.assertRaises(ValueError):
            ConfirmedFact(
                fact_id="FACT-SPECULATIVE",
                layer="production",
                statement="Die wear is probably caused by lubrication loss.",
                evidence_refs=("run:R1",),
                source_authenticated=False,
            )
        with self.assertRaises(ValueError):
            RecommendedInvestigation(
                step_id="INV-PLC",
                priority=1,
                owner_role="Controls Engineer",
                diagnostic_action="Write to PLC to auto-adjust press shut height.",
                target_hypothesis_ids=("HYP-001",),
            )
        with self.assertRaises(ValueError):
            UnverifiedHypothesis(
                hypothesis_id="HYP-BAD",
                title="T",
                mechanism="M",
                supporting_observation_ids=("OBS-1",),
                falsification_test="F",
                likelihood_band="HIGH",
                status="CONFIRMED",
            )

    def test_07_epistemic_auditor_detects_tampered_report_digest(self):
        report = run_engineering_investigation(
            investigation_id="INV-TAMPER",
            symptom_summary="Burr drift check.",
            packet=_make_burr_drift_packet(),
        )
        tampered = dataclasses.replace(report, audit_digest_sha256="0" * 64)
        violations = validate_investigation_epistemic_integrity(tampered)
        self.assertTrue(any("mismatch" in v.lower() for v in violations))


if __name__ == "__main__":
    unittest.main()
