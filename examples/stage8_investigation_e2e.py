"""Stage 8 End-to-End Example — Door Inner Panel Increasing Burr Height Investigation.

Demonstrates 7-layer Engineering Investigation Intelligence combining Production, SPC,
AIAG MSA Gage R&R, Blanking Physics, Materials, Evidence Graph, and strict 5-bucket
epistemic separation (Facts vs. Observations vs. Predictions vs. Unverified Hypotheses
vs. Advisory Investigations).
"""

from __future__ import annotations

import hashlib
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from engineering.blanking import BlankingInput, evaluate_blanking
from engineering.commissioning import CommissioningPacket, EvidenceArtifact
from engineering.investigation import (
    MaterialContext,
    run_engineering_investigation,
    validate_investigation_epistemic_integrity,
)
from engineering.metrology_uncertainty import evaluate_gage_rr
from engineering.spc import SpecLimits, parse_batch_csv


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> None:
    # 1. Production batch CSV showing increasing burr height trend on Door Inner Panel
    lines = ["row_id,timestamp,value,unit"]
    for i in range(30):
        burr = 0.032 + (i * 0.0012)  # Steady upward drift crossing 0.060 mm USL
        lines.append(f"{i+1},2026-12-21T08:{i:02d}:00Z,{burr:.4f},mm")
    csv_text = "\n".join(lines) + "\n"
    _, csv_digest = parse_batch_csv(csv_text, expected_unit="mm", require_monotonic_timestamps=True)

    spec_raw = "SPEC-DOOR-INNER-REV-D|BURR_USL=0.060mm"
    cal_raw = "CAL-OPTICAL-BURR-09|CERT_VALID_2027"

    packet = CommissioningPacket(
        source_run_id="RUN-DOOR-INNER-20261221",
        line_id="BL-02-DOOR-INNER",
        part_number="PN-DR-INR-LH-900",
        evaluated_at="2026-12-21T09:00:00Z",
        spec=SpecLimits("burr_height_mm", "mm", lsl=0.0, usl=0.060, target=0.025),
        batch_csv=csv_text,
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
                artifact_id="SPC-DR-20261221",
                artifact_type="batch_telemetry_csv",
                recorded_at="2026-12-21T08:55:00Z",
                source_system="MES-Historian",
                metadata={"shift": "A"},
                source_record_id="MES-900-20261221",
                revision="1",
                content_sha256=csv_digest,
                applicable_equipment_id="BL-02-DOOR-INNER",
                applicable_part_number="PN-DR-INR-LH-900",
            ),
        ),
    )

    # 2. AIAG MSA Gage R&R study on optical burr gauge (adequate gauge, <10% tolerance)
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

    # 3. Deterministic blanking physics (over-clearance on 1.40 mm DP980 AHSS)
    blanking_res = evaluate_blanking(
        BlankingInput(
            material_family="ahss_dp_cp",
            sheet_thickness_mm=1.40,
            cut_perimeter_mm=1850.0,
            ultimate_tensile_mpa=980.0,
            clearance_value_mm=0.22,  # 15.7% per side -> over-clearance for burr control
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

    # 4. Run full 7-layer investigation
    report = run_engineering_investigation(
        investigation_id="INV-DOOR-INNER-BURR-001",
        symptom_summary="Increasing burr height trend on LH Door Inner Panel blanking line BL-02.",
        packet=packet,
        gage_rr_result=gage_rr,
        physics_result=blanking_res,
        physics_source="blanking",
        physics_version="blanking.v1.0.0",
        material=MaterialContext(
            grade="DP980",
            nominal_thickness_mm=1.40,
            measured_thickness_mm=1.44,
            uts_mpa=980.0,
            coil_batch_id="COIL-DP980-2026-441",
        ),
        source_verifier=lambda _art: True,
    )

    violations = validate_investigation_epistemic_integrity(report)
    assert not violations, f"Epistemic integrity violations: {violations}"

    print(f"=== Stage 8 Investigation Report: {report.investigation_id} ===")
    print(f"Gate Status: {report.gate_status} | MSA Confounded: {report.measurement_system_confounded}")
    print(f"Confirmed Facts: {len(report.confirmed_engineering_facts)}")
    print(f"Statistical Observations: {len(report.statistical_observations)}")
    print(f"Calculated Predictions: {len(report.calculated_predictions)}")
    print(f"Unverified Hypotheses: {len(report.unverified_hypotheses)}")
    print(f"Recommended Investigations: {len(report.recommended_investigations)}")
    print(f"Audit Digest SHA-256: {report.audit_digest_sha256[:16]}... | Violations: {len(violations)}")


if __name__ == "__main__":
    main()
