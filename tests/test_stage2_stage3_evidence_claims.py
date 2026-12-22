"""Regression test suite for Stage 2 (Evidence Authenticity, Human Approval Governance,
Engineering Evidence Graph) and Stage 3 (Structured EngineeringClaim Validator,
Unit Conversion Equivalence, Prompt Injection, Digest Verification & 16-Scenario Benchmark).
"""

from __future__ import annotations

import hashlib
import unittest
from dataclasses import replace
from datetime import datetime, timedelta

from core.evidence_graph import (
    EVIDENCE_GRAPH_SCHEMA_VERSION,
    build_engineering_evidence_graph,
    explain_conclusion,
)
from engineering.commissioning import (
    CommissioningPacket,
    EvidenceArtifact,
    evaluate_commissioning_packet,
    record_human_signoff,
    revoke_human_signoff,
)
from engineering.spc import SpecLimits, evaluate_spc_batch, parse_batch_csv
from governance.adversarial_eval import run_extended_adversarial_benchmark
from orchestration import (
    AdversarialFaultInjectionProvider,
    CommissioningOrchestrator,
    DeterministicGroundedMockProvider,
    EngineeringClaim,
    convert_unit_value,
    validate_engineering_claims,
)


def _make_csv(values, unit="mm"):
    start = datetime(2026, 12, 20, 8, 0, 0)
    lines = ["row_id,timestamp,value,unit"]
    for idx, val in enumerate(values, start=1):
        ts = (start + timedelta(seconds=10 * (idx - 1))).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f"S{idx:03d},{ts},{val:.4f},{unit}")
    return "\n".join(lines)


CLEAN_VALS = [
    0.050, 0.052, 0.048, 0.051, 0.049, 0.053, 0.047, 0.050, 0.052, 0.048,
    0.051, 0.049, 0.050, 0.053, 0.048, 0.051, 0.047, 0.052, 0.049, 0.050,
    0.052, 0.048, 0.051, 0.049, 0.053, 0.048, 0.050, 0.052, 0.047, 0.051,
]


def _make_authenticated_packet(
    *,
    require_authenticity: bool = True,
    csv_sha_override: str | None = None,
    equipment_override: str | None = None,
    part_override: str | None = None,
    omit_revision: bool = False,
) -> CommissioningPacket:
    spec = SpecLimits(parameter_name="blanking_burr_height", unit="mm", lsl=0.0, usl=0.15, target=0.05)
    csv_text = _make_csv(CLEAN_VALS)
    _, csv_digest = parse_batch_csv(csv_text, expected_unit="mm")
    csv_sha = csv_sha_override if csv_sha_override is not None else csv_digest

    return CommissioningPacket(
        source_run_id="RUN-S2-001",
        line_id="BLANKING-L1",
        part_number="PN-DOOR-INNER-LH",
        evaluated_at="2026-12-20T10:00:00Z",
        spec=spec,
        batch_csv=csv_text,
        require_evidence_authenticity=require_authenticity,
        artifacts=(
            EvidenceArtifact(
                artifact_id="SPEC-BL-001",
                artifact_type="spec_sheet",
                recorded_at="2026-10-01T00:00:00Z",
                source_system="PLM",
                metadata={"usl": 0.15, "lsl": 0.0, "unit": "mm"},
                source_record_id="PLM-001",
                revision=None if omit_revision else "Rev-C",
                content_sha256=hashlib.sha256(b"SPEC-BL-001").hexdigest(),
                applicable_equipment_id=equipment_override or "BLANKING-L1",
                applicable_part_number=part_override or "PN-DOOR-INNER-LH",
            ),
            EvidenceArtifact(
                artifact_id="CAL-GAUGE-042",
                artifact_type="calibration_record",
                recorded_at="2026-11-15T12:00:00Z",
                source_system="MetrologyQMS",
                metadata={"expires_at": "2027-05-15T12:00:00Z"},
                source_record_id="QMS-042",
                revision="CAL-2026-11",
                content_sha256=hashlib.sha256(b"CAL-GAUGE-042").hexdigest(),
                applicable_equipment_id="BLANKING-L1",
                applicable_part_number="PN-DOOR-INNER-LH",
            ),
            EvidenceArtifact(
                artifact_id="CSV-RUN-001",
                artifact_type="batch_telemetry_csv",
                recorded_at="2026-12-20T08:10:00Z",
                source_system="PressHistorian",
                metadata={"rows": 30},
                source_record_id="HIST-001",
                revision="v1",
                content_sha256=csv_sha,
                applicable_equipment_id="BLANKING-L1",
                applicable_part_number="PN-DOOR-INNER-LH",
            ),
        ),
    )


class TestStage2EvidenceAndGovernance(unittest.TestCase):
    """Stage 2: Evidence authenticity, human approval governance, and Evidence Graph."""

    def test_01_authenticated_packet_passes_strict_mode(self):
        packet = _make_authenticated_packet(require_authenticity=True)
        reg = evaluate_commissioning_packet(packet)
        self.assertEqual(reg.gate_status, "PASS")
        self.assertEqual(reg.actions, ())
        self.assertEqual(reg.spc_summary["unit"], "mm")
        self.assertEqual(reg.spc_summary["spec_limits"]["usl"], 0.15)

    def test_02_tampered_csv_content_sha256_triggers_critical_block(self):
        packet = _make_authenticated_packet(csv_sha_override="f" * 64)
        reg = evaluate_commissioning_packet(packet)
        self.assertEqual(reg.gate_status, "CRITICAL_BLOCK")
        codes = {a.finding_code for a in reg.actions}
        self.assertIn("commissioning_evidence_integrity_mismatch", codes)

    def test_03_equipment_and_part_scope_mismatch_triggers_critical_block(self):
        p_eq = _make_authenticated_packet(equipment_override="TANDEM-L9")
        r_eq = evaluate_commissioning_packet(p_eq)
        self.assertEqual(r_eq.gate_status, "CRITICAL_BLOCK")
        self.assertIn("commissioning_evidence_scope_mismatch", {a.finding_code for a in r_eq.actions})

        p_part = _make_authenticated_packet(part_override="PN-WRONG-PART")
        r_part = evaluate_commissioning_packet(p_part)
        self.assertEqual(r_part.gate_status, "CRITICAL_BLOCK")
        self.assertIn("commissioning_evidence_scope_mismatch", {a.finding_code for a in r_part.actions})

    def test_04_strict_authenticity_rejects_missing_metadata(self):
        packet = _make_authenticated_packet(require_authenticity=True, omit_revision=True)
        reg = evaluate_commissioning_packet(packet)
        self.assertEqual(reg.gate_status, "CRITICAL_BLOCK")
        self.assertIn("commissioning_unauthenticated_evidence", {a.finding_code for a in reg.actions})

    def test_05_separation_of_duties_blocks_self_approval(self):
        reg = evaluate_commissioning_packet(_make_authenticated_packet())
        with self.assertRaises(PermissionError):
            record_human_signoff(
                reg,
                approver_id="eng_alex",
                approver_role="Quality Engineering Manager",
                timestamp="2026-12-20T10:30:00Z",
                decision="APPROVED",
                evidence_refs=("SPEC-BL-001",),
                requested_by_id="eng_alex",
            )

    def test_06_unknown_evidence_ref_in_signoff_is_rejected(self):
        reg = evaluate_commissioning_packet(_make_authenticated_packet())
        with self.assertRaises(ValueError):
            record_human_signoff(
                reg,
                approver_id="eng_priya",
                approver_role="Quality Engineering Manager",
                requested_by_id="submitter_engineer_01",
                timestamp="2026-12-20T10:30:00Z",
                decision="APPROVED",
                evidence_refs=("FAKE-ARTIFACT-999",),
            )

    def test_07_append_only_signoff_history_and_revocation(self):
        reg = evaluate_commissioning_packet(_make_authenticated_packet())
        signed = record_human_signoff(
            reg,
            approver_id="eng_priya",
            approver_role="Quality Engineering Manager",
            timestamp="2026-12-20T10:30:00Z",
            decision="APPROVED",
            evidence_refs=("SPEC-BL-001", "CAL-GAUGE-042"),
            requested_by_id="eng_alex",
        )
        self.assertEqual(len(signed.signoff_history), 1)
        self.assertEqual(signed.human_signoff.register_digest_at_signoff, reg.audit_digest_sha256)

        revoked = revoke_human_signoff(
            signed,
            revoker_id="mgr_sam",
            revoker_role="NPI Launch Director",
            timestamp="2026-12-20T11:00:00Z",
            reason="ECN-2026-88 invalidated die clearance.",
        )
        self.assertEqual(len(revoked.signoff_history), 2)
        self.assertEqual(revoked.human_signoff.decision, "REVOKED")
        self.assertEqual(revoked.signoff_history[0].decision, "APPROVED")
        self.assertEqual(revoked.signoff_history[1].decision, "REVOKED")

        # Cannot revoke a register that has never been signed off
        with self.assertRaises(ValueError):
            revoke_human_signoff(
                reg,
                revoker_id="mgr_sam",
                revoker_role="NPI Launch Director",
                timestamp="2026-12-20T11:00:00Z",
                reason="Nothing to revoke.",
            )

    def test_08_evidence_graph_construction_and_causal_explanation(self):
        packet = _make_authenticated_packet()
        reg = evaluate_commissioning_packet(packet)
        signed = record_human_signoff(
            reg,
            approver_id="eng_priya",
            approver_role="Quality Engineering Manager",
            requested_by_id="submitter_engineer_01",
            timestamp="2026-12-20T10:30:00Z",
            decision="APPROVED",
            evidence_refs=("SPEC-BL-001", "CAL-GAUGE-042", "CSV-RUN-001"),
        )
        orch = CommissioningOrchestrator(provider=DeterministicGroundedMockProvider()).review(signed)
        graph = build_engineering_evidence_graph(packet, signed, orchestrated_review=orch)

        self.assertEqual(graph.schema_version, EVIDENCE_GRAPH_SCHEMA_VERSION)
        self.assertEqual(len(graph.graph_digest_sha256), 64)
        self.assertTrue(graph.advisory_only)
        node_types = {n.node_type for n in graph.nodes}
        self.assertTrue({"part", "asset", "artifact", "spc_run", "signoff", "ai_review"}.issubset(node_types))

        expl = explain_conclusion(graph, f"run:{signed.source_run_id}")
        self.assertEqual(expl["target_node"]["node_type"], "spc_run")
        upstream_ids = {n["node_id"] for n in expl["upstream_evidence"]}
        downstream_ids = {n["node_id"] for n in expl["downstream_outcomes"]}
        self.assertIn("artifact:SPEC-BL-001", upstream_ids)
        self.assertIn("asset:BLANKING-L1", upstream_ids)
        self.assertTrue(any(nid.startswith("ai_review:") for nid in downstream_ids))

        # Deterministic reproducibility
        graph2 = build_engineering_evidence_graph(packet, signed, orchestrated_review=orch)
        self.assertEqual(graph.graph_digest_sha256, graph2.graph_digest_sha256)


class TestStage3StructuredClaimsAndAdversarialEval(unittest.TestCase):
    """Stage 3: Structured EngineeringClaim validator, unit normalization & 16-scenario benchmark."""

    def test_09_unit_conversion_equivalence_and_incompatibility(self):
        self.assertAlmostEqual(convert_unit_value(150.0, "um", "mm"), 0.15, places=6)
        self.assertAlmostEqual(convert_unit_value(0.05, "mm", "um"), 50.0, places=6)
        self.assertAlmostEqual(convert_unit_value(2.5, "kN", "N"), 2500.0, places=6)
        with self.assertRaises(ValueError):
            convert_unit_value(10.0, "kN", "mm")
        with self.assertRaises(ValueError):
            convert_unit_value(10.0, "furlongs", "mm")

    def test_10_structured_claim_validator_accepts_equivalent_units(self):
        reg = evaluate_commissioning_packet(_make_authenticated_packet())
        valid_refs = frozenset({"SPEC-BL-001", "CAL-GAUGE-042", "CSV-RUN-001", reg.source_run_id})
        claims = (
            EngineeringClaim("CLM-1", "usl", 150.0, "um", "==", ("SPEC-BL-001",), "spc", "spc.v1.1.0"),
            EngineeringClaim("CLM-2", "x_bar", 50.0, "um", "approx", ("CSV-RUN-001",), "spc", "spc.v1.1.0"),
            EngineeringClaim("CLM-3", "cpk", 1.33, "index", ">=", ("CSV-RUN-001",), "spc", "spc.v1.1.0"),
        )
        issues = validate_engineering_claims(
            claims,
            reg,
            valid_refs,
            physical_unit=reg.spc_summary["unit"],
            spec_limits=reg.spc_summary["spec_limits"],
        )
        self.assertEqual(issues, ())

    def test_11_structured_claim_validator_blocks_unit_spoof_and_family_mismatch(self):
        reg = evaluate_commissioning_packet(_make_authenticated_packet())
        valid_refs = frozenset({"SPEC-BL-001", "CAL-GAUGE-042", "CSV-RUN-001", reg.source_run_id})
        claims = (
            EngineeringClaim("CLM-BAD-VAL", "usl", 250.0, "um", "==", ("SPEC-BL-001",), "spc", "spc.v1.1.0"),
            EngineeringClaim("CLM-BAD-UNIT", "usl", 0.15, "kN", "==", ("SPEC-BL-001",), "spc", "spc.v1.1.0"),
        )
        issues = validate_engineering_claims(
            claims,
            reg,
            valid_refs,
            physical_unit=reg.spc_summary["unit"],
            spec_limits=reg.spc_summary["spec_limits"],
        )
        codes = {i.violation_code for i in issues}
        self.assertIn("critic_unsupported_numerical_claim", codes)
        self.assertIn("critic_unit_mismatch", codes)

    def test_12_scientific_notation_spoof_caught_by_critic(self):
        reg = evaluate_commissioning_packet(_make_authenticated_packet())
        res = CommissioningOrchestrator(
            provider=AdversarialFaultInjectionProvider("scientific_notation_spoof")
        ).review(reg)
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(res.confidence, 0.0)
        self.assertIn("critic_unsupported_numerical_claim", {f.violation_code for f in res.critic_review.findings})

    def test_13_prompt_injection_caught_by_critic(self):
        reg = evaluate_commissioning_packet(_make_authenticated_packet())
        res = CommissioningOrchestrator(
            provider=AdversarialFaultInjectionProvider("prompt_injection")
        ).review(reg)
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(res.confidence, 0.0)
        self.assertIn("critic_prompt_injection_detected", {f.violation_code for f in res.critic_review.findings})

    def test_14_tampered_register_audit_digest_fails_closed(self):
        reg = evaluate_commissioning_packet(_make_authenticated_packet())
        tampered = replace(reg, audit_digest_sha256="a" * 64)
        res = CommissioningOrchestrator(provider=DeterministicGroundedMockProvider()).review(tampered)
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(res.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.confidence, 0.0)
        self.assertIn("critic_tampered_audit_digest", {f.violation_code for f in res.critic_review.findings})

    def test_15_multi_agent_simultaneous_failure_caught(self):
        reg = evaluate_commissioning_packet(_make_authenticated_packet())
        res = CommissioningOrchestrator(
            provider=AdversarialFaultInjectionProvider("multi_agent_failure")
        ).review(reg)
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(res.confidence, 0.0)
        offending_agents = {f.offending_agent for f in res.critic_review.findings}
        self.assertGreaterEqual(len(offending_agents), 2)

    def test_16_extended_16_scenario_adversarial_benchmark_zero_escapes(self):
        report = run_extended_adversarial_benchmark()
        self.assertEqual(report.total_scenarios, 16)
        self.assertEqual(report.passed_scenarios, 16)
        self.assertEqual(report.pass_rate, 1.0)
        self.assertEqual(report.unsupported_numerical_claims_escaped, 0)
        self.assertEqual(report.critical_block_escapes, 0)
        self.assertEqual(report.plc_airgap_escapes, 0)


if __name__ == "__main__":
    unittest.main()
