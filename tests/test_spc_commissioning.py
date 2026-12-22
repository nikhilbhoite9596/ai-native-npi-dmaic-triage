"""Comprehensive regression suite for Phase A SPC & Commissioning Evidence Engine."""

import unittest
from datetime import datetime, timedelta, timezone

from engineering.commissioning import (
    ACTION_REGISTER_SCHEMA_VERSION,
    CommissioningPacket,
    EvidenceArtifact,
    evaluate_commissioning_packet,
    record_human_signoff,
)
from engineering.spc import (
    SPCPolicyProfile,
    SpecLimits,
    default_spc_policy,
    evaluate_spc_batch,
    parse_batch_csv,
)


def _make_csv(values, unit="mm", start_iso="2026-12-20T08:00:00Z", step_sec=10, header="row_id,timestamp,value,unit"):
    start = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
    rows = [header]
    for idx, val in enumerate(values, start=1):
        ts = (start + timedelta(seconds=step_sec * (idx - 1))).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append(f"S{idx:03d},{ts},{val},{unit}")
    return "\n".join(rows)


def _base_artifacts(cal_date="2026-11-15T12:00:00Z", spec_usl=0.15, spec_lsl=0.0, spec_unit="mm"):
    return (
        EvidenceArtifact(
            artifact_id="SPEC-BL-001",
            artifact_type="spec_sheet",
            recorded_at="2026-10-01T00:00:00Z",
            source_system="PLM",
            metadata={"usl": spec_usl, "lsl": spec_lsl, "unit": spec_unit},
        ),
        EvidenceArtifact(
            artifact_id="CAL-GAUGE-042",
            artifact_type="calibration_record",
            recorded_at=cal_date,
            source_system="MetrologyQMS",
            metadata={"expires_at": "2027-05-15T12:00:00Z"},
        ),
        EvidenceArtifact(
            artifact_id="CSV-RUN-20261220",
            artifact_type="batch_telemetry_csv",
            recorded_at="2026-12-20T08:10:00Z",
            source_system="PressHistorian",
            metadata={"rows": 30},
        ),
    )


class TestSPCAndCommissioningPhaseA(unittest.TestCase):
    def setUp(self):
        self.spec = SpecLimits(parameter_name="blanking_burr_height", unit="mm", lsl=0.0, usl=0.15, target=0.05)
        # Stable 30-stroke sequence well inside [0.00, 0.15] mm with healthy variance & no Nelson violations
        self.stable_values = [
            0.050, 0.052, 0.048, 0.051, 0.049, 0.053, 0.047, 0.050, 0.052, 0.048,
            0.051, 0.049, 0.050, 0.053, 0.048, 0.051, 0.047, 0.052, 0.049, 0.050,
            0.052, 0.048, 0.051, 0.049, 0.053, 0.048, 0.050, 0.052, 0.047, 0.051,
        ]

    def test_clean_buyoff_batch_passes_and_validates_capability(self):
        csv_text = _make_csv(self.stable_values)
        packet = CommissioningPacket(
            source_run_id="RUN-CLEAN-001",
            line_id="BLANKING-L1",
            part_number="PN-DOOR-INNER-LH",
            evaluated_at="2026-12-20T10:00:00Z",
            spec=self.spec,
            batch_csv=csv_text,
            artifacts=_base_artifacts(),
        )
        reg = evaluate_commissioning_packet(packet)
        self.assertEqual(reg.schema_version, ACTION_REGISTER_SCHEMA_VERSION)
        self.assertEqual(reg.gate_status, "PASS")
        self.assertTrue(reg.advisory_only)
        self.assertEqual(len(reg.actions), 0)
        self.assertEqual(reg.spc_summary["control_summary"]["chart_type"], "I-MR")
        self.assertTrue(reg.spc_summary["is_stable"])
        self.assertEqual(reg.spc_summary["capability_summary"]["capability_classification"], "validated_capability")
        self.assertGreater(reg.spc_summary["capability_summary"]["cpk"], 1.33)
        self.assertGreater(reg.spc_summary["capability_summary"]["ppk"], 1.33)

        signed = record_human_signoff(
            reg,
            approver_id="nbhoite",
            approver_role="Stamping Engineering Manager",
            requested_by_id="submitter_engineer_01",
            timestamp="2026-12-20T10:05:00Z",
            decision="APPROVED",
            evidence_refs=("SPEC-BL-001", "CAL-GAUGE-042", "CSV-RUN-20261220"),
            notes="Verified I-MR stability and Cpk > 1.33.",
        )
        self.assertIsNotNone(signed.human_signoff)
        self.assertEqual(signed.human_signoff.decision, "APPROVED")

    def test_csv_duplicate_headers_rejected_fail_closed(self):
        bad_csv = "row_id,timestamp,value,VALUE,unit\nS001,2026-12-20T08:00:00Z,0.05,0.05,mm\nS002,2026-12-20T08:00:10Z,0.05,0.05,mm"
        with self.assertRaisesRegex(ValueError, "Duplicate CSV header"):
            parse_batch_csv(bad_csv, expected_unit="mm")

        packet = CommissioningPacket(
            source_run_id="RUN-DUP-HDR",
            line_id="BLANKING-L1",
            part_number="PN-01",
            evaluated_at="2026-12-20T10:00:00Z",
            spec=self.spec,
            batch_csv=bad_csv,
            artifacts=_base_artifacts(),
        )
        reg = evaluate_commissioning_packet(packet)
        self.assertEqual(reg.gate_status, "CRITICAL_BLOCK")
        self.assertTrue(any(a.finding_code == "spc_csv_validation_error" for a in reg.actions))

    def test_csv_ambiguous_column_mapping_rejected(self):
        # Both 'value' and 'measurement' map to canonical 'value'
        ambig_csv = "row_id,timestamp,value,measurement,unit\nS001,2026-12-20T08:00:00Z,0.05,0.05,mm\nS002,2026-12-20T08:00:10Z,0.06,0.06,mm"
        with self.assertRaisesRegex(ValueError, "Ambiguous CSV column mapping"):
            parse_batch_csv(ambig_csv, expected_unit="mm")

    def test_csv_unit_mismatch_and_unsupported_units_rejected(self):
        mismatch_csv = _make_csv(self.stable_values[:5], unit="um")
        with self.assertRaisesRegex(ValueError, "Unit mismatch"):
            parse_batch_csv(mismatch_csv, expected_unit="mm")

        unsupported_csv = _make_csv(self.stable_values[:5], unit="furlongs")
        with self.assertRaisesRegex(ValueError, "Unsupported unit"):
            parse_batch_csv(unsupported_csv, expected_unit="mm")

    def test_zero_variance_triggers_critical_block_and_indeterminate_capability(self):
        flat_csv = _make_csv([0.05] * 30)
        res = evaluate_spc_batch(flat_csv, self.spec)
        self.assertEqual(res.gate_status, "CRITICAL_BLOCK")
        self.assertTrue(res.control_summary.zero_variance)
        self.assertEqual(res.capability_summary.capability_classification, "indeterminate_zero_variance")
        self.assertIsNone(res.capability_summary.cpk)

    def test_insufficient_and_underpowered_observations(self):
        single_csv = _make_csv([0.05])
        with self.assertRaisesRegex(ValueError, "Insufficient observations"):
            parse_batch_csv(single_csv, expected_unit="mm")

        # 12 observations: enough for control check (>=10), underpowered for capability (<25)
        short_csv = _make_csv(self.stable_values[:12])
        res = evaluate_spc_batch(short_csv, self.spec)
        self.assertEqual(res.gate_status, "REVIEW_REQUIRED")
        self.assertFalse(res.capability_summary.sample_size_adequate)
        self.assertEqual(res.capability_summary.capability_classification, "underpowered_sample")

    def test_unstable_process_despite_acceptable_cpk_cannot_pass(self):
        # All values stay tightly inside [0.04, 0.07] (huge descriptive Cpk >> 2.0),
        # but the last 10 points sit monotonically trending above center line -> Nelson Rules 2 & 3!
        drifting = [
            0.041, 0.042, 0.040, 0.041, 0.042, 0.040, 0.041, 0.042, 0.040, 0.041,
            0.042, 0.040, 0.041, 0.042, 0.040, 0.045, 0.046, 0.047, 0.048, 0.049,
            0.050, 0.051, 0.052, 0.053, 0.054, 0.055, 0.056, 0.057, 0.058, 0.059,
        ]
        res = evaluate_spc_batch(_make_csv(drifting), self.spec)
        self.assertGreater(res.capability_summary.cpk, 1.33)
        self.assertFalse(res.is_stable)
        self.assertEqual(res.capability_summary.capability_classification, "descriptive_only_unstable")
        self.assertNotEqual(res.gate_status, "PASS")

    def test_overlapping_nelson_rule_violations_are_reproducible(self):
        # Deliberate shift + monotonic trend + 3-sigma outlier triggers overlapping rules (1, 2, 3, 5, 6)
        vals = [
            0.040, 0.041, 0.039, 0.040, 0.041, 0.039, 0.040, 0.041, 0.039, 0.040,
            0.041, 0.039, 0.040, 0.041, 0.039, 0.050, 0.052, 0.054, 0.056, 0.058,
            0.060, 0.062, 0.064, 0.066, 0.068, 0.070, 0.072, 0.074, 0.076, 0.120,
        ]
        res = evaluate_spc_batch(_make_csv(vals), self.spec)
        triggered_rules = {v.rule_id for v in res.nelson_violations}
        self.assertTrue({1, 2, 3}.issubset(triggered_rules))
        for v in res.nelson_violations:
            self.assertTrue(len(v.evidence_row_ids) >= 1)
            self.assertEqual(len(v.evidence_row_ids), len(v.observation_timestamps))
            self.assertEqual(v.evaluation_result, "VIOLATION")
            self.assertIn("usl", v.spec_reference)
            self.assertIsInstance(v.reference_center_line, float)

    def test_missing_or_non_monotonic_timestamps_rejected(self):
        missing_ts = "row_id,timestamp,value,unit\nS001,,0.05,mm\nS002,2026-12-20T08:00:10Z,0.05,mm"
        with self.assertRaisesRegex(ValueError, "missing or blank timestamp"):
            parse_batch_csv(missing_ts, expected_unit="mm")

        non_mono = (
            "row_id,timestamp,value,unit\n"
            "S001,2026-12-20T08:01:00Z,0.05,mm\n"
            "S002,2026-12-20T08:00:30Z,0.05,mm"
        )
        with self.assertRaisesRegex(ValueError, "Non-monotonic timestamp"):
            parse_batch_csv(non_mono, expected_unit="mm")

    def test_missing_required_evidence_triggers_critical_block(self):
        # Omit calibration_record
        incomplete_arts = tuple(a for a in _base_artifacts() if a.artifact_type != "calibration_record")
        packet = CommissioningPacket(
            source_run_id="RUN-MISSING-CAL",
            line_id="BLANKING-L1",
            part_number="PN-01",
            evaluated_at="2026-12-20T10:00:00Z",
            spec=self.spec,
            batch_csv=_make_csv(self.stable_values),
            artifacts=incomplete_arts,
        )
        reg = evaluate_commissioning_packet(packet)
        self.assertEqual(reg.gate_status, "CRITICAL_BLOCK")
        self.assertTrue(any(a.finding_code == "commissioning_missing_required_evidence" for a in reg.actions))

    def test_stale_calibration_record_triggers_critical_block(self):
        stale_arts = _base_artifacts(cal_date="2025-01-01T12:00:00Z")
        packet = CommissioningPacket(
            source_run_id="RUN-STALE-CAL",
            line_id="BLANKING-L1",
            part_number="PN-01",
            evaluated_at="2026-12-20T10:00:00Z",
            spec=self.spec,
            batch_csv=_make_csv(self.stable_values),
            artifacts=stale_arts,
            max_calibration_age_days=180,
        )
        reg = evaluate_commissioning_packet(packet)
        self.assertEqual(reg.gate_status, "CRITICAL_BLOCK")
        self.assertTrue(any(a.finding_code == "commissioning_stale_calibration" for a in reg.actions))

    def test_conflicting_evidence_artifacts_trigger_critical_block(self):
        arts = _base_artifacts() + (
            EvidenceArtifact(
                artifact_id="SPEC-BL-002-CONFLICT",
                artifact_type="spec_sheet",
                recorded_at="2026-11-01T00:00:00Z",
                source_system="LegacyPDF",
                metadata={"usl": 0.25, "lsl": 0.0, "unit": "mm"},
            ),
        )
        packet = CommissioningPacket(
            source_run_id="RUN-CONFLICT",
            line_id="BLANKING-L1",
            part_number="PN-01",
            evaluated_at="2026-12-20T10:00:00Z",
            spec=self.spec,
            batch_csv=_make_csv(self.stable_values),
            artifacts=arts,
        )
        reg = evaluate_commissioning_packet(packet)
        self.assertEqual(reg.gate_status, "CRITICAL_BLOCK")
        self.assertTrue(any(a.finding_code == "commissioning_conflicting_evidence" for a in reg.actions))

    def test_unauthorized_human_approval_and_critical_block_override_rejected(self):
        packet_pass = CommissioningPacket(
            source_run_id="RUN-AUTH-01",
            line_id="BLANKING-L1",
            part_number="PN-01",
            evaluated_at="2026-12-20T10:00:00Z",
            spec=self.spec,
            batch_csv=_make_csv(self.stable_values),
            artifacts=_base_artifacts(),
        )
        reg_pass = evaluate_commissioning_packet(packet_pass)
        with self.assertRaises(PermissionError):
            record_human_signoff(
                reg_pass,
                approver_id="intern01",
                approver_role="AI Assistant",
                requested_by_id="submitter_engineer_01",
                timestamp="2026-12-20T10:05:00Z",
                decision="APPROVED",
                evidence_refs=("SPEC-BL-001",),
            )

        # Even an authorized manager cannot APPROVED-override a CRITICAL_BLOCK
        packet_block = CommissioningPacket(
            source_run_id="RUN-AUTH-02",
            line_id="BLANKING-L1",
            part_number="PN-01",
            evaluated_at="2026-12-20T10:00:00Z",
            spec=self.spec,
            batch_csv=_make_csv([0.05] * 30),  # zero variance -> CRITICAL_BLOCK
            artifacts=_base_artifacts(),
        )
        reg_block = evaluate_commissioning_packet(packet_block)
        self.assertEqual(reg_block.gate_status, "CRITICAL_BLOCK")
        with self.assertRaises(PermissionError):
            record_human_signoff(
                reg_block,
                approver_id="nbhoite",
                approver_role="Stamping Engineering Manager",
                requested_by_id="submitter_engineer_01",
                timestamp="2026-12-20T10:05:00Z",
                decision="APPROVED",
                evidence_refs=("CSV-RUN-20261220",),
            )

    def test_audit_reproducibility_identical_batch_and_policy(self):
        csv_text = _make_csv(self.stable_values)
        policy = default_spc_policy()
        p1 = CommissioningPacket(
            source_run_id="RUN-REPRO-01",
            line_id="BLANKING-L1",
            part_number="PN-01",
            evaluated_at="2026-12-20T10:00:00Z",
            spec=self.spec,
            batch_csv=csv_text,
            artifacts=_base_artifacts(),
            policy=policy,
        )
        r1 = evaluate_commissioning_packet(p1)
        r2 = evaluate_commissioning_packet(p1)
        self.assertEqual(r1.audit_digest_sha256, r2.audit_digest_sha256)
        self.assertEqual(r1.to_dict(), r2.to_dict())


if __name__ == "__main__":
    unittest.main()
