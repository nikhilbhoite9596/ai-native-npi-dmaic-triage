"""Stamping Press NPI Commissioning Domain Adapter (Vertical #1)."""

from __future__ import annotations

from core.domain_portability import IndustrialDomainAdapter
from engineering.spc import SpecLimits


class StampingDomainAdapter(IndustrialDomainAdapter):
    """Maps automotive sheet-metal stamping commissioning onto the shared core."""

    domain_id = "stamping_press_npi"
    display_name = "Automotive Stamping Press NPI Commissioning"
    specialist_roles = (
        "ProcessPhysicsSpecialist",
        "QualityMetrologySpecialist",
        "NpiLaunchDirectorSpecialist",
    )

    def default_spec(self) -> SpecLimits:
        return SpecLimits(
            parameter_name="blanking_burr_height",
            unit="mm",
            lsl=0.0,
            usl=0.15,
            target=0.05,
        )
