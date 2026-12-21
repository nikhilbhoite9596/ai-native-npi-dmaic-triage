"""Phase B + Stage 3 Multi-Agent Orchestration, Structured Claim Validation & LLM Adapter Layer.

Consumes the frozen Phase A `action_register.v1` contract without modifying any
deterministic physics or SPC calculations.
"""

from orchestration.claim_validator import (
    CLAIM_VALIDATOR_VERSION,
    ClaimValidationIssue,
    EngineeringClaim,
    convert_unit_value,
    extract_authoritative_parameters,
    validate_engineering_claims,
)
from orchestration.llm_adapter import (
    AdversarialFaultInjectionProvider,
    AnthropicAdapter,
    DeterministicGroundedMockProvider,
    GeminiAdapter,
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    OpenAIAdapter,
    ProviderConfig,
    create_provider,
)
from orchestration.multi_agent import (
    ORCHESTRATION_MODULE_VERSION,
    ORCHESTRATION_SCHEMA_VERSION,
    CommissioningOrchestrator,
    CriticFinding,
    CriticReview,
    DeterministicGovernanceCritic,
    GovernedOrchestrationResult,
    GroundedClaim,
    SpecialistProposal,
    extract_grounded_context,
)

__all__ = [
    "AdversarialFaultInjectionProvider",
    "AnthropicAdapter",
    "CLAIM_VALIDATOR_VERSION",
    "ClaimValidationIssue",
    "CommissioningOrchestrator",
    "CriticFinding",
    "CriticReview",
    "DeterministicGovernanceCritic",
    "DeterministicGroundedMockProvider",
    "EngineeringClaim",
    "GeminiAdapter",
    "GovernedOrchestrationResult",
    "GroundedClaim",
    "LLMProvider",
    "LLMProviderError",
    "LLMRequest",
    "LLMResponse",
    "ORCHESTRATION_MODULE_VERSION",
    "ORCHESTRATION_SCHEMA_VERSION",
    "OpenAIAdapter",
    "ProviderConfig",
    "SpecialistProposal",
    "convert_unit_value",
    "create_provider",
    "extract_authoritative_parameters",
    "extract_grounded_context",
    "validate_engineering_claims",
]
