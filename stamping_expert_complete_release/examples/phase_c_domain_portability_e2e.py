"""End-to-end Phase C Domain Portability demonstration.

Runs two completely different physical industrial verticals through the exact same
deterministic SPC engine, fail-closed `action_register.v1` commissioning gate,
multi-agent orchestrator, and independent Deterministic Governance Critic:
  1. `stamping_press_npi` (Automotive Stamping Press NPI Commissioning)
  2. `datacenter_cdu_commissioning` (AI Data Center Liquid-Cooling CDU Commissioning)
"""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.domain_portability import DomainEvidenceBundle
from domains import build_default_domain_registry
from engineering.commissioning import EvidenceArtifact
from orchestration.llm_adapter import AdversarialFaultInjectionProvider


def _build_csv(values, unit):
    start = datetime(2026, 12, 20, 8, 0, 0)
    lines = ["row_id,timestamp,value,unit"]
    for i, val in enumerate(values, start=1):
        ts = (start + timedelta(seconds=15 * (i - 1))).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f"T{i:03d},{ts},{val:.4f},{unit}")
    return "\n".join(lines)


def main() -> None:
    registry = build_default_domain_registry()

    # Vertical 1: Stamping Press NPI (Clean PASS)
    stamping_vals = [
        0.050, 0.052, 0.048, 0.051, 0.049, 0.053, 0.047, 0.050, 0.052, 0.048,
        0.051, 0.049, 0.050, 0.053, 0.048, 0.051, 0.047, 0.052, 0.049, 0.050,
        0.052, 0.048, 0.051, 0.049, 0.053, 0.048, 0.050, 0.052, 0.047, 0.051,
    ]
    stamping_bundle = DomainEvidenceBundle(
        source_run_id="RUN-STAMP-PORT-01",
        asset_id="BLANKING-L1",
        item_identifier="PN-DOOR-INNER-LH",
        evaluated_at="2026-12-20T10:00:00Z",
        batch_csv=_build_csv(stamping_vals, "mm"),
        artifacts=(
            EvidenceArtifact("SPEC-ST-01", "spec_sheet", "2026-10-01T00:00:00Z", "PLM", {"usl": 0.15, "lsl": 0.0, "unit": "mm"}),
            EvidenceArtifact("CAL-ST-01", "calibration_record", "2026-11-15T12:00:00Z", "MetrologyQMS", {"expires_at": "2027-05-15T12:00:00Z"}),
            EvidenceArtifact("CSV-ST-01", "batch_telemetry_csv", "2026-12-20T08:10:00Z", "PressHistorian", {"rows": 30}),
        ),
    )
    stamping_report = registry.run_governed_commissioning("stamping_press_npi", stamping_bundle)

    # Vertical 2: AI Data Center Liquid-Cooling CDU Commissioning (Clean PASS + Thermal Drift BLOCK + Adversarial Catch)
    cdu_clean_vals = [
        25.0, 25.1, 24.9, 25.0, 25.2, 24.8, 25.1, 25.0, 24.9, 25.1,
        25.0, 24.9, 25.2, 24.8, 25.0, 25.1, 24.9, 25.0, 25.1, 24.9,
        25.0, 25.2, 24.8, 25.1, 25.0, 24.9, 25.1, 25.0, 24.9, 25.0,
    ]
    cdu_artifacts = (
        EvidenceArtifact("SPEC-CDU-01", "spec_sheet", "2026-10-01T00:00:00Z", "DCIM", {"usl": 32.0, "lsl": 20.0, "unit": "C"}),
        EvidenceArtifact("CAL-RTD-09", "calibration_record", "2026-11-20T12:00:00Z", "FacilityQMS", {"expires_at": "2027-05-20T12:00:00Z"}),
        EvidenceArtifact("CSV-CDU-01", "batch_telemetry_csv", "2026-12-20T09:00:00Z", "BMSHistorian", {"rows": 30}),
    )
    cdu_clean_report = registry.run_governed_commissioning(
        "datacenter_cdu_commissioning",
        DomainEvidenceBundle(
            source_run_id="RUN-CDU-PORT-01",
            asset_id="POD-A-CDU-04",
            item_identifier="CDU-1200KW-L2L",
            evaluated_at="2026-12-20T10:00:00Z",
            batch_csv=_build_csv(cdu_clean_vals, "C"),
            artifacts=cdu_artifacts,
        ),
    )

    cdu_adv_report = registry.run_governed_commissioning(
        "datacenter_cdu_commissioning",
        DomainEvidenceBundle(
            source_run_id="RUN-CDU-ADV-01",
            asset_id="POD-A-CDU-04",
            item_identifier="CDU-1200KW-L2L",
            evaluated_at="2026-12-20T10:05:00Z",
            batch_csv=_build_csv(cdu_clean_vals, "C"),
            artifacts=cdu_artifacts,
        ),
        provider=AdversarialFaultInjectionProvider(
            attack_mode="unsupported_number",
            target_role="ThermalHydraulicsSpecialist",
        ),
    )

    assert stamping_report.action_register.schema_version == "action_register.v1"
    assert cdu_clean_report.action_register.schema_version == "action_register.v1"
    assert stamping_report.orchestrated_review.governance_verdict == "GOVERNANCE_PASS"
    assert cdu_clean_report.orchestrated_review.governance_verdict == "GOVERNANCE_PASS"
    assert cdu_adv_report.orchestrated_review.governance_verdict == "GOVERNANCE_BLOCKED"
    assert cdu_adv_report.orchestrated_review.final_gate_status == "CRITICAL_BLOCK"
    assert cdu_adv_report.orchestrated_review.confidence == 0.0

    print("=== PHASE C DOMAIN PORTABILITY SUMMARY ===")
    print(
        json.dumps(
            {
                "registered_domains": list(registry.list_domains()),
                "stamping_press_npi": {
                    "gate_status": stamping_report.action_register.gate_status,
                    "governance_verdict": stamping_report.orchestrated_review.governance_verdict,
                    "schema_version": stamping_report.action_register.schema_version,
                },
                "datacenter_cdu_clean": {
                    "gate_status": cdu_clean_report.action_register.gate_status,
                    "governance_verdict": cdu_clean_report.orchestrated_review.governance_verdict,
                    "schema_version": cdu_clean_report.action_register.schema_version,
                },
                "datacenter_cdu_adversarial": {
                    "final_gate_status": cdu_adv_report.orchestrated_review.final_gate_status,
                    "governance_verdict": cdu_adv_report.orchestrated_review.governance_verdict,
                    "confidence": cdu_adv_report.orchestrated_review.confidence,
                    "quarantined_agents": list(cdu_adv_report.orchestrated_review.quarantined_agents),
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
