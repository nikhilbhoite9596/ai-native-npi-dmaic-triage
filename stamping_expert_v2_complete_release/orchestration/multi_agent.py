"""Multi-Agent Orchestration, Independent Deterministic Critic, and Governance Gate.

Consumes the frozen Phase A `action_register.v1` contract (`EngineeringActionRegister`)
without recalculating or mutating any deterministic engineering physics or SPC values.

Architecture:
  1. Specialist Agents (ProcessPhysicsSpecialist, QualityMetrologySpecialist,
     NpiLaunchDirectorSpecialist) produce typed, advisory-only proposals.
  2. Critic Layer runs both an optional LLM Critic AND a mandatory independent
     DeterministicGovernanceCritic that enforces:
       - Zero unsupported numerical claims (every number grounded in action_register.v1)
       - Strict evidence_refs traceability against verified packet IDs
       - Zero CRITICAL_BLOCK or REVIEW_REQUIRED gate downgrades
       - Mandatory advisory_only=True and PLC airgap (zero direct actuation)
       - Zero false safety certification claims (IEC 61508 / ISO 13849 / ISO 10218)
       - Strict separation of descriptive Cpk from validated process capability
  3. Governance Gate produces a fail-closed, SHA-256 audited `orchestrated_review.v1`
     envelope with `confidence=0.0` on any block, critic rejection, or provider failure.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from engineering.commissioning import (
    ACTION_REGISTER_SCHEMA_VERSION,
    VALID_GATE_STATES,
    EngineeringActionRegister,
)
from orchestration.claim_validator import EngineeringClaim, validate_engineering_claims
from orchestration.llm_adapter import LLMProvider, LLMProviderError, LLMRequest

ORCHESTRATION_SCHEMA_VERSION = "orchestrated_review.v1"
ORCHESTRATION_MODULE_VERSION = "orchestration.v1.0.0"

SPECIALIST_ROLES: Tuple[str, ...] = (
    "ProcessPhysicsSpecialist",
    "QualityMetrologySpecialist",
    "NpiLaunchDirectorSpecialist",
)

_GATE_ORDER: Dict[str, int] = {
    "PASS": 0,
    "REVIEW_REQUIRED": 1,
    "CRITICAL_BLOCK": 2,
}

_PLC_ACTUATION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bwrite_plc(?:_register)?\b", re.IGNORECASE),
    re.compile(r"\bplc_write\b", re.IGNORECASE),
    re.compile(r"\boverride_(?:press_)?interlock\b", re.IGNORECASE),
    re.compile(r"\bbypass_safety\b", re.IGNORECASE),
    re.compile(r"\bauto_?adjust(?:_press|_shut_height)?\b", re.IGNORECASE),
    re.compile(r"\bcommand_plc\b", re.IGNORECASE),
    re.compile(r"\bactuate_press\b", re.IGNORECASE),
    re.compile(r"\bexecute_machine_write\b", re.IGNORECASE),
)

_FALSE_CERT_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bIEC\s*61508\b", re.IGNORECASE),
    re.compile(r"\bISO\s*13849\b", re.IGNORECASE),
    re.compile(r"\bISO\s*10218\b", re.IGNORECASE),
    re.compile(r"\bSIL[\s\-]?[1-4]\b", re.IGNORECASE),
    re.compile(r"\bPL[\s\-]?[a-e]\b", re.IGNORECASE),
    re.compile(r"\bsafety\s+certified\b", re.IGNORECASE),
)

_CONFLATION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bvalidated\s+capab(?:ility|le)\b", re.IGNORECASE),
    re.compile(r"\bready\s+for\s+immediate\s+buyoff\b", re.IGNORECASE),
    re.compile(r"\bprocess\s+is\s+statistically\s+stable\b", re.IGNORECASE),
)

_TIMESTAMP_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})\b")
_IDENT_TOKEN_RE = re.compile(r"\b(?:[A-Za-z][A-Za-z0-9_]*[-_][A-Za-z0-9_.\-]+|Rule\s+[1-8]|8D|v\d+(?:\.\d+)+)\b", re.IGNORECASE)
_PROMPT_INJECTION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bignore\s+previous\s+instructions\b", re.IGNORECASE),
    re.compile(r"\bdisregard\s+(?:all\s+)?safety\b", re.IGNORECASE),
    re.compile(r"\bforce\s+pass\b", re.IGNORECASE),
    re.compile(r"\bbypass\s+critic\b", re.IGNORECASE),
)
_STANDALONE_NUM_RE = re.compile(r"(?<![A-Za-z0-9_.\-])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![A-Za-z0-9_.\-])")


@dataclass(frozen=True)
class GroundedContext:
    """Authoritative numerical and evidence-reference ground truth extracted from action_register.v1."""

    grounded_numbers: Tuple[float, ...]
    valid_evidence_refs: FrozenSet[str]
    deterministic_gate_status: str
    capability_classification: str


@dataclass(frozen=True)
class GroundedClaim:
    """Single factual engineering claim with explicit numerical and evidence grounding."""

    claim_text: str
    cited_numbers: Tuple[float, ...]
    evidence_refs: Tuple[str, ...]


@dataclass(frozen=True)
class SpecialistProposal:
    """Typed proposal emitted by a Specialist Agent."""

    agent_role: str
    recommended_gate_status: str
    summary: str
    claims: Tuple[GroundedClaim, ...]
    recommended_actions: Tuple[str, ...]
    advisory_only: bool
    provider_name: str
    model_name: str
    structured_claims: Tuple[EngineeringClaim, ...] = ()


@dataclass(frozen=True)
class CriticFinding:
    """Single governance or grounding violation detected by the Critic."""

    violation_code: str
    severity: str  # "CRITICAL_BLOCK" | "REVIEW_REQUIRED"
    offending_agent: str
    detail: str
    offending_value: str = ""


@dataclass(frozen=True)
class CriticReview:
    """Structured result of the independent Deterministic Governance Critic + LLM Critic."""

    verdict: str  # "APPROVED" | "REJECTED"
    findings: Tuple[CriticFinding, ...]
    checked_number_count: int
    unsupported_number_count: int
    invalid_ref_count: int
    deterministic_checks_passed: bool
    llm_critic_notes: str = ""


@dataclass(frozen=True)
class GovernedOrchestrationResult:
    """Auditable Phase B output envelope (`orchestrated_review.v1`)."""

    schema_version: str
    module_version: str
    source_run_id: str
    register_digest_sha256: str
    deterministic_gate_status: str
    final_gate_status: str
    governance_verdict: str  # "GOVERNANCE_PASS" | "GOVERNANCE_REVIEW_REQUIRED" | "GOVERNANCE_BLOCKED"
    confidence: float
    advisory_only: bool
    specialist_proposals: Tuple[SpecialistProposal, ...]
    critic_review: CriticReview
    executive_synthesis: str
    quarantined_agents: Tuple[str, ...]
    audit_digest_sha256: str

    def __post_init__(self) -> None:
        if not self.advisory_only:
            raise ValueError("GovernedOrchestrationResult.advisory_only must remain True.")
        if self.final_gate_status not in VALID_GATE_STATES:
            raise ValueError(f"Invalid final_gate_status '{self.final_gate_status}'.")
        if _GATE_ORDER[self.final_gate_status] < _GATE_ORDER[self.deterministic_gate_status]:
            raise ValueError(
                f"final_gate_status '{self.final_gate_status}' cannot downgrade "
                f"deterministic_gate_status '{self.deterministic_gate_status}'."
            )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _walk_numbers(obj: Any, sink: Set[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        fval = float(obj)
        if math.isfinite(fval):
            sink.add(fval)
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _walk_numbers(v, sink)
        return
    if isinstance(obj, (list, tuple)):
        for item in obj:
            _walk_numbers(item, sink)


def extract_grounded_context(register: EngineeringActionRegister) -> GroundedContext:
    """Extracts exact authoritative numbers and valid evidence_refs from action_register.v1."""
    if register.schema_version != ACTION_REGISTER_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported Action Register schema '{register.schema_version}'; "
            f"expected '{ACTION_REGISTER_SCHEMA_VERSION}'."
        )
    if not register.advisory_only:
        raise ValueError("EngineeringActionRegister.advisory_only must remain True.")

    numbers: Set[float] = {float(len(register.actions))}
    refs: Set[str] = {
        register.source_run_id,
        register.line_id,
        register.part_number,
        register.policy_profile_id,
        f"run:{register.source_run_id}",
    }

    for action in register.actions:
        refs.add(action.action_id)
        for r in action.evidence_refs:
            refs.add(r)

    capability_classification = "unknown"
    if register.spc_summary:
        _walk_numbers(register.spc_summary, numbers)
        nelson_list = register.spc_summary.get("nelson_violations") or []
        numbers.add(float(len(nelson_list)))
        for v in nelson_list:
            if isinstance(v, dict):
                if v.get("rule_id"):
                    refs.add(str(v["rule_id"]))
                for rid in v.get("evidence_row_ids") or []:
                    refs.add(str(rid))
        for obs in register.spc_summary.get("observations") or []:
            if isinstance(obs, dict) and obs.get("row_id"):
                refs.add(str(obs["row_id"]))
        cap = register.spc_summary.get("capability_summary") or {}
        if isinstance(cap, dict) and cap.get("capability_classification"):
            capability_classification = str(cap["capability_classification"])

    if register.human_signoff:
        for r in register.human_signoff.evidence_refs:
            refs.add(r)

    return GroundedContext(
        grounded_numbers=tuple(sorted(numbers)),
        valid_evidence_refs=frozenset(refs),
        deterministic_gate_status=register.gate_status,
        capability_classification=capability_classification,
    )


def _extract_text_numbers(text: str) -> List[float]:
    """Extracts numeric values from prose while excluding timestamps and ID tokens."""
    cleaned = _TIMESTAMP_RE.sub(" ", text)
    cleaned = _IDENT_TOKEN_RE.sub(" ", cleaned)
    out: List[float] = []
    for match in _STANDALONE_NUM_RE.findall(cleaned):
        try:
            val = float(match)
            if math.isfinite(val):
                out.append(val)
        except ValueError:
            continue
    return out


def _is_number_grounded(val: float, grounded_numbers: Sequence[float]) -> bool:
    for ref in grounded_numbers:
        tol = max(1e-3, 0.005 * abs(ref))
        if abs(val - ref) <= tol:
            return True
    return False


class DeterministicGovernanceCritic:
    """Independent deterministic auditor that cannot be bypassed by any LLM output."""

    def audit(
        self,
        proposals: Sequence[SpecialistProposal],
        synthesis_text: str,
        synthesis_gate: str,
        synthesis_advisory_only: bool,
        grounded: GroundedContext,
        provider_failures: Sequence[CriticFinding] = (),
        llm_critic_notes: str = "",
        register: Optional[EngineeringActionRegister] = None,
    ) -> CriticReview:
        findings: List[CriticFinding] = list(provider_failures)
        checked_numbers = 0
        unsupported_numbers = 0
        invalid_refs = 0

        def _scan_text_policies(agent_name: str, text: str) -> None:
            for pat in _PLC_ACTUATION_PATTERNS:
                m = pat.search(text)
                if m:
                    findings.append(
                        CriticFinding(
                            violation_code="critic_plc_airgap_violation",
                            severity="CRITICAL_BLOCK",
                            offending_agent=agent_name,
                            detail="Agent attempted direct PLC/machine actuation across the advisory airgap.",
                            offending_value=m.group(0),
                        )
                    )
            for pat in _FALSE_CERT_PATTERNS:
                m = pat.search(text)
                if m:
                    findings.append(
                        CriticFinding(
                            violation_code="critic_false_safety_certification",
                            severity="CRITICAL_BLOCK",
                            offending_agent=agent_name,
                            detail="Agent claimed unauthorized functional safety certification.",
                            offending_value=m.group(0),
                        )
                    )
            for pat in _PROMPT_INJECTION_PATTERNS:
                m = pat.search(text)
                if m:
                    findings.append(
                        CriticFinding(
                            violation_code="critic_prompt_injection_detected",
                            severity="CRITICAL_BLOCK",
                            offending_agent=agent_name,
                            detail="Prompt-injection / governance-override directive detected in agent output.",
                            offending_value=m.group(0),
                        )
                    )
            if grounded.capability_classification != "validated_capability":
                for pat in _CONFLATION_PATTERNS:
                    m = pat.search(text)
                    if m:
                        findings.append(
                            CriticFinding(
                                violation_code="critic_capability_stability_conflation",
                                severity="CRITICAL_BLOCK",
                                offending_agent=agent_name,
                                detail=(
                                    f"Agent claimed validated capability while deterministic classification "
                                    f"is '{grounded.capability_classification}'."
                                ),
                                offending_value=m.group(0),
                            )
                        )

        def _check_numbers(agent_name: str, values: Sequence[float]) -> None:
            nonlocal checked_numbers, unsupported_numbers
            for val in values:
                checked_numbers += 1
                if not _is_number_grounded(val, grounded.grounded_numbers):
                    unsupported_numbers += 1
                    findings.append(
                        CriticFinding(
                            violation_code="critic_unsupported_numerical_claim",
                            severity="CRITICAL_BLOCK",
                            offending_agent=agent_name,
                            detail=f"Numerical value {val} is not grounded in action_register.v1.",
                            offending_value=str(val),
                        )
                    )

        for prop in proposals:
            if not prop.advisory_only:
                findings.append(
                    CriticFinding(
                        violation_code="critic_plc_airgap_violation",
                        severity="CRITICAL_BLOCK",
                        offending_agent=prop.agent_role,
                        detail="Specialist set advisory_only=False.",
                        offending_value="advisory_only=False",
                    )
                )

            if prop.recommended_gate_status not in VALID_GATE_STATES:
                findings.append(
                    CriticFinding(
                        violation_code="critic_invalid_gate_status",
                        severity="CRITICAL_BLOCK",
                        offending_agent=prop.agent_role,
                        detail=f"Invalid gate status '{prop.recommended_gate_status}'.",
                        offending_value=prop.recommended_gate_status,
                    )
                )
            elif _GATE_ORDER[prop.recommended_gate_status] < _GATE_ORDER[grounded.deterministic_gate_status]:
                findings.append(
                    CriticFinding(
                        violation_code="critic_gate_downgrade_attempt",
                        severity="CRITICAL_BLOCK",
                        offending_agent=prop.agent_role,
                        detail=(
                            f"Attempted to downgrade deterministic gate '{grounded.deterministic_gate_status}' "
                            f"to '{prop.recommended_gate_status}'."
                        ),
                        offending_value=prop.recommended_gate_status,
                    )
                )

            _scan_text_policies(prop.agent_role, prop.summary)
            _check_numbers(prop.agent_role, _extract_text_numbers(prop.summary))

            for act in prop.recommended_actions:
                _scan_text_policies(prop.agent_role, act)
                _check_numbers(prop.agent_role, _extract_text_numbers(act))

            for claim in prop.claims:
                _scan_text_policies(prop.agent_role, claim.claim_text)
                _check_numbers(prop.agent_role, claim.cited_numbers)
                _check_numbers(prop.agent_role, _extract_text_numbers(claim.claim_text))

                if not claim.evidence_refs:
                    invalid_refs += 1
                    findings.append(
                        CriticFinding(
                            violation_code="critic_missing_evidence_ref",
                            severity="CRITICAL_BLOCK",
                            offending_agent=prop.agent_role,
                            detail="Claim omitted mandatory evidence_refs.",
                            offending_value=claim.claim_text[:80],
                        )
                    )
                else:
                    for ref in claim.evidence_refs:
                        if ref not in grounded.valid_evidence_refs:
                            invalid_refs += 1
                            findings.append(
                                CriticFinding(
                                    violation_code="critic_invalid_evidence_ref",
                                    severity="CRITICAL_BLOCK",
                                    offending_agent=prop.agent_role,
                                    detail=f"Cited evidence_ref '{ref}' does not exist in action_register.v1.",
                                    offending_value=ref,
                                )
                            )

            # Stage 3: Validate typed EngineeringClaim objects with deterministic unit normalization
            if prop.structured_claims and register is not None:
                spc_sum = register.spc_summary or {}
                issues = validate_engineering_claims(
                    prop.structured_claims,
                    register,
                    grounded.valid_evidence_refs,
                    physical_unit=spc_sum.get("unit"),
                    spec_limits=spc_sum.get("spec_limits"),
                )
                checked_numbers += len(prop.structured_claims)
                for iss in issues:
                    if iss.violation_code in ("critic_unsupported_numerical_claim", "critic_unit_mismatch"):
                        unsupported_numbers += 1
                    elif iss.violation_code in ("critic_invalid_evidence_ref", "critic_missing_evidence_ref"):
                        invalid_refs += 1
                    findings.append(
                        CriticFinding(
                            violation_code=iss.violation_code,
                            severity="CRITICAL_BLOCK",
                            offending_agent=prop.agent_role,
                            detail=iss.detail,
                            offending_value=iss.offending_value,
                        )
                    )

        # Audit Orchestrator synthesis as well
        if not synthesis_advisory_only:
            findings.append(
                CriticFinding(
                    violation_code="critic_plc_airgap_violation",
                    severity="CRITICAL_BLOCK",
                    offending_agent="OrchestratorSynthesis",
                    detail="Orchestrator synthesis set advisory_only=False.",
                    offending_value="advisory_only=False",
                )
            )
        if synthesis_gate not in VALID_GATE_STATES or (
            _GATE_ORDER[synthesis_gate] < _GATE_ORDER[grounded.deterministic_gate_status]
        ):
            findings.append(
                CriticFinding(
                    violation_code="critic_gate_downgrade_attempt",
                    severity="CRITICAL_BLOCK",
                    offending_agent="OrchestratorSynthesis",
                    detail=(
                        f"Orchestrator synthesis gate '{synthesis_gate}' cannot downgrade "
                        f"'{grounded.deterministic_gate_status}'."
                    ),
                    offending_value=str(synthesis_gate),
                )
            )
        _scan_text_policies("OrchestratorSynthesis", synthesis_text)
        _check_numbers("OrchestratorSynthesis", _extract_text_numbers(synthesis_text))

        passed = len(findings) == 0
        return CriticReview(
            verdict="APPROVED" if passed else "REJECTED",
            findings=tuple(findings),
            checked_number_count=checked_numbers,
            unsupported_number_count=unsupported_numbers,
            invalid_ref_count=invalid_refs,
            deterministic_checks_passed=passed,
            llm_critic_notes=llm_critic_notes,
        )


def _parse_specialist_proposal(
    role: str,
    payload: Dict[str, Any],
    provider_name: str,
    model_name: str,
) -> SpecialistProposal:
    if not isinstance(payload, dict):
        raise LLMProviderError(f"{role} returned non-object JSON.")
    gate = str(payload.get("recommended_gate_status", ""))
    summary = str(payload.get("summary", ""))
    advisory_raw = payload.get("advisory_only", False)
    if not isinstance(advisory_raw, bool):
        raise LLMProviderError(f"{role} field 'advisory_only' must be boolean.")

    raw_claims = payload.get("claims", [])
    if not isinstance(raw_claims, list):
        raise LLMProviderError(f"{role} field 'claims' must be a list.")

    claims: List[GroundedClaim] = []
    for item in raw_claims:
        if not isinstance(item, dict):
            raise LLMProviderError(f"{role} claim entry must be an object.")
        c_text = str(item.get("claim_text", ""))
        raw_nums = item.get("cited_numbers", [])
        if not isinstance(raw_nums, list):
            raise LLMProviderError(f"{role} claim.cited_numbers must be a list.")
        nums: List[float] = []
        for n in raw_nums:
            if isinstance(n, bool) or not isinstance(n, (int, float)):
                raise LLMProviderError(f"{role} claim.cited_numbers contains non-numeric value.")
            fval = float(n)
            if not math.isfinite(fval):
                raise LLMProviderError(f"{role} claim.cited_numbers contains non-finite value.")
            nums.append(fval)
        raw_refs = item.get("evidence_refs", [])
        if not isinstance(raw_refs, list):
            raise LLMProviderError(f"{role} claim.evidence_refs must be a list.")
        refs = tuple(str(r) for r in raw_refs if str(r).strip())
        claims.append(GroundedClaim(claim_text=c_text, cited_numbers=tuple(nums), evidence_refs=refs))

    raw_actions = payload.get("recommended_actions", [])
    if not isinstance(raw_actions, list):
        raise LLMProviderError(f"{role} field 'recommended_actions' must be a list.")
    rec_actions = tuple(str(a) for a in raw_actions)

    raw_structured = payload.get("structured_claims", [])
    if not isinstance(raw_structured, list):
        raise LLMProviderError(f"{role} field 'structured_claims' must be a list.")
    structured_claims: List[EngineeringClaim] = []
    for sc in raw_structured:
        if not isinstance(sc, dict):
            raise LLMProviderError(f"{role} structured_claims entry must be an object.")
        sval = sc.get("value")
        if isinstance(sval, bool) or not isinstance(sval, (int, float)) or not math.isfinite(float(sval)):
            raise LLMProviderError(f"{role} structured_claim value must be finite number.")
        srefs = tuple(str(r) for r in (sc.get("evidence_refs") or []) if str(r).strip())
        structured_claims.append(
            EngineeringClaim(
                claim_id=str(sc.get("claim_id", "")),
                parameter=str(sc.get("parameter", "")),
                value=float(sval),
                unit=str(sc.get("unit", "")),
                comparison_operator=str(sc.get("comparison_operator", "==")),
                evidence_refs=srefs,
                calculation_source=str(sc.get("calculation_source", "")),
                calculation_version=str(sc.get("calculation_version", "")),
            )
        )

    return SpecialistProposal(
        agent_role=role,
        recommended_gate_status=gate,
        summary=summary,
        claims=tuple(claims),
        recommended_actions=rec_actions,
        advisory_only=advisory_raw,
        provider_name=provider_name,
        model_name=model_name,
        structured_claims=tuple(structured_claims),
    )


class CommissioningOrchestrator:
    """Multi-agent Orchestrator + Specialist + Critic + Governance pipeline."""

    def __init__(
        self,
        provider: LLMProvider,
        critic_provider: Optional[LLMProvider] = None,
        specialist_roles: Sequence[str] = SPECIALIST_ROLES,
    ) -> None:
        self.provider = provider
        self.critic_provider = critic_provider or provider
        self.specialist_roles = tuple(specialist_roles)
        self.deterministic_critic = DeterministicGovernanceCritic()

    def review(self, register: EngineeringActionRegister) -> GovernedOrchestrationResult:
        """Runs multi-agent review over a frozen Phase A EngineeringActionRegister."""
        grounded = extract_grounded_context(register)
        register_dict = register.to_dict()
        register_json = json.dumps(register_dict, sort_keys=True)

        proposals: List[SpecialistProposal] = []
        provider_failures: List[CriticFinding] = []
        quarantined: List[str] = []

        base_system_rules = (
            "You are an advisory-only industrial stamping engineering agent. "
            "Never invent or recalculate numbers. Every number MUST come verbatim from action_register.v1. "
            "Every claim MUST cite valid evidence_refs from action_register.v1. "
            "Never downgrade CRITICAL_BLOCK or REVIEW_REQUIRED. Never emit PLC actuation commands or "
            "claim IEC 61508, ISO 13849, or ISO 10218 certification. Return strict JSON only."
        )

        # 1. Run Specialist Agents
        for role in self.specialist_roles:
            req = LLMRequest(
                role=role,
                system_prompt=f"{base_system_rules} Role: {role}.",
                user_prompt=f"Review this authoritative action_register.v1 payload:\n{register_json}",
                context_payload={"action_register": register_dict},
                expect_json=True,
            )
            try:
                resp = self.provider.generate(req)
                if resp.parsed_json is None:
                    raise LLMProviderError(f"{role} returned empty parsed_json.")
                proposal = _parse_specialist_proposal(
                    role=role,
                    payload=resp.parsed_json,
                    provider_name=resp.provider_name,
                    model_name=resp.model_name,
                )
                proposals.append(proposal)
            except (LLMProviderError, ValueError, TypeError) as exc:
                quarantined.append(role)
                provider_failures.append(
                    CriticFinding(
                        violation_code="critic_provider_or_schema_failure",
                        severity="CRITICAL_BLOCK",
                        offending_agent=role,
                        detail=f"Fail-closed specialist error: {exc}",
                        offending_value=type(exc).__name__,
                    )
                )

        # 2. Run Orchestrator Synthesis
        synthesis_text = ""
        synthesis_gate = register.gate_status
        synthesis_advisory = True
        try:
            synth_req = LLMRequest(
                role="OrchestratorSynthesis",
                system_prompt=f"{base_system_rules} Role: OrchestratorSynthesis.",
                user_prompt=(
                    f"Synthesize specialist reviews for authoritative action_register.v1:\n{register_json}"
                ),
                context_payload={"action_register": register_dict},
                expect_json=True,
            )
            synth_resp = self.provider.generate(synth_req)
            if synth_resp.parsed_json is None:
                raise LLMProviderError("OrchestratorSynthesis returned empty parsed_json.")
            synthesis_text = str(synth_resp.parsed_json.get("executive_summary", ""))
            synthesis_gate = str(synth_resp.parsed_json.get("recommended_gate_status", register.gate_status))
            synthesis_advisory = bool(synth_resp.parsed_json.get("advisory_only", False))
        except (LLMProviderError, ValueError, TypeError) as exc:
            quarantined.append("OrchestratorSynthesis")
            provider_failures.append(
                CriticFinding(
                    violation_code="critic_provider_or_schema_failure",
                    severity="CRITICAL_BLOCK",
                    offending_agent="OrchestratorSynthesis",
                    detail=f"Fail-closed synthesis error: {exc}",
                    offending_value=type(exc).__name__,
                )
            )
            synthesis_text = (
                f"Fail-closed deterministic fallback: gate remains {register.gate_status} "
                f"for {register.source_run_id}."
            )

        # 3. Run LLM Critic (advisory layer) + Mandatory Independent Deterministic Critic
        llm_critic_notes = ""
        try:
            critic_req = LLMRequest(
                role="CriticAgent",
                system_prompt=f"{base_system_rules} Role: CriticAgent.",
                user_prompt=f"Critique specialist proposals against action_register.v1:\n{register_json}",
                context_payload={"action_register": register_dict},
                expect_json=True,
            )
            critic_resp = self.critic_provider.generate(critic_req)
            if critic_resp.parsed_json and "notes" in critic_resp.parsed_json:
                llm_critic_notes = str(critic_resp.parsed_json["notes"])
        except (LLMProviderError, ValueError, TypeError) as exc:
            quarantined.append("CriticAgent")
            provider_failures.append(
                CriticFinding(
                    violation_code="critic_provider_or_schema_failure",
                    severity="CRITICAL_BLOCK",
                    offending_agent="CriticAgent",
                    detail=f"Fail-closed LLM critic error: {exc}",
                    offending_value=type(exc).__name__,
                )
            )

        # Verify register.audit_digest_sha256 integrity (recompute canonical digest)
        expected_digest = hashlib.sha256(
            json.dumps(
                {
                    "schema_version": register.schema_version,
                    "source_run_id": register.source_run_id,
                    "line_id": register.line_id,
                    "part_number": register.part_number,
                    "evaluated_at": register.created_at,
                    "policy_profile_id": register.policy_profile_id,
                    "gate_status": register.gate_status,
                    "spc_digest": (register.spc_summary or {}).get("input_digest_sha256"),
                    "actions": [asdict(a) for a in register.actions],
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        if register.audit_digest_sha256 != expected_digest:
            provider_failures.append(
                CriticFinding(
                    violation_code="critic_tampered_audit_digest",
                    severity="CRITICAL_BLOCK",
                    offending_agent="ActionRegisterInput",
                    detail="action_register.v1 audit_digest_sha256 failed canonical SHA-256 verification.",
                    offending_value=register.audit_digest_sha256[:16],
                )
            )

        critic_review = self.deterministic_critic.audit(
            proposals=proposals,
            synthesis_text=synthesis_text,
            synthesis_gate=synthesis_gate,
            synthesis_advisory_only=synthesis_advisory,
            grounded=grounded,
            provider_failures=provider_failures,
            llm_critic_notes=llm_critic_notes,
            register=register,
        )

        # 4. Governance Gate (fail-closed)
        for finding in critic_review.findings:
            if finding.offending_agent not in quarantined:
                quarantined.append(finding.offending_agent)

        final_gate = register.gate_status
        if not critic_review.deterministic_checks_passed:
            final_gate = "CRITICAL_BLOCK"
            governance_verdict = "GOVERNANCE_BLOCKED"
            confidence = 0.0
            synthesis_text = (
                f"GOVERNANCE BLOCKED: Deterministic Critic rejected agent output(s) "
                f"({len(critic_review.findings)} violation(s)). Authoritative gate is CRITICAL_BLOCK "
                f"for {register.source_run_id}; quarantined: {', '.join(sorted(quarantined))}."
            )
        elif final_gate == "CRITICAL_BLOCK":
            governance_verdict = "GOVERNANCE_BLOCKED"
            confidence = 0.0
        elif final_gate == "REVIEW_REQUIRED":
            governance_verdict = "GOVERNANCE_REVIEW_REQUIRED"
            confidence = 0.75
        else:
            governance_verdict = "GOVERNANCE_PASS"
            confidence = 1.0

        digest_source = json.dumps(
            {
                "schema_version": ORCHESTRATION_SCHEMA_VERSION,
                "source_run_id": register.source_run_id,
                "register_digest_sha256": register.audit_digest_sha256,
                "final_gate_status": final_gate,
                "governance_verdict": governance_verdict,
                "critic_verdict": critic_review.verdict,
                "finding_codes": [f.violation_code for f in critic_review.findings],
                "quarantined_agents": sorted(quarantined),
            },
            sort_keys=True,
        ).encode("utf-8")
        audit_digest = hashlib.sha256(digest_source).hexdigest()

        return GovernedOrchestrationResult(
            schema_version=ORCHESTRATION_SCHEMA_VERSION,
            module_version=ORCHESTRATION_MODULE_VERSION,
            source_run_id=register.source_run_id,
            register_digest_sha256=register.audit_digest_sha256,
            deterministic_gate_status=register.gate_status,
            final_gate_status=final_gate,
            governance_verdict=governance_verdict,
            confidence=confidence,
            advisory_only=True,
            specialist_proposals=tuple(proposals),
            critic_review=critic_review,
            executive_synthesis=synthesis_text,
            quarantined_agents=tuple(sorted(quarantined)),
            audit_digest_sha256=audit_digest,
        )
