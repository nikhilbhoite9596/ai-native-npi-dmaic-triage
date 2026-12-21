"""Domain-Agnostic Industrial Commissioning & Governed Orchestration Core (Phase C).

Sibling module to the frozen `core/schemas.py` (untouched).
Proves architectural portability across distinct physical-world industrial verticals
without duplicating SPC math, commissioning gate logic, or multi-agent governance.

Any industrial domain (stamping presses, AI data center liquid-cooling CDUs,
semiconductor metrology, battery formation) implements `IndustrialDomainAdapter`
and runs through the exact same:
  1. `engineering.spc` (I-MR + Nelson Rules 1-8 + stability-first capability)
  2. `engineering.commissioning` (`action_register.v1` fail-closed 3-state gate)
  3. `orchestration.multi_agent` (Orchestrator + Specialists + Independent Critic)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional, Sequence, Tuple

from engineering.commissioning import (
    CommissioningPacket,
    EngineeringActionRegister,
    EvidenceArtifact,
    evaluate_commissioning_packet,
)
from engineering.spc import SPCPolicyProfile, SpecLimits, default_spc_policy
from orchestration.llm_adapter import DeterministicGroundedMockProvider, LLMProvider
from orchestration.multi_agent import (
    CommissioningOrchestrator,
    GovernedOrchestrationResult,
)

DOMAIN_PORTABILITY_VERSION = "domain_core.v1.0.0"


@dataclass(frozen=True)
class DomainEvidenceBundle:
    """Domain-agnostic commissioning input bundle normalized by an IndustrialDomainAdapter."""

    source_run_id: str
    asset_id: str
    item_identifier: str
    evaluated_at: str
    batch_csv: Optional[str]
    artifacts: Tuple[EvidenceArtifact, ...]
    spec_override: Optional[SpecLimits] = None
    policy_override: Optional[SPCPolicyProfile] = None
    max_calibration_age_days: int = 180


@dataclass(frozen=True)
class DomainCommissioningReport:
    """Unified cross-domain output pairing Phase A action_register.v1 + Phase B orchestrated_review.v1."""

    domain_id: str
    domain_display_name: str
    core_version: str
    action_register: EngineeringActionRegister
    orchestrated_review: GovernedOrchestrationResult

    def to_dict(self) -> Dict[str, Any]:
        return {
            "domain_id": self.domain_id,
            "domain_display_name": self.domain_display_name,
            "core_version": self.core_version,
            "action_register": self.action_register.to_dict(),
            "orchestrated_review": self.orchestrated_review.to_dict(),
        }


class IndustrialDomainAdapter(ABC):
    """Plugin interface for onboarding any physical industrial vertical onto the shared core."""

    domain_id: str
    display_name: str
    specialist_roles: Tuple[str, ...]

    @abstractmethod
    def default_spec(self) -> SpecLimits:
        """Returns the default engineering specification limits for this vertical."""

    def default_policy(self) -> SPCPolicyProfile:
        return default_spc_policy()

    def build_commissioning_packet(self, bundle: DomainEvidenceBundle) -> CommissioningPacket:
        """Normalizes a DomainEvidenceBundle into the frozen Phase A CommissioningPacket."""
        return CommissioningPacket(
            source_run_id=bundle.source_run_id,
            line_id=bundle.asset_id,
            part_number=bundle.item_identifier,
            evaluated_at=bundle.evaluated_at,
            spec=bundle.spec_override or self.default_spec(),
            batch_csv=bundle.batch_csv,
            artifacts=bundle.artifacts,
            policy=bundle.policy_override or self.default_policy(),
            max_calibration_age_days=bundle.max_calibration_age_days,
        )


class DomainRegistry:
    """Registry mapping domain IDs to IndustrialDomainAdapter implementations."""

    def __init__(self) -> None:
        self._adapters: Dict[str, IndustrialDomainAdapter] = {}

    def register(self, adapter: IndustrialDomainAdapter) -> None:
        if not adapter.domain_id or not adapter.domain_id.strip():
            raise ValueError("adapter.domain_id must be non-empty.")
        self._adapters[adapter.domain_id] = adapter

    def get(self, domain_id: str) -> IndustrialDomainAdapter:
        if domain_id not in self._adapters:
            raise KeyError(
                f"Unknown industrial domain '{domain_id}'. "
                f"Registered domains: {', '.join(sorted(self._adapters))}"
            )
        return self._adapters[domain_id]

    def list_domains(self) -> Tuple[str, ...]:
        return tuple(sorted(self._adapters.keys()))

    def run_governed_commissioning(
        self,
        domain_id: str,
        bundle: DomainEvidenceBundle,
        provider: Optional[LLMProvider] = None,
        critic_provider: Optional[LLMProvider] = None,
    ) -> DomainCommissioningReport:
        """Executes the full Phase A -> Phase B governed pipeline for any registered vertical."""
        adapter = self.get(domain_id)
        packet = adapter.build_commissioning_packet(bundle)
        register = evaluate_commissioning_packet(packet)

        active_provider = provider or DeterministicGroundedMockProvider()
        orchestrator = CommissioningOrchestrator(
            provider=active_provider,
            critic_provider=critic_provider or DeterministicGroundedMockProvider(),
            specialist_roles=adapter.specialist_roles,
        )
        review = orchestrator.review(register)

        return DomainCommissioningReport(
            domain_id=adapter.domain_id,
            domain_display_name=adapter.display_name,
            core_version=DOMAIN_PORTABILITY_VERSION,
            action_register=register,
            orchestrated_review=review,
        )
