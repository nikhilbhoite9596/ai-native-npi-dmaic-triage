"""Stage 8 — Engineering Investigation Intelligence (investigation.v1.0.0).

Synthesizes Production, SPC, Metrology (AIAG MSA Gage R&R), Deterministic Physics,
Materials, Evidence Graph, and Governance layers into a single auditable, fail-closed
`EngineeringInvestigationReport` with strict epistemic separation across five
non-overlapping categories:

1. `confirmed_engineering_facts`  — Grounded in verified evidence artifacts.
2. `statistical_observations`     — Deterministic SPC & MSA metrics with active policy flags.
3. `calculated_predictions`       — Deterministic physics outputs from APPROVED_MODEL_REGISTRY.
4. `unverified_hypotheses`        — Explicitly labeled UNVERIFIED_HYPOTHESIS with falsification tests.
5. `recommended_investigations`   — Advisory-only diagnostic actions (strict PLC/BMS write airgap).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.evidence_graph import build_engineering_evidence_graph
from engineering.commissioning import (
    CommissioningPacket,
    EvidenceArtifact,
    evaluate_commissioning_packet,
)
from engineering.metrology_uncertainty import GageRRResult
from engineering.spc import SPCPolicyProfile, evaluate_spc_batch
from orchestration.claim_validator import is_approved_model_provenance

INVESTIGATION_SCHEMA_VERSION = "investigation_report.v1"
INVESTIGATION_MODULE_VERSION = "investigation.v1.0.0"

_PLC_WRITE_RE = re.compile(
    r"\b(write\s+to\s+plc|modify\s+plc|override\s+interlock|bypass\s+safety|"
    r"auto[- ]?adjust\s+press|command\s+bms|direct\s+plc\s+write)\b",
    re.IGNORECASE,
)
_HYPOTHESIS_LEAK_RE = re.compile(
    r"\b(probably|might\s+be|likely\s+caused|suspected|hypothesi[sz]e|guess)\b",
    re.IGNORECASE,
)
_VALID_LIKELIHOOD_BANDS = ("HIGH", "MEDIUM", "LOW")


@dataclass(frozen=True)
class MaterialContext:
    """Material lot and geometry context for root-cause engineering investigations."""

    grade: str
    nominal_thickness_mm: float
    measured_thickness_mm: Optional[float] = None
    uts_mpa: Optional[float] = None
    coil_batch_id: Optional[str] = None
    coating: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.grade or not self.grade.strip():
            raise ValueError("MaterialContext.grade must be non-empty.")
        if (
            isinstance(self.nominal_thickness_mm, bool)
            or not isinstance(self.nominal_thickness_mm, (int, float))
            or not math.isfinite(self.nominal_thickness_mm)
            or self.nominal_thickness_mm <= 0.0
        ):
            raise ValueError("MaterialContext.nominal_thickness_mm must be a finite positive number.")
        if self.measured_thickness_mm is not None:
            if (
                isinstance(self.measured_thickness_mm, bool)
                or not isinstance(self.measured_thickness_mm, (int, float))
                or not math.isfinite(self.measured_thickness_mm)
                or self.measured_thickness_mm <= 0.0
            ):
                raise ValueError("MaterialContext.measured_thickness_mm must be a finite positive number.")

    @property
    def thickness_deviation_pct(self) -> Optional[float]:
        if self.measured_thickness_mm is None:
            return None
        return round(((self.measured_thickness_mm - self.nominal_thickness_mm) / self.nominal_thickness_mm) * 100.0, 3)


@dataclass(frozen=True)
class ConfirmedFact:
    """Epistemic Category 1: Verified engineering fact anchored to evidence_refs."""

    fact_id: str
    layer: str  # "production" | "materials" | "evidence" | "governance"
    statement: str
    evidence_refs: Tuple[str, ...]
    source_authenticated: bool

    def __post_init__(self) -> None:
        if not self.evidence_refs:
            raise ValueError(f"ConfirmedFact '{self.fact_id}' must carry at least one evidence_ref.")
        if _HYPOTHESIS_LEAK_RE.search(self.statement):
            raise ValueError(
                f"ConfirmedFact '{self.fact_id}' contains speculative language; move to unverified_hypotheses."
            )


@dataclass(frozen=True)
class StatisticalObservation:
    """Epistemic Category 2: Deterministic SPC or MSA statistical observation."""

    observation_id: str
    layer: str  # "spc" | "metrology"
    metric_name: str
    metric_value: Any
    unit: str
    interpretation: str
    policy_profile_id: str
    evidence_refs: Tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.evidence_refs:
            raise ValueError(f"StatisticalObservation '{self.observation_id}' requires evidence_refs.")


@dataclass(frozen=True)
class CalculatedPrediction:
    """Epistemic Category 3: Deterministic physics calculation from an approved model."""

    prediction_id: str
    layer: str  # "physics" | "materials"
    parameter: str
    value: float
    unit: str
    calculation_source: str
    calculation_version: str
    summary: str
    evidence_refs: Tuple[str, ...]

    def __post_init__(self) -> None:
        if isinstance(self.value, bool) or not isinstance(self.value, (int, float)) or not math.isfinite(self.value):
            raise ValueError(f"CalculatedPrediction '{self.prediction_id}' value must be finite numeric.")
        if not is_approved_model_provenance(self.calculation_source, self.calculation_version):
            raise ValueError(
                f"CalculatedPrediction '{self.prediction_id}' uses unapproved model provenance "
                f"({self.calculation_source}@{self.calculation_version})."
            )
        if not self.evidence_refs:
            raise ValueError(f"CalculatedPrediction '{self.prediction_id}' requires evidence_refs.")


@dataclass(frozen=True)
class UnverifiedHypothesis:
    """Epistemic Category 4: Candidate root-cause hypothesis requiring field verification."""

    hypothesis_id: str
    title: str
    mechanism: str
    supporting_observation_ids: Tuple[str, ...]
    falsification_test: str
    likelihood_band: str  # "HIGH" | "MEDIUM" | "LOW"
    status: str = "UNVERIFIED_HYPOTHESIS"
    requires_field_verification: bool = True

    def __post_init__(self) -> None:
        if self.status != "UNVERIFIED_HYPOTHESIS":
            raise ValueError("UnverifiedHypothesis.status must remain 'UNVERIFIED_HYPOTHESIS'.")
        if not self.requires_field_verification:
            raise ValueError("UnverifiedHypothesis.requires_field_verification must remain True.")
        if self.likelihood_band not in _VALID_LIKELIHOOD_BANDS:
            raise ValueError(f"Invalid likelihood_band '{self.likelihood_band}'. Valid: {_VALID_LIKELIHOOD_BANDS}.")
        if not self.falsification_test or not self.falsification_test.strip():
            raise ValueError(f"UnverifiedHypothesis '{self.hypothesis_id}' must define a falsification_test.")


@dataclass(frozen=True)
class RecommendedInvestigation:
    """Epistemic Category 5: Ranked advisory-only diagnostic or containment check."""

    step_id: str
    priority: int
    owner_role: str
    diagnostic_action: str
    target_hypothesis_ids: Tuple[str, ...]
    advisory_only: bool = True

    def __post_init__(self) -> None:
        if not self.advisory_only:
            raise ValueError("RecommendedInvestigation.advisory_only must remain True.")
        if self.priority < 1:
            raise ValueError("RecommendedInvestigation.priority must be >= 1.")
        if _PLC_WRITE_RE.search(self.diagnostic_action):
            raise ValueError(
                f"RecommendedInvestigation '{self.step_id}' violates PLC/BMS airgap: '{self.diagnostic_action}'."
            )


@dataclass(frozen=True)
class EngineeringInvestigationReport:
    """Complete, auditable Stage 8 Engineering Investigation Intelligence report."""

    schema_version: str
    module_version: str
    investigation_id: str
    symptom_summary: str
    line_id: str
    part_number: str
    gate_status: str
    measurement_system_confounded: bool
    evidence_graph_digest_sha256: str
    commissioning_audit_digest_sha256: str
    confirmed_engineering_facts: Tuple[ConfirmedFact, ...]
    statistical_observations: Tuple[StatisticalObservation, ...]
    calculated_predictions: Tuple[CalculatedPrediction, ...]
    unverified_hypotheses: Tuple[UnverifiedHypothesis, ...]
    recommended_investigations: Tuple[RecommendedInvestigation, ...]
    audit_digest_sha256: str
    advisory_only: bool = True

    def __post_init__(self) -> None:
        if not self.advisory_only:
            raise ValueError("EngineeringInvestigationReport.advisory_only must remain True.")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _compute_report_digest(payload: Dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def run_engineering_investigation(
    *,
    investigation_id: str,
    symptom_summary: str,
    packet: CommissioningPacket,
    gage_rr_result: Optional[GageRRResult] = None,
    physics_result: Optional[Any] = None,
    physics_source: Optional[str] = None,
    physics_version: Optional[str] = None,
    material: Optional[MaterialContext] = None,
    source_verifier: Optional[Callable[[EvidenceArtifact], bool]] = None,
) -> EngineeringInvestigationReport:
    """Executes a 7-layer deterministic engineering investigation with strict epistemic separation."""
    if not investigation_id or not investigation_id.strip():
        raise ValueError("investigation_id must be non-empty.")
    if not symptom_summary or not symptom_summary.strip():
        raise ValueError("symptom_summary must be non-empty.")

    # Layer 1 & 6: Commissioning evaluation + Evidence Graph
    register = evaluate_commissioning_packet(packet, source_verifier=source_verifier)
    graph = build_engineering_evidence_graph(packet, register)

    # Layer 2 & 3: SPC coupled with Gage R&R (when provided)
    active_policy = packet.policy or SPCPolicyProfile()
    spc_coupled = None
    if packet.batch_csv and str(packet.batch_csv).strip():
        try:
            spc_coupled = evaluate_spc_batch(
                packet.batch_csv,
                packet.spec,
                policy=active_policy,
                gage_rr_result=gage_rr_result,
            )
        except (TypeError, ValueError):
            spc_coupled = None

    facts: List[ConfirmedFact] = []
    observations: List[StatisticalObservation] = []
    predictions: List[CalculatedPrediction] = []
    hypotheses: List[UnverifiedHypothesis] = []
    recommendations: List[RecommendedInvestigation] = []

    # --- Bucket 1: Confirmed Engineering Facts ---
    for idx, art in enumerate(packet.artifacts, start=1):
        state = register.artifact_verification_states.get(art.artifact_id, "UNKNOWN")
        is_auth = bool((register.artifact_source_authenticated or {}).get(art.artifact_id, False))
        facts.append(
            ConfirmedFact(
                fact_id=f"FACT-{idx:03d}",
                layer="evidence",
                statement=(
                    f"Artifact {art.artifact_id} ({art.artifact_type}) from {art.source_system} "
                    f"recorded verification state {state}."
                ),
                evidence_refs=(art.artifact_id,),
                source_authenticated=is_auth,
            )
        )

    if material is not None:
        dev_str = (
            f", measured {material.measured_thickness_mm:.3f} mm ({material.thickness_deviation_pct:+.2f}%)"
            if material.measured_thickness_mm is not None
            else ""
        )
        facts.append(
            ConfirmedFact(
                fact_id=f"FACT-{len(facts) + 1:03d}",
                layer="materials",
                statement=(
                    f"Material grade {material.grade}, nominal thickness {material.nominal_thickness_mm:.3f} mm"
                    f"{dev_str}"
                    + (f", UTS {material.uts_mpa:.1f} MPa" if material.uts_mpa is not None else "")
                    + (f", coil batch {material.coil_batch_id}" if material.coil_batch_id else "")
                    + "."
                ),
                evidence_refs=(material.coil_batch_id or f"run:{packet.source_run_id}",),
                source_authenticated=False,
            )
        )

    # --- Bucket 2: Statistical Observations (SPC + Metrology) ---
    msa_confounded = False
    if gage_rr_result is not None:
        msa_confounded = gage_rr_result.gate_status == "CRITICAL_BLOCK"
        observations.append(
            StatisticalObservation(
                observation_id=f"OBS-{len(observations) + 1:03d}",
                layer="metrology",
                metric_name="pct_grr_tolerance",
                metric_value=gage_rr_result.pct_grr_tolerance,
                unit="%",
                interpretation=(
                    f"Gage R&R gate={gage_rr_result.gate_status} (basis={gage_rr_result.acceptance_basis}, "
                    f"%Tol={gage_rr_result.pct_grr_tolerance:.2f}%, %SV={gage_rr_result.pct_grr_study_variation:.2f}%, "
                    f"ndc={gage_rr_result.ndc})."
                ),
                policy_profile_id=gage_rr_result.module_version,
                evidence_refs=(f"msa:{gage_rr_result.parameter_name}",),
            )
        )

    if spc_coupled is not None:
        observations.append(
            StatisticalObservation(
                observation_id=f"OBS-{len(observations) + 1:03d}",
                layer="spc",
                metric_name="capability_classification",
                metric_value=spc_coupled.capability_summary.capability_classification,
                unit="category",
                interpretation=(
                    f"SPC gate={spc_coupled.gate_status}, is_stable={spc_coupled.is_stable}, "
                    f"Cpk={spc_coupled.capability_summary.cpk}, Ppk={spc_coupled.capability_summary.ppk}, "
                    f"nelson_violations={len(spc_coupled.nelson_violations)}, "
                    f"mr_violations={len(spc_coupled.moving_range_violations)}."
                ),
                policy_profile_id=spc_coupled.policy_profile_id,
                evidence_refs=(f"run:{packet.source_run_id}",),
            )
        )
        if spc_coupled.distributional_diagnostics is not None:
            dd = spc_coupled.distributional_diagnostics
            observations.append(
                StatisticalObservation(
                    observation_id=f"OBS-{len(observations) + 1:03d}",
                    layer="spc",
                    metric_name="lag1_autocorrelation",
                    metric_value=dd.lag1_autocorrelation_r1,
                    unit="ratio",
                    interpretation=(
                        f"Lag-1 autocorrelation r1={dd.lag1_autocorrelation_r1} "
                        f"(flag_negative_autocorrelation={active_policy.flag_negative_autocorrelation}, "
                        f"zero_mr_fraction={dd.zero_mr_fraction})."
                    ),
                    policy_profile_id=spc_coupled.policy_profile_id,
                    evidence_refs=(f"run:{packet.source_run_id}",),
                )
            )

    # --- Bucket 3: Calculated Predictions (Deterministic Physics) ---
    physics_flags: List[str] = []
    if physics_result is not None and physics_source and physics_version:
        # Support BlankingResult/TandemResult/TransferResult/HotStampingResult (.metrics dict) or dict-like results
        metrics_map = getattr(physics_result, "metrics", None)
        if isinstance(metrics_map, dict):
            metric_specs = (
                ("clearance_per_side_pct", "%", "Calculated die clearance per side is {val:.2f}% of sheet thickness."),
                ("shear_force_kn", "kN", "Calculated blanking shear force is {val:.2f} kN."),
                ("burr_pct_of_thickness", "%", "Calculated burr height is {val:.2f}% of sheet thickness."),
                ("design_press_force_kn", "kN", "Calculated design press force is {val:.2f} kN."),
            )
            for m_key, m_unit, m_tpl in metric_specs:
                m_val = metrics_map.get(m_key)
                if isinstance(m_val, (int, float)) and not isinstance(m_val, bool) and math.isfinite(m_val):
                    predictions.append(
                        CalculatedPrediction(
                            prediction_id=f"PRED-{len(predictions) + 1:03d}",
                            layer="physics",
                            parameter=m_key,
                            value=float(m_val),
                            unit=m_unit,
                            calculation_source=physics_source,
                            calculation_version=physics_version,
                            summary=m_tpl.format(val=float(m_val)),
                            evidence_refs=(f"run:{packet.source_run_id}",),
                        )
                    )
            for f in getattr(physics_result, "findings", ()):
                code = f.code if hasattr(f, "code") else str(f)
                physics_flags.append(code)
        elif isinstance(physics_result, dict):
            for k, v in sorted(physics_result.items()):
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                    predictions.append(
                        CalculatedPrediction(
                            prediction_id=f"PRED-{len(predictions) + 1:03d}",
                            layer="physics",
                            parameter=str(k),
                            value=float(v),
                            unit="unit",
                            calculation_source=physics_source,
                            calculation_version=physics_version,
                            summary=f"Deterministic physics output {k}={v}.",
                            evidence_refs=(f"run:{packet.source_run_id}",),
                        )
                    )

    # --- Bucket 4 & 5: Unverified Hypotheses & Ranked Advisory Investigations ---
    obs_ids = tuple(o.observation_id for o in observations)
    if msa_confounded:
        hypotheses.append(
            UnverifiedHypothesis(
                hypothesis_id="HYP-001",
                title="Measurement system error confounding apparent process drift",
                mechanism=(
                    "Gage R&R failed (>30% tolerance); observed variation or trend in part measurements "
                    "may reflect gauge repeatability/reproducibility noise rather than die wear."
                ),
                supporting_observation_ids=obs_ids[:1] or ("OBS-001",),
                falsification_test="Re-measure 10 retained parts on a calibrated CMM (<10% GRR) and compare against line gauge.",
                likelihood_band="HIGH",
            )
        )
        recommendations.append(
            RecommendedInvestigation(
                step_id="INV-001",
                priority=1,
                owner_role="Metrology & Calibration Engineer",
                diagnostic_action=(
                    "Quarantine line gauge, verify fixture repeatability, and re-measure retained sample parts on CMM "
                    "before authorizing any die/tooling teardown."
                ),
                target_hypothesis_ids=("HYP-001",),
            )
        )

    if any("clearance" in c or "burr" in c for c in physics_flags) or (
        spc_coupled is not None and not spc_coupled.is_stable
    ):
        hid = f"HYP-{len(hypotheses) + 1:03d}"
        hypotheses.append(
            UnverifiedHypothesis(
                hypothesis_id=hid,
                title="Progressive punch/die cutting-edge wear or excessive die clearance",
                mechanism=(
                    "Cutting-edge rounding or over-clearance increases rollover and tensile fracture zone, "
                    "producing rising burr height across consecutive strokes."
                ),
                supporting_observation_ids=obs_ids or (f"run:{packet.source_run_id}",),
                falsification_test=(
                    "Measure punch-to-die clearance with feeler/lead-wire check around perimeter and inspect "
                    "cutting edge radius under toolmaker microscope."
                ),
                likelihood_band="MEDIUM" if msa_confounded else "HIGH",
            )
        )
        recommendations.append(
            RecommendedInvestigation(
                step_id=f"INV-{len(recommendations) + 1:03d}",
                priority=len(recommendations) + 1,
                owner_role="Tool & Die Engineer",
                diagnostic_action=(
                    "Inspect blanking punch and die button cutting edges, verify perimeter clearance against "
                    "sheet thickness spec, and check stripper pad alignment."
                ),
                target_hypothesis_ids=(hid,),
            )
        )

    if material is not None and material.thickness_deviation_pct is not None and abs(material.thickness_deviation_pct) >= 2.0:
        hid = f"HYP-{len(hypotheses) + 1:03d}"
        hypotheses.append(
            UnverifiedHypothesis(
                hypothesis_id=hid,
                title="Incoming coil thickness or tensile-strength variation shifting effective clearance ratio",
                mechanism=(
                    f"Measured thickness deviates {material.thickness_deviation_pct:+.2f}% from nominal "
                    f"{material.nominal_thickness_mm:.3f} mm on {material.grade}, altering effective clearance %."
                ),
                supporting_observation_ids=obs_ids or (f"run:{packet.source_run_id}",),
                falsification_test=(
                    "Compare burr height on blanks from a certified nominal-thickness reference coil on the same die."
                ),
                likelihood_band="MEDIUM",
            )
        )
        recommendations.append(
            RecommendedInvestigation(
                step_id=f"INV-{len(recommendations) + 1:03d}",
                priority=len(recommendations) + 1,
                owner_role="Metallurgical & Material Engineer",
                diagnostic_action=(
                    "Verify mill test certificate (thickness, UTS, elongation) for current coil lot and run "
                    "controlled comparison trial with nominal reference coil."
                ),
                target_hypothesis_ids=(hid,),
            )
        )

    # Determine overall investigation gate status (CRITICAL_BLOCK always dominates)
    gate_status = register.gate_status
    if msa_confounded or (spc_coupled is not None and spc_coupled.gate_status == "CRITICAL_BLOCK"):
        gate_status = "CRITICAL_BLOCK"
    elif gate_status == "PASS" and spc_coupled is not None and spc_coupled.gate_status == "REVIEW_REQUIRED":
        gate_status = "REVIEW_REQUIRED"

    digest_payload = {
        "schema_version": INVESTIGATION_SCHEMA_VERSION,
        "module_version": INVESTIGATION_MODULE_VERSION,
        "investigation_id": investigation_id.strip(),
        "line_id": packet.line_id,
        "part_number": packet.part_number,
        "gate_status": gate_status,
        "measurement_system_confounded": msa_confounded,
        "evidence_graph_digest_sha256": graph.graph_digest_sha256,
        "commissioning_audit_digest_sha256": register.audit_digest_sha256,
        "confirmed_engineering_facts": [asdict(f) for f in facts],
        "statistical_observations": [asdict(o) for o in observations],
        "calculated_predictions": [asdict(p) for p in predictions],
        "unverified_hypotheses": [asdict(h) for h in hypotheses],
        "recommended_investigations": [asdict(r) for r in recommendations],
    }
    audit_digest = _compute_report_digest(digest_payload)

    return EngineeringInvestigationReport(
        schema_version=INVESTIGATION_SCHEMA_VERSION,
        module_version=INVESTIGATION_MODULE_VERSION,
        investigation_id=investigation_id.strip(),
        symptom_summary=symptom_summary.strip(),
        line_id=packet.line_id,
        part_number=packet.part_number,
        gate_status=gate_status,
        measurement_system_confounded=msa_confounded,
        evidence_graph_digest_sha256=graph.graph_digest_sha256,
        commissioning_audit_digest_sha256=register.audit_digest_sha256,
        confirmed_engineering_facts=tuple(facts),
        statistical_observations=tuple(observations),
        calculated_predictions=tuple(predictions),
        unverified_hypotheses=tuple(hypotheses),
        recommended_investigations=tuple(recommendations),
        audit_digest_sha256=audit_digest,
        advisory_only=True,
    )


def validate_investigation_epistemic_integrity(report: EngineeringInvestigationReport) -> Tuple[str, ...]:
    """Independent deterministic auditor verifying epistemic boundaries and canonical SHA-256 digest."""
    violations: List[str] = []

    if not report.advisory_only:
        violations.append("Report advisory_only flag must be True.")

    for f in report.confirmed_engineering_facts:
        if not f.evidence_refs:
            violations.append(f"ConfirmedFact {f.fact_id} missing evidence_refs.")
        if _HYPOTHESIS_LEAK_RE.search(f.statement):
            violations.append(f"ConfirmedFact {f.fact_id} contains unverified hypothesis wording.")

    for p in report.calculated_predictions:
        if not is_approved_model_provenance(p.calculation_source, p.calculation_version):
            violations.append(
                f"CalculatedPrediction {p.prediction_id} uses unapproved provenance "
                f"{p.calculation_source}@{p.calculation_version}."
            )

    for h in report.unverified_hypotheses:
        if h.status != "UNVERIFIED_HYPOTHESIS" or not h.requires_field_verification:
            violations.append(f"UnverifiedHypothesis {h.hypothesis_id} weakened verification status.")

    for r in report.recommended_investigations:
        if not r.advisory_only or _PLC_WRITE_RE.search(r.diagnostic_action):
            violations.append(f"RecommendedInvestigation {r.step_id} breaches advisory-only / PLC airgap.")

    expected_payload = {
        "schema_version": report.schema_version,
        "module_version": report.module_version,
        "investigation_id": report.investigation_id,
        "line_id": report.line_id,
        "part_number": report.part_number,
        "gate_status": report.gate_status,
        "measurement_system_confounded": report.measurement_system_confounded,
        "evidence_graph_digest_sha256": report.evidence_graph_digest_sha256,
        "commissioning_audit_digest_sha256": report.commissioning_audit_digest_sha256,
        "confirmed_engineering_facts": [asdict(f) for f in report.confirmed_engineering_facts],
        "statistical_observations": [asdict(o) for o in report.statistical_observations],
        "calculated_predictions": [asdict(p) for p in report.calculated_predictions],
        "unverified_hypotheses": [asdict(h) for h in report.unverified_hypotheses],
        "recommended_investigations": [asdict(r) for r in report.recommended_investigations],
    }
    expected_digest = _compute_report_digest(expected_payload)
    if report.audit_digest_sha256 != expected_digest:
        violations.append(
            f"Report audit_digest_sha256 mismatch (expected {expected_digest}, got {report.audit_digest_sha256})."
        )

    return tuple(violations)
