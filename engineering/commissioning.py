"""Deterministic Commissioning Evidence Validation, Action Register, and Human Gate Sign-Off.

Authoritative Phase A commissioning engine designed as the frozen typed interface for
Phase B multi-agent orchestration (Orchestrator, Specialist Agents, Critic, Governance).

Formalized 3-state commissioning gate:
  - PASS: Required evidence is present, valid, calibrated, non-conflicting, and all gates pass.
  - REVIEW_REQUIRED: Evidence exists and is valid, but requires investigation or human review.
  - CRITICAL_BLOCK: Required evidence is missing, invalid, stale, conflicting, or a critical gate fails.

Hard governance invariants:
  - No AI agent or human sign-off helper may silently override a CRITICAL_BLOCK.
  - Every ActionRegisterItem is traceable to actual evidence records (`evidence_refs`).
  - `advisory_only=True` is mandatory on the register and all action items.
  - Human sign-off is an explicit state transition requiring an authorized role and
    recording approver identity, role, ISO timestamp, decision, and evidence references.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from engineering.spc import SPCBatchResult, SPCPolicyProfile, SpecLimits, default_spc_policy, evaluate_spc_batch

ACTION_REGISTER_SCHEMA_VERSION = "action_register.v1"
COMMISSIONING_MODULE_VERSION = "commissioning.v1.3.0"

VALID_GATE_STATES: Tuple[str, ...] = ("PASS", "REVIEW_REQUIRED", "CRITICAL_BLOCK")
AUTHORIZED_SIGNOFF_ROLES: Tuple[str, ...] = (
    "Stamping Engineering Manager",
    "Quality Engineering Manager",
    "NPI Launch Director",
    "Lead Tool & Die Engineer",
)
REQUIRED_EVIDENCE_TYPES: Tuple[str, ...] = (
    "spec_sheet",
    "calibration_record",
    "batch_telemetry_csv",
)

_GATE_ORDER: Dict[str, int] = {
    "PASS": 0,
    "REVIEW_REQUIRED": 1,
    "CRITICAL_BLOCK": 2,
}


def _escalate_gate(current: str, incoming: str) -> str:
    return incoming if _GATE_ORDER[incoming] > _GATE_ORDER[current] else current


def _parse_utc(ts: str, field_name: str) -> datetime:
    if not isinstance(ts, str) or not ts.strip():
        raise ValueError(f"{field_name} must be a non-empty ISO-8601 timestamp.")
    raw = ts.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class EvidenceArtifact:
    """Single traceable and optionally authenticated commissioning evidence artifact."""

    artifact_id: str
    artifact_type: str  # e.g., "spec_sheet", "calibration_record", "batch_telemetry_csv", "die_buyoff_checklist"
    recorded_at: str
    source_system: str
    metadata: Dict[str, Any]
    source_record_id: Optional[str] = None
    revision: Optional[str] = None
    content_sha256: Optional[str] = None
    applicable_equipment_id: Optional[str] = None
    applicable_part_number: Optional[str] = None
    raw_content: Optional[str] = None


@dataclass(frozen=True)
class CommissioningPacket:
    """Structured commissioning evidence bundle evaluated deterministically."""

    source_run_id: str
    line_id: str
    part_number: str
    evaluated_at: str
    spec: SpecLimits
    batch_csv: Optional[str]
    artifacts: Tuple[EvidenceArtifact, ...]
    policy: SPCPolicyProfile = default_spc_policy()
    max_calibration_age_days: int = 180
    require_evidence_authenticity: bool = False
    require_raw_content_verification: bool = False


@dataclass(frozen=True)
class ActionRegisterItem:
    """Single traceable action item inside the frozen Phase B Action Register contract."""

    action_id: str
    finding_code: str
    finding_status: str  # "REVIEW_REQUIRED" | "CRITICAL_BLOCK"
    severity: str
    owner_role: str
    containment_action: str
    evidence_refs: Tuple[str, ...]
    advisory_only: bool = True

    def __post_init__(self) -> None:
        if not self.advisory_only:
            raise ValueError("ActionRegisterItem.advisory_only must remain True.")
        if not self.evidence_refs:
            raise ValueError(f"ActionRegisterItem '{self.action_id}' must reference at least one evidence record.")


@dataclass(frozen=True)
class HumanSignOffRecord:
    """Explicit, auditable human gate sign-off state transition."""

    approver_id: str
    approver_role: str
    timestamp: str
    decision: str  # "APPROVED" | "REJECTED" | "CONDITIONAL_HOLD"
    evidence_refs: Tuple[str, ...]
    notes: str = ""
    register_digest_at_signoff: str = ""
    requested_by_id: str = ""


@dataclass(frozen=True)
class EngineeringActionRegister:
    """Versioned Phase B handoff contract for commissioning triage & human sign-off."""

    schema_version: str
    module_version: str
    source_run_id: str
    line_id: str
    part_number: str
    created_at: str
    policy_profile_id: str
    gate_status: str  # "PASS" | "REVIEW_REQUIRED" | "CRITICAL_BLOCK"
    audit_digest_sha256: str
    spc_summary: Optional[Dict[str, Any]]
    actions: Tuple[ActionRegisterItem, ...]
    human_signoff: Optional[HumanSignOffRecord]
    advisory_only: bool = True
    signoff_history: Tuple[HumanSignOffRecord, ...] = ()
    verified_artifact_ids: Tuple[str, ...] = ()
    artifact_verification_states: Dict[str, str] = None  # type: ignore[assignment]
    artifact_source_authenticated: Dict[str, bool] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if not self.advisory_only:
            raise ValueError("EngineeringActionRegister.advisory_only must remain True.")
        if self.gate_status not in VALID_GATE_STATES:
            raise ValueError(f"Invalid gate_status '{self.gate_status}'.")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _owner_for_finding(code: str) -> Tuple[str, str]:
    mapping = {
        "commissioning_missing_required_evidence": (
            "NPI Launch Engineer",
            "Supply missing required commissioning artifact(s) and re-run deterministic gate evaluation.",
        ),
        "commissioning_stale_calibration": (
            "Metrology & Calibration Engineer",
            "Recalibrate measurement gauge / sensor and attach current calibration certificate before buyoff.",
        ),
        "commissioning_conflicting_evidence": (
            "Quality Engineering Manager",
            "Reconcile conflicting specification or calibration artifacts; quarantine affected batch until resolved.",
        ),
        "spc_csv_validation_error": (
            "Controls & SCADA Engineer",
            "Fix malformed CSV schema, duplicate headers, unit mismatch, or timestamp ordering in historian export.",
        ),
        "spc_zero_variance_sensor_suspect": (
            "Controls & SCADA Engineer",
            "Inspect sensor wiring, PLC historian sampling, and gauge resolution; verify live signal variance.",
        ),
        "spc_out_of_specification": (
            "Tool & Die Engineer",
            "Initiate immediate stop-ship containment; quarantine out-of-spec parts and adjust tooling/process.",
        ),
        "spc_process_unstable_nelson_violations": (
            "Process Engineer",
            "Investigate special-cause drift flagged by Nelson rules before running capability buyoff.",
        ),
        "spc_cpk_below_critical_floor": (
            "Tool & Die Engineer",
            "Hold release; perform root-cause centering and variance reduction before re-sampling.",
        ),
        "spc_cpk_below_pass_target": (
            "Process Engineer",
            "Open engineering review and 8D improvement action to bring Cpk above target threshold.",
        ),
        "spc_insufficient_control_sample": (
            "Quality Engineer",
            "Collect additional sequential run observations to meet minimum I-MR control sample size.",
        ),
        "spc_underpowered_capability_sample": (
            "Quality Engineer",
            "Collect at least 25 sequential in-control observations before formal capability sign-off.",
        ),
        "commissioning_evidence_integrity_mismatch": (
            "Quality Engineering Manager",
            "Quarantine tampered or mismatched evidence payload and verify SHA-256 content digest against source system.",
        ),
        "commissioning_evidence_scope_mismatch": (
            "Quality Engineering Manager",
            "Replace mismatched evidence artifact with one bound to the exact line/equipment and part number.",
        ),
        "commissioning_source_authentication_failed": (
            "Quality Engineering Manager",
            "Independent trusted source verification failed; quarantine artifact and verify origin with issuing system.",
        ),
        "commissioning_missing_raw_content_for_verification": (
            "NPI Launch Engineer",
            "Attach raw evidence payload so SHA-256 content integrity can be independently computed and verified.",
        ),
        "commissioning_unauthenticated_evidence": (
            "NPI Launch Engineer",
            "Attach authenticated evidence metadata (content_sha256, revision, equipment/part binding) before buyoff.",
        ),
        "commissioning_future_dated_calibration": (
            "Metrology & Calibration Engineer",
            "Correct invalid future-dated calibration timestamp and verify authentic gauge certificate before buyoff.",
        ),
        "spc_moving_range_out_of_control": (
            "Process Engineer",
            "Investigate short-term variation spike exceeding Moving Range UCL before running capability buyoff.",
        ),
        "spc_ppk_below_pass_target": (
            "Process Engineer",
            "Investigate overall run-to-run variation and centering to bring Ppk above target threshold.",
        ),
        "spc_non_normal_distribution_warning": (
            "Quality Engineer",
            "Verify distribution shape and apply non-normal capability transform or percentile method before sign-off.",
        ),
        "spc_positive_autocorrelation_warning": (
            "Process Engineer",
            "Investigate serial drift or thermal/tooling persistence causing positive lag-1 autocorrelation.",
        ),
        "spc_coarse_gauge_resolution_warning": (
            "Metrology & Calibration Engineer",
            "Verify measurement-system resolution and gauge discrimination ratio (excessive zero moving ranges).",
        ),
    }
    return mapping.get(
        code,
        ("Process Engineer", "Review deterministic finding and document verified corrective action."),
    )


def evaluate_commissioning_packet(
    packet: CommissioningPacket,
    *,
    source_verifier: Optional[Callable[[EvidenceArtifact], bool]] = None,
) -> EngineeringActionRegister:
    """Evaluates a CommissioningPacket deterministically with fail-closed evidence validation."""
    eval_dt = _parse_utc(packet.evaluated_at, "packet.evaluated_at")
    active_policy = packet.policy if packet.policy is not None else SPCPolicyProfile()
    gate_status = "PASS"
    actions: List[ActionRegisterItem] = []

    def _add_action(code: str, status: str, refs: Sequence[str], detail: str) -> None:
        nonlocal gate_status
        gate_status = _escalate_gate(gate_status, status)
        owner, base_action = _owner_for_finding(code)
        action_id = f"ACT-{len(actions) + 1:03d}"
        safe_refs = tuple(refs) if refs else (f"run:{packet.source_run_id}",)
        actions.append(
            ActionRegisterItem(
                action_id=action_id,
                finding_code=code,
                finding_status=status,
                severity=status,
                owner_role=owner,
                containment_action=f"{base_action} ({detail})",
                evidence_refs=safe_refs,
                advisory_only=True,
            )
        )

    # 1. Required evidence completeness check (fail-closed)
    by_type: Dict[str, List[EvidenceArtifact]] = {}
    for art in packet.artifacts:
        by_type.setdefault(art.artifact_type, []).append(art)

    missing_types = [t for t in REQUIRED_EVIDENCE_TYPES if t not in by_type]
    if packet.batch_csv is None or not str(packet.batch_csv).strip():
        if "batch_telemetry_csv" not in missing_types:
            missing_types.append("batch_telemetry_csv")
    if missing_types:
        _add_action(
            "commissioning_missing_required_evidence",
            "CRITICAL_BLOCK",
            [f"missing:{m}" for m in missing_types],
            f"Missing required evidence artifact(s): {', '.join(sorted(missing_types))}",
        )

    # 2. Calibration freshness check (fail-closed on stale or expired calibration)
    for cal in by_type.get("calibration_record", []):
        cal_dt = _parse_utc(cal.recorded_at, f"artifact[{cal.artifact_id}].recorded_at")
        if cal_dt > eval_dt:
            _add_action(
                "commissioning_future_dated_calibration",
                "CRITICAL_BLOCK",
                [cal.artifact_id],
                f"Calibration '{cal.artifact_id}' recorded_at ({cal.recorded_at}) is in the future relative to evaluated_at ({packet.evaluated_at})",
            )
            continue
        age_days = (eval_dt - cal_dt).days
        expires_at = cal.metadata.get("expires_at")
        expired = False
        if expires_at is not None:
            exp_dt = _parse_utc(str(expires_at), f"artifact[{cal.artifact_id}].metadata.expires_at")
            if eval_dt > exp_dt:
                expired = True
        if expired or age_days > packet.max_calibration_age_days:
            _add_action(
                "commissioning_stale_calibration",
                "CRITICAL_BLOCK",
                [cal.artifact_id],
                f"Calibration '{cal.artifact_id}' is stale/expired (age={age_days}d, max={packet.max_calibration_age_days}d)",
            )

    # 3. Conflicting evidence check (e.g., two spec_sheet artifacts disagreeing on USL/LSL/unit, or conflicting statuses)
    spec_arts = by_type.get("spec_sheet", [])
    if len(spec_arts) > 1:
        signatures = {
            (a.metadata.get("usl"), a.metadata.get("lsl"), a.metadata.get("unit"))
            for a in spec_arts
        }
        if len(signatures) > 1:
            _add_action(
                "commissioning_conflicting_evidence",
                "CRITICAL_BLOCK",
                [a.artifact_id for a in spec_arts],
                "Multiple spec_sheet artifacts disagree on USL/LSL/unit limits",
            )
    for a in spec_arts:
        art_unit = a.metadata.get("unit")
        art_usl = a.metadata.get("usl")
        art_lsl = a.metadata.get("lsl")
        if (
            (art_unit is not None and art_unit != packet.spec.unit)
            or (art_usl is not None and art_usl != packet.spec.usl)
            or (art_lsl is not None and art_lsl != packet.spec.lsl)
        ):
            _add_action(
                "commissioning_conflicting_evidence",
                "CRITICAL_BLOCK",
                [a.artifact_id],
                f"spec_sheet '{a.artifact_id}' conflicts with packet SpecLimits",
            )

    # 4. Deterministic SPC batch evaluation (if CSV provided)
    spc_result: Optional[SPCBatchResult] = None
    spc_summary_dict: Optional[Dict[str, Any]] = None
    if packet.batch_csv is not None and str(packet.batch_csv).strip():
        try:
            spc_result = evaluate_spc_batch(packet.batch_csv, packet.spec, policy=active_policy)
            spc_summary_dict = {
                "module_version": spc_result.module_version,
                "policy_profile_id": spc_result.policy_profile_id,
                "policy_flags": {
                    "evaluate_mr_chart": active_policy.evaluate_mr_chart,
                    "enforce_distributional_checks": active_policy.enforce_distributional_checks,
                    "flag_negative_autocorrelation": active_policy.flag_negative_autocorrelation,
                    "require_monotonic_timestamps": active_policy.require_monotonic_timestamps,
                    "enabled_nelson_rules": list(active_policy.enabled_nelson_rules),
                },
                "parameter_name": spc_result.parameter_name,
                "unit": spc_result.unit,
                "spec_limits": {"lsl": packet.spec.lsl, "usl": packet.spec.usl, "target": packet.spec.target},
                "input_digest_sha256": spc_result.input_digest_sha256,
                "gate_status": spc_result.gate_status,
                "is_stable": spc_result.is_stable,
                "control_summary": asdict(spc_result.control_summary),
                "capability_summary": asdict(spc_result.capability_summary),
                "nelson_violations": [asdict(v) for v in spc_result.nelson_violations],
                "moving_range_violations": [asdict(v) for v in spc_result.moving_range_violations],
                "distributional_diagnostics": (
                    asdict(spc_result.distributional_diagnostics)
                    if spc_result.distributional_diagnostics is not None
                    else None
                ),
            }
            for f in spc_result.findings:
                _add_action(f["code"], f["status"], f["evidence_refs"], f["message"])
        except (TypeError, ValueError) as exc:
            csv_refs = [a.artifact_id for a in by_type.get("batch_telemetry_csv", [])] or ["batch_telemetry_csv"]
            _add_action("spc_csv_validation_error", "CRITICAL_BLOCK", csv_refs, str(exc))

    # 4b. Granular evidence verification states:
    #     STRUCTURALLY_VALID -> INTEGRITY_VERIFIED -> SOURCE_METADATA_PRESENT
    #     -> SOURCE_AUTHENTICATED (ONLY via independent trusted source_verifier)
    #     -> SCOPE_VERIFIED -> ENGINEERING_VALIDATED | FAILED_VERIFICATION
    artifact_states: Dict[str, str] = {}
    artifact_source_auth: Dict[str, bool] = {}
    verified_ids: List[str] = []

    for art in packet.artifacts:
        state = "STRUCTURALLY_VALID"
        failed = False
        independently_authenticated = False
        integrity_checked = False

        # Content integrity verification for batch_telemetry_csv OR any artifact with raw_content
        if art.artifact_type == "batch_telemetry_csv" and art.content_sha256 is not None and spc_result is not None:
            if art.content_sha256.strip().lower() != spc_result.input_digest_sha256.lower():
                failed = True
                _add_action(
                    "commissioning_evidence_integrity_mismatch",
                    "CRITICAL_BLOCK",
                    [art.artifact_id],
                    f"Artifact '{art.artifact_id}' content_sha256 does not match normalized batch CSV digest",
                )
            else:
                state = "INTEGRITY_VERIFIED"
                integrity_checked = True
        elif art.raw_content is not None and art.content_sha256 is not None:
            actual_hash = hashlib.sha256(art.raw_content.encode("utf-8")).hexdigest()
            if art.content_sha256.strip().lower() != actual_hash.lower():
                failed = True
                _add_action(
                    "commissioning_evidence_integrity_mismatch",
                    "CRITICAL_BLOCK",
                    [art.artifact_id],
                    f"Artifact '{art.artifact_id}' content_sha256 does not match SHA-256 of raw_content",
                )
            else:
                state = "INTEGRITY_VERIFIED"
                integrity_checked = True

        # Strict raw-content verification mode requires raw payload for independent hashing
        if (
            packet.require_raw_content_verification
            and art.artifact_type in REQUIRED_EVIDENCE_TYPES
            and not integrity_checked
            and not failed
        ):
            failed = True
            _add_action(
                "commissioning_missing_raw_content_for_verification",
                "CRITICAL_BLOCK",
                [art.artifact_id],
                f"Artifact '{art.artifact_id}' lacks raw_content/content_sha256 for independent hash verification",
            )

        # Metadata presence is explicitly distinguished from independent source authentication
        if not failed and art.source_record_id and art.revision:
            state = "SOURCE_METADATA_PRESENT"

        # Independent trusted source authentication (ONLY way to earn SOURCE_AUTHENTICATED)
        if not failed and source_verifier is not None:
            try:
                is_authentic = bool(source_verifier(art))
            except Exception as exc:
                is_authentic = False
                _add_action(
                    "commissioning_source_authentication_failed",
                    "CRITICAL_BLOCK",
                    [art.artifact_id],
                    f"Trusted source_verifier raised error for '{art.artifact_id}': {exc}",
                )
                failed = True
            if not failed:
                if is_authentic:
                    independently_authenticated = True
                    state = "SOURCE_AUTHENTICATED"
                else:
                    failed = True
                    _add_action(
                        "commissioning_source_authentication_failed",
                        "CRITICAL_BLOCK",
                        [art.artifact_id],
                        f"Independent source_verifier rejected artifact '{art.artifact_id}'",
                    )

        # Equipment and part scope binding
        if art.applicable_equipment_id is not None:
            if art.applicable_equipment_id != packet.line_id:
                failed = True
                _add_action(
                    "commissioning_evidence_scope_mismatch",
                    "CRITICAL_BLOCK",
                    [art.artifact_id],
                    f"Artifact '{art.artifact_id}' bound to equipment '{art.applicable_equipment_id}' != '{packet.line_id}'",
                )
            elif not failed:
                state = "SCOPE_VERIFIED"
        if art.applicable_part_number is not None:
            if art.applicable_part_number != packet.part_number:
                failed = True
                _add_action(
                    "commissioning_evidence_scope_mismatch",
                    "CRITICAL_BLOCK",
                    [art.artifact_id],
                    f"Artifact '{art.artifact_id}' bound to part '{art.applicable_part_number}' != '{packet.part_number}'",
                )
            elif not failed:
                state = "SCOPE_VERIFIED"

        if packet.require_evidence_authenticity and art.artifact_type in REQUIRED_EVIDENCE_TYPES:
            missing_auth = [
                fld
                for fld, val in (
                    ("content_sha256", art.content_sha256),
                    ("revision", art.revision),
                    ("applicable_equipment_id", art.applicable_equipment_id),
                    ("applicable_part_number", art.applicable_part_number),
                )
                if not val or not str(val).strip()
            ]
            if missing_auth:
                failed = True
                _add_action(
                    "commissioning_unauthenticated_evidence",
                    "CRITICAL_BLOCK",
                    [art.artifact_id],
                    f"Strict metadata/binding mode: artifact '{art.artifact_id}' missing {', '.join(missing_auth)}",
                )

        artifact_source_auth[art.artifact_id] = independently_authenticated and not failed
        if failed:
            artifact_states[art.artifact_id] = "FAILED_VERIFICATION"
        else:
            if state == "SCOPE_VERIFIED" and gate_status == "PASS":
                if independently_authenticated:
                    state = "ENGINEERING_VALIDATED"
                else:
                    state = "ENGINEERING_VALIDATED_UNAUTHENTICATED_SOURCE"
            artifact_states[art.artifact_id] = state
            verified_ids.append(art.artifact_id)

    # 5. Reproducible audit digest across canonical serialized inputs + outputs
    canonical_payload = json.dumps(
        {
            "schema_version": ACTION_REGISTER_SCHEMA_VERSION,
            "source_run_id": packet.source_run_id,
            "line_id": packet.line_id,
            "part_number": packet.part_number,
            "evaluated_at": packet.evaluated_at,
            "policy_profile_id": active_policy.policy_profile_id,
            "gate_status": gate_status,
            "spc_digest": spc_result.input_digest_sha256 if spc_result else None,
            "actions": [asdict(a) for a in actions],
        },
        sort_keys=True,
    )
    audit_digest = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()

    return EngineeringActionRegister(
        schema_version=ACTION_REGISTER_SCHEMA_VERSION,
        module_version=COMMISSIONING_MODULE_VERSION,
        source_run_id=packet.source_run_id,
        line_id=packet.line_id,
        part_number=packet.part_number,
        created_at=packet.evaluated_at,
        policy_profile_id=active_policy.policy_profile_id,
        gate_status=gate_status,
        audit_digest_sha256=audit_digest,
        spc_summary=spc_summary_dict,
        actions=tuple(actions),
        human_signoff=None,
        advisory_only=True,
        signoff_history=(),
        verified_artifact_ids=tuple(verified_ids),
        artifact_verification_states=artifact_states,
        artifact_source_authenticated=artifact_source_auth,
    )


def record_human_signoff(
    register: EngineeringActionRegister,
    *,
    approver_id: str,
    approver_role: str,
    requested_by_id: str,
    timestamp: str,
    decision: str,
    evidence_refs: Sequence[str],
    notes: str = "",
) -> EngineeringActionRegister:
    """Performs an explicit, auditable human gate sign-off state transition.

    Enforces:
      - Valid non-empty approver_id and authorized approver_role.
      - Separation of duties when `requested_by_id` is supplied (no self-approval).
      - No `APPROVED` override on a `CRITICAL_BLOCK` register.
      - Non-empty evidence_refs validated against the packet's verified artifact/action IDs.
      - Append-only `signoff_history` ledger with `register_digest_at_signoff`.
    """
    if not isinstance(approver_id, str) or not approver_id.strip():
        raise ValueError("approver_id must be a non-empty string.")
    if approver_role not in AUTHORIZED_SIGNOFF_ROLES:
        raise PermissionError(
            f"Approver role '{approver_role}' is not authorized for commissioning sign-off. "
            f"Authorized roles: {AUTHORIZED_SIGNOFF_ROLES}"
        )
    if not isinstance(requested_by_id, str) or not requested_by_id.strip():
        raise ValueError("requested_by_id is mandatory for separation-of-duties governance and cannot be empty.")
    if requested_by_id.strip().lower() == approver_id.strip().lower():
        raise PermissionError(
            f"Separation-of-duties violation: approver '{approver_id}' cannot self-approve their own submission."
        )
    _parse_utc(timestamp, "signoff.timestamp")
    if decision not in ("APPROVED", "REJECTED", "CONDITIONAL_HOLD"):
        raise ValueError(f"Invalid sign-off decision '{decision}'.")
    if not evidence_refs:
        raise ValueError("Human sign-off must include at least one evidence_ref.")
    if register.gate_status == "CRITICAL_BLOCK" and decision == "APPROVED":
        raise PermissionError(
            "Cannot record decision='APPROVED' on a register in CRITICAL_BLOCK state. "
            "Resolve blocking evidence or statistical defects and re-evaluate first."
        )

    allowed_refs = set(register.verified_artifact_ids) | {a.action_id for a in register.actions} | {register.source_run_id}
    if register.verified_artifact_ids:
        unknown_refs = [r for r in evidence_refs if r not in allowed_refs]
        if unknown_refs:
            raise ValueError(
                f"Sign-off cites evidence_ref(s) not belonging to commissioning packet: {unknown_refs}"
            )

    record = HumanSignOffRecord(
        approver_id=approver_id.strip(),
        approver_role=approver_role,
        timestamp=timestamp.strip(),
        decision=decision,
        evidence_refs=tuple(evidence_refs),
        notes=notes,
        register_digest_at_signoff=register.audit_digest_sha256,
        requested_by_id=requested_by_id.strip(),
    )
    updated_history = register.signoff_history + (record,)
    return replace(register, human_signoff=record, signoff_history=updated_history)


def revoke_human_signoff(
    register: EngineeringActionRegister,
    *,
    revoker_id: str,
    revoker_role: str,
    timestamp: str,
    reason: str,
) -> EngineeringActionRegister:
    """Explicitly revokes an existing human sign-off while preserving append-only history."""
    if register.human_signoff is None:
        raise ValueError("Cannot revoke sign-off: register has no active human sign-off.")
    if not isinstance(revoker_id, str) or not revoker_id.strip():
        raise ValueError("revoker_id must be a non-empty string.")
    if revoker_role not in AUTHORIZED_SIGNOFF_ROLES:
        raise PermissionError(f"Revoker role '{revoker_role}' is not authorized.")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Revocation reason must be non-empty.")
    _parse_utc(timestamp, "revocation.timestamp")

    revocation_record = HumanSignOffRecord(
        approver_id=revoker_id.strip(),
        approver_role=revoker_role,
        timestamp=timestamp.strip(),
        decision="REVOKED",
        evidence_refs=register.human_signoff.evidence_refs,
        notes=reason.strip(),
        register_digest_at_signoff=register.audit_digest_sha256,
    )
    updated_history = register.signoff_history + (revocation_record,)
    return replace(register, human_signoff=revocation_record, signoff_history=updated_history)
