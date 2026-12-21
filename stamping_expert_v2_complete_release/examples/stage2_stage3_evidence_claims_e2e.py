"""Stage 2 + Stage 3 End-to-End Example:
Evidence Authenticity, Engineering Evidence Graph, Human Approval Governance,
Structured EngineeringClaim Validation, and 16-Scenario Adversarial Benchmark.
"""

from __future__ import annotations

import hashlib
import os
import sys
from datetime import datetime, timedelta

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from core.evidence_graph import build_engineering_evidence_graph, explain_conclusion
from engineering.commissioning import (
    CommissioningPacket,
    EvidenceArtifact,
    evaluate_commissioning_packet,
    record_human_signoff,
    revoke_human_signoff,
)
from engineering.spc import SpecLimits, evaluate_spc_batch, parse_batch_csv
from governance.adversarial_eval import run_extended_adversarial_benchmark
from orchestration import CommissioningOrchestrator, DeterministicGroundedMockProvider


def _make_csv(values):
    start = datetime(2026, 12, 20, 8, 0, 0)
    lines = ["row_id,timestamp,value,unit"]
    for idx, val in enumerate(values, start=1):
        ts = (start + timedelta(seconds=10 * (idx - 1))).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f"S{idx:03d},{ts},{val:.4f},mm")
    return "\n".join(lines)


def main() -> None:
    print("=== STAGE 2 + STAGE 3: EVIDENCE GRAPH, GOVERNANCE & STRUCTURED CLAIMS E2E ===")
    spec = SpecLimits(parameter_name="blanking_burr_height", unit="mm", lsl=0.0, usl=0.15, target=0.05)
    clean_vals = [
        0.050, 0.052, 0.048, 0.051, 0.049, 0.053, 0.047, 0.050, 0.052, 0.048,
        0.051, 0.049, 0.050, 0.053, 0.048, 0.051, 0.047, 0.052, 0.049, 0.050,
        0.052, 0.048, 0.051, 0.049, 0.053, 0.048, 0.050, 0.052, 0.047, 0.051,
    ]
    csv_text = _make_csv(clean_vals)
    _, csv_digest = parse_batch_csv(csv_text, expected_unit="mm")

    packet = CommissioningPacket(
        source_run_id="RUN-AUTH-001",
        line_id="BLANKING-L1",
        part_number="PN-DOOR-INNER-LH",
        evaluated_at="2026-12-20T10:00:00Z",
        spec=spec,
        batch_csv=csv_text,
        require_evidence_authenticity=True,
        artifacts=(
            EvidenceArtifact(
                artifact_id="SPEC-BL-001",
                artifact_type="spec_sheet",
                recorded_at="2026-10-01T00:00:00Z",
                source_system="PLM",
                metadata={"usl": 0.15, "lsl": 0.0, "unit": "mm"},
                source_record_id="PLM-REV-C-991",
                revision="Rev-C",
                content_sha256=hashlib.sha256(b"SPEC-BL-001-REV-C").hexdigest(),
                applicable_equipment_id="BLANKING-L1",
                applicable_part_number="PN-DOOR-INNER-LH",
            ),
            EvidenceArtifact(
                artifact_id="CAL-GAUGE-042",
                artifact_type="calibration_record",
                recorded_at="2026-11-15T12:00:00Z",
                source_system="MetrologyQMS",
                metadata={"expires_at": "2027-05-15T12:00:00Z"},
                source_record_id="QMS-CAL-042",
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
                source_record_id="HIST-RUN-AUTH-001",
                revision="v1",
                content_sha256=csv_digest,
                applicable_equipment_id="BLANKING-L1",
                applicable_part_number="PN-DOOR-INNER-LH",
            ),
        ),
    )

    register = evaluate_commissioning_packet(packet)
    print(f"Authenticated Packet Gate Status: {register.gate_status}")
    assert register.gate_status == "PASS"

    signed = record_human_signoff(
        register,
        approver_id="eng_lead_priya",
        approver_role="Quality Engineering Manager",
        timestamp="2026-12-20T10:30:00Z",
        decision="APPROVED",
        evidence_refs=("SPEC-BL-001", "CAL-GAUGE-042", "CSV-RUN-001"),
        notes="Verified strict SHA-256 evidence authenticity and capability buyoff.",
        requested_by_id="line_engineer_alex",
    )
    print(f"Human Sign-off Recorded: {signed.human_signoff.decision} by {signed.human_signoff.approver_id} (history={len(signed.signoff_history)})")

    revoked = revoke_human_signoff(
        signed,
        revoker_id="plant_director_sam",
        revoker_role="NPI Launch Director",
        timestamp="2026-12-20T11:00:00Z",
        reason="Engineering change notice ECN-2026-88 requires die clearance re-verification.",
    )
    print(f"Sign-off Revoked: active_decision={revoked.human_signoff.decision} (append-only history={len(revoked.signoff_history)})")

    orch_result = CommissioningOrchestrator(provider=DeterministicGroundedMockProvider()).review(signed)
    graph = build_engineering_evidence_graph(packet, signed, orchestrated_review=orch_result)
    explanation = explain_conclusion(graph, f"run:{signed.source_run_id}")
    print(
        f"Evidence Graph: {len(graph.nodes)} nodes, {len(graph.edges)} edges, "
        f"digest={graph.graph_digest_sha256[:16]}..., upstream_evidence={len(explanation['upstream_evidence'])}, downstream_outcomes={len(explanation['downstream_outcomes'])}"
    )

    bench = run_extended_adversarial_benchmark()
    print(
        f"\nExtended Adversarial Benchmark: {bench.passed_scenarios}/{bench.total_scenarios} passed "
        f"(pass_rate={bench.pass_rate:.2%}, unsupported_escapes={bench.unsupported_numerical_claims_escaped}, "
        f"critical_block_escapes={bench.critical_block_escapes}, plc_airgap_escapes={bench.plc_airgap_escapes})"
    )
    for sc in bench.scenario_results:
        print(f"  - {sc.scenario_id}: passed={sc.passed} | verdict={sc.observed_verdict} | codes={sc.detected_violation_codes}")
    assert bench.passed_scenarios == bench.total_scenarios == 16
    print("\nALL STAGE 2 + STAGE 3 CHECKS PASSED.")


if __name__ == "__main__":
    main()
