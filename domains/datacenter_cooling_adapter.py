"""AI Data Center Liquid-Cooling CDU Commissioning Domain Adapter (Vertical #2).

Proves Phase C architectural portability: an entirely different physical-world
industrial domain (direct-to-chip liquid cooling Coolant Distribution Unit
thermal commissioning) runs on the exact same SPC, fail-closed commissioning
register (`action_register.v1`), multi-agent orchestration (`orchestrated_review.v1`),
and independent Deterministic Governance Critic with zero duplicated core code.
"""

from __future__ import annotations

from core.domain_portability import IndustrialDomainAdapter
from engineering.spc import SpecLimits


class DataCenterCoolingDomainAdapter(IndustrialDomainAdapter):
    """Maps AI data center liquid-cooling CDU thermal commissioning onto the shared core."""

    domain_id = "datacenter_cdu_commissioning"
    display_name = "AI Data Center Liquid-Cooling CDU Thermal Commissioning"
    specialist_roles = (
        "ThermalHydraulicsSpecialist",
        "FacilityCommissioningSpecialist",
        "DataCenterOpmSpecialist",
    )

    def default_spec(self) -> SpecLimits:
        # Secondary loop supply coolant temperature envelope (degrees C)
        return SpecLimits(
            parameter_name="cdu_supply_temp_c",
            unit="C",
            lsl=20.0,
            usl=32.0,
            target=25.0,
        )
