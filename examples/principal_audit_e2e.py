"""Stages 4, 5 & 6 End-to-End Principal Audit Example:
  - Stage 4: Hash-Chained Tamper-Evident AuditLedger + ResilientLLMProvider Circuit Breaker
  - Stage 5: AIAG MSA Gage R&R + 95% Capability Confidence Intervals
  - Stage 6: 3-Vertical Industrial Portability (Stamping + Data Center CDU + EV Battery Cell)
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timedelta

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from core.audit_ledger import AuditLedger, verify_ledger_integrity
from core.domain_portability import DomainEvidenceBundle
from domains import build_default_domain_registry
from engineering.commissioning import EvidenceArtifact
from engineering.metrology_uncertainty import (
    compute_capability_confidence_intervals,
    evaluate_gage_rr,
)
from orchestration import (
    DeterministicGroundedMockProvider,
    ResiliencePolicy,
    ResilientLLMProvider,
)


def _make_csv(values, unit):
    start = datetime(2026, 12, 21, 8, 0, 0)
    lines = ["row_id,timestamp,value,unit"]
    for idx, val in enumerate(values, start=1):
        ts = (start + timedelta(seconds=10 * (idx - 1))).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f"B{idx:03d},{ts},{val:.4f},{unit}")
    return "\n".join(lines)


def main() -> None:
    print("=== STAGES 4 + 5 + 6: PRINCIPAL AUDIT, METROLOGY & 3-VERTICAL PORTABILITY E2E ===")

    # 1. Stage 5: AIAG MSA Gage R&R study (acceptable laser thickness gauge)
    gage_data = {
        "Op_A": [[121.0, 121.1], [123.5, 123.6], [125.0, 125.1], [127.2, 127.1], [129.4, 129.5]],
        "Op_B": [[121.1, 121.0], [123.6, 123.5], [125.1, 125.0], [127.1, 127.2], [129.5, 129.4]],
        "Op_C": [[121.0, 121.1], [123.5, 123.6], [125.0, 125.1], [127.2, 127.1], [129.4, 129.5]],
    }
    msa = evaluate_gage_rr(
        gage_data,
        parameter_name="anode_coating_thickness_um",
        unit="um",
        tolerance=20.0,
    )
    print(f"Stage 5 Gage R&R: gate={msa.gate_status}, %GRR_tol={msa.pct_grr_tolerance:.2f}%, ndc={msa.ndc}")
    assert msa.gate_status == "PASS"

    # 2. Stage 6: Run 3rd industrial vertical (EV Battery Electrode Coating) through ResilientLLMProvider
    registry = build_default_domain_registry()
    print(f"Stage 6 Registered Verticals ({len(registry.list_domains())}): {registry.list_domains()}")
    assert len(registry.list_domains()) == 3

    resilient_provider = ResilientLLMProvider(
        DeterministicGroundedMockProvider(),
        policy=ResiliencePolicy(max_retries=2, base_backoff_s=0.0, failure_threshold=3),
    )

    battery_vals = [
        125.0, 125.2, 124.8, 125.1, 124.9, 125.3, 124.7, 125.0, 125.2, 124.8,
        125.1, 124.9, 125.0, 125.3, 124.8, 125.1, 124.7, 125.2, 124.9, 125.0,
        125.2, 124.8, 125.1, 124.9, 125.3, 124.8, 125.0, 125.2, 124.7, 125.1,
    ]
    bundle = DomainEvidenceBundle(
        source_run_id="RUN-BATT-COAT-01",
        asset_id="COATER-LINE-03",
        item_identifier="CELL-4680-ANODE-REV2",
        evaluated_at="2026-12-21T10:00:00Z",
        batch_csv=_make_csv(battery_vals, "um"),
        artifacts=(
            EvidenceArtifact("SPEC-COAT-01", "spec_sheet", "2026-10-01T00:00:00Z", "CellPLM", {"usl": 135.0, "lsl": 115.0, "unit": "um"}),
            EvidenceArtifact("CAL-BETA-07", "calibration_record", "2026-11-20T12:00:00Z", "MetrologyQMS", {"expires_at": "2027-05-20T12:00:00Z"}),
            EvidenceArtifact("CSV-COAT-01", "batch_telemetry_csv", "2026-12-21T09:00:00Z", "CellMES", {"rows": 30}),
        ),
    )
    report = registry.run_governed_commissioning("ev_battery_cell_formation", bundle, provider=resilient_provider)
    print(
        f"Stage 6 EV Battery Commissioning: register_gate={report.action_register.gate_status}, "
        f"ai_verdict={report.orchestrated_review.governance_verdict}, "
        f"provider_calls={resilient_provider.telemetry().successful_calls}/{resilient_provider.telemetry().total_calls}"
    )
    assert report.action_register.gate_status == "PASS"
    assert report.orchestrated_review.governance_verdict == "GOVERNANCE_PASS"

    # 3. Stage 5: 95% Capability Confidence Interval on the battery run
    cap = report.action_register.spc_summary["capability_summary"]
    ci = compute_capability_confidence_intervals(
        sample_size=30,
        cpk=cap["cpk"],
        ppk=cap["ppk"],
        policy_min_cpk=1.33,
    )
    print(f"Stage 5 Capability 95% CI: Cpk={ci.cpk_point} [{ci.cpk_lcl_95}, {ci.cpk_ucl_95}], gate={ci.gate_status}")
    assert ci.gate_status == "PASS"

    # 4. Stage 4: Record full lifecycle into tamper-evident hash-chained AuditLedger
    ledger = AuditLedger()
    msa_digest = hashlib.sha256(json.dumps(msa.to_dict(), sort_keys=True).encode("utf-8")).hexdigest()
    ledger.append(
        timestamp_utc="2026-12-21T09:30:00Z",
        event_type="gage_rr_study",
        source_run_id=bundle.source_run_id,
        actor_id="metrology_engine",
        gate_status=msa.gate_status,
        payload_digest_sha256=msa_digest,
        summary=f"Gage R&R %Tol={msa.pct_grr_tolerance:.2f}%, ndc={msa.ndc}",
    )
    ledger.append(
        timestamp_utc="2026-12-21T10:00:00Z",
        event_type="commissioning_evaluation",
        source_run_id=bundle.source_run_id,
        actor_id="commissioning_engine",
        gate_status=report.action_register.gate_status,
        payload_digest_sha256=report.action_register.audit_digest_sha256,
        summary="Deterministic SPC + evidence commissioning evaluation",
    )
    ledger.append(
        timestamp_utc="2026-12-21T10:01:00Z",
        event_type="orchestrated_review",
        source_run_id=bundle.source_run_id,
        actor_id="CommissioningOrchestrator",
        gate_status=report.orchestrated_review.final_gate_status,
        payload_digest_sha256=report.orchestrated_review.audit_digest_sha256,
        summary=f"AI governance verdict={report.orchestrated_review.governance_verdict}",
    )

    integrity = verify_ledger_integrity(ledger.entries)
    print(
        f"Stage 4 Audit Ledger: valid={integrity.valid}, entries={integrity.checked_entries}, "
        f"head={integrity.head_sha256[:16]}..."
    )
    assert integrity.valid and integrity.checked_entries == 3
    print("\nALL STAGES 4, 5 & 6 CHECKS PASSED.")


if __name__ == "__main__":
    main()
