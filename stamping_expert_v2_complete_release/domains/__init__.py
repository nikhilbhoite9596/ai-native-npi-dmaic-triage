"""Industrial Domain Adapters plugged into the shared Phase A/B/C commissioning core."""

from core.domain_portability import DomainRegistry
from domains.datacenter_cooling_adapter import DataCenterCoolingDomainAdapter
from domains.stamping_adapter import StampingDomainAdapter


def build_default_domain_registry() -> DomainRegistry:
    """Returns a DomainRegistry pre-loaded with all verified industrial verticals."""
    registry = DomainRegistry()
    registry.register(StampingDomainAdapter())
    registry.register(DataCenterCoolingDomainAdapter())
    return registry


__all__ = [
    "DataCenterCoolingDomainAdapter",
    "StampingDomainAdapter",
    "build_default_domain_registry",
]
