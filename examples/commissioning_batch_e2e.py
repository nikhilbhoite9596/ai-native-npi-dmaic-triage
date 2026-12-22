"""End-to-end Phase A Batch SPC & Commissioning Review Engine demonstration."""

import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from datetime import datetime, timedelta

from engineering.commissioning import (
    CommissioningPacket,
    EvidenceArtifact,
    evaluate_commissioning_packet,
    record_human_signoff,
)
from engineering.spc import SpecLimits


def _build_sample_csv(values, unit="mm"):
    start = datetime(2026, 12, 20, 8, 0, 0)
    lines = ["row_id,timestamp,value,unit"]
    for i, val in enumerate(values, start=1):
        ts = (start + timedelta(seconds=10 * (i - 1))).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f"S{i:03d},{ts},{val:.4f},{unit}")
    return "\n".join(lines)


def main():
    spec = SpecLimits(parameter_name="blanking_burr_height", unit="mm", lsl=0.0, usl=0.15, target=0.05)
    artifacts = (
        EvidenceArtifact("SPEC-BL-001", "spec_sheet", "2026-10-01T00:00:00Z", "PLM", {"usl": 0.15, "lsl": 0.0, "unit": "mm"}),
        EvidenceArtifact("CAL-GAUGE-042", "calibration_record", "2026-11-15T12:00:00Z", "MetrologyQMS", {"expires_at": "2027-05-15T12:00:00Z"}),
        EvidenceArtifact("CSV-RUN-001", "batch_telemetry_csv", "2026-12-20T08:10:00Z", "PressHistorian", {"rows": 30}),
    )

    # 1. Clean buyoff run + authorized human sign-off
    clean_vals = [
        0.050, 0.052, 0.048, 0.051, 0.049, 0.053, 0.047, 0.050, 0.052, 0.048,
        0.051, 0.049, 0.050, 0.053, 0.048, 0.051, 0.047, 0.052, 0.049, 0.050,
        0.052, 0.048, 0.051, 0.049, 0.053, 0.048, 0.050, 0.052, 0.047, 0.051,
    ]
    clean_reg = evaluate_commissioning_packet(
        CommissioningPacket(
            source_run_id="RUN-E2E-CLEAN",
            line_id="BLANKING-L1",
            part_number="PN-DOOR-INNER-LH",
            evaluated_at="2026-12-20T10:00:00Z",
            spec=spec,
            batch_csv=_build_sample_csv(clean_vals),
            artifacts=artifacts,
        )
    )
    signed_reg = record_human_signoff(
        clean_reg,
        approver_id="nbhoite",
        approver_role="Stamping Engineering Manager",
        requested_by_id="submitter_engineer_01",
        timestamp="2026-12-20T10:05:00Z",
        decision="APPROVED",
        evidence_refs=("SPEC-BL-001", "CAL-GAUGE-042", "CSV-RUN-001"),
        notes="I-MR stable and validated Cpk > 1.33.",
    )
    assert signed_reg.gate_status == "PASS"
    assert signed_reg.human_signoff.decision == "APPROVED"

    # 2. Drifting run (acceptable descriptive Cpk, but unstable via Nelson Rules -> REVIEW_REQUIRED)
    drift_vals = [
        0.041, 0.042, 0.040, 0.041, 0.042, 0.040, 0.041, 0.042, 0.040, 0.041,
        0.042, 0.040, 0.041, 0.042, 0.040, 0.045, 0.046, 0.047, 0.048, 0.049,
        0.050, 0.051, 0.052, 0.053, 0.054, 0.055, 0.056, 0.057, 0.058, 0.059,
    ]
    drift_reg = evaluate_commissioning_packet(
        CommissioningPacket(
            source_run_id="RUN-E2E-DRIFT",
            line_id="BLANKING-L1",
            part_number="PN-DOOR-INNER-LH",
            evaluated_at="2026-12-20T10:15:00Z",
            spec=spec,
            batch_csv=_build_sample_csv(drift_vals),
            artifacts=artifacts,
        )
    )
    assert drift_reg.gate_status in ("REVIEW_REQUIRED", "CRITICAL_BLOCK")
    assert drift_reg.spc_summary["capability_summary"]["capability_classification"] == "descriptive_only_unstable"
    assert len(drift_reg.actions) >= 1

    print("=== PHASE A E2E SUMMARY ===")
    print(json.dumps({
        "clean_run": {
            "gate_status": signed_reg.gate_status,
            "cpk": signed_reg.spc_summary["capability_summary"]["cpk"],
            "classification": signed_reg.spc_summary["capability_summary"]["capability_classification"],
            "signoff": signed_reg.human_signoff.decision,
        },
        "drift_run": {
            "gate_status": drift_reg.gate_status,
            "cpk_descriptive": drift_reg.spc_summary["capability_summary"]["cpk"],
            "classification": drift_reg.spc_summary["capability_summary"]["capability_classification"],
            "action_count": len(drift_reg.actions),
            "schema_version": drift_reg.schema_version,
        },
    }, indent=2))


if __name__ == "__main__":
    main()
