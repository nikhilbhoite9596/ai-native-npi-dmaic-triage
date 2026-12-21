"""EV Battery Electrode Coating Commissioning Domain Adapter (Vertical #3).

Proves N-domain architectural portability across three distinct physical-world
industrial sectors (Automotive Stamping + AI Data Center Liquid-Cooling CDU +
EV Battery Electrode Coating) running on the exact same SPC, fail-closed
commissioning register (`action_register.v1`), Evidence Graph, Audit Ledger,
multi-agent orchestration (`orchestrated_review.v1`), and Deterministic Critic
with zero duplicated core code.
"""

from __future__ import annotations

from core.domain_portability import IndustrialDomainAdapter
from engineering.spc import SpecLimits


class BatteryCellDomainAdapter(IndustrialDomainAdapter):
    """Maps EV lithium-ion electrode coating thickness commissioning onto the shared core."""

    domain_id = "ev_battery_cell_formation"
    display_name = "EV Battery Electrode Coating & Formation Commissioning"
    specialist_roles = (
        "ElectrochemistryProcessSpecialist",
        "CellMetrologyQualitySpecialist",
        "GigafactoryLaunchDirectorSpecialist",
    )

    def default_spec(self) -> SpecLimits:
        # Wet/dry anode electrode coating thickness envelope (micrometers)
        return SpecLimits(
            parameter_name="anode_coating_thickness_um",
            unit="um",
            lsl=115.0,
            usl=135.0,
            target=125.0,
        )
