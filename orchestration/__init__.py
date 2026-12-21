"""Phase B Multi-Agent Orchestration & Provider-Agnostic LLM Layer.

Consumes the frozen Phase A `action_register.v1` contract without modifying any
deterministic physics or SPC calculations.
"""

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
    "CommissioningOrchestrator",
    "CriticFinding",
    "CriticReview",
    "DeterministicGovernanceCritic",
    "DeterministicGroundedMockProvider",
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
    "create_provider",
    "extract_grounded_context",
]
