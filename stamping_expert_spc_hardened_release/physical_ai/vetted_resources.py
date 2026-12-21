"""Vetted 2025-2026 Industry Physical AI, Manufacturing AI & Safety Standards Registry."""

from typing import Dict, List

VETTED_PHYSICAL_AI_STACK: List[Dict[str, str]] = [
    {
        "id": "nvidia_cosmos_omniverse_dsx",
        "name": "NVIDIA Cosmos + Omniverse DSX Blueprint + Isaac Lab-Arena + IGX Thor",
        "category": "world_model_and_digital_twin",
        "vetted_date": "2026-12",
        "source_url": "https://blogs.nvidia.com/blog/gtc-2026-virtual-worlds-physical-ai/",
        "capability": "Open world foundation models (Nano/Super/Ultra 4B-14B), Cosmos Guardrails, factory digital twins, and edge functional safety.",
    },
    {
        "id": "nvidia_physicsnemo",
        "name": "NVIDIA PhysicsNeMo (Apache 2.0)",
        "category": "physics_ai_surrogate",
        "vetted_date": "2026-12",
        "source_url": "https://developer.nvidia.com/physicsnemo",
        "capability": "PyTorch Physics-ML (FNO, MeshGraphNet GNN, physicsnemo.sym PDE residuals, Diffusion) for near-real-time engineering surrogates.",
    },
    {
        "id": "deepmind_gemini_robotics_2_5",
        "name": "Google DeepMind Gemini Robotics 2.5",
        "category": "vla_robotics",
        "vetted_date": "2026-12",
        "source_url": "https://deepmind.google/blog/gemini-robotics-2-5-accelerates-real-world-physical-intelligence/",
        "capability": "Generalist physical intelligence for real-world robotic dexterity, reliability, and safe human collaboration.",
    },
    {
        "id": "physical_intelligence_pi0_recap",
        "name": "Physical Intelligence pi0 / pi0.5 / pi*0.6 + Recap (openpi Apache 2.0)",
        "category": "vla_robotics",
        "vetted_date": "2026-12",
        "source_url": "https://www.insidedeeptech.com/physical-intelligence-pi0-robot-foundation-model-full-guide/",
        "capability": "3.3B VLA flow-matching policy + Recap RL from autonomous experience and expert corrections.",
    },
    {
        "id": "autoform_ornl_lightmat_surrogate",
        "name": "AutoForm Forming R26 + ORNL / USCAR LightMAT AI Stamping Surrogate",
        "category": "physics_ai_surrogate",
        "vetted_date": "2026-12",
        "source_url": "https://www.lightmat.org/assets/awarded-projects/TechReport-AI-Enabled_Metal_Stamping_USAMP_ORNL_2024-v2.pdf",
        "capability": "Neural surrogate trained on AutoForm stamping physics predicting splits, wrinkles, draw-in, springback (6.4% full-test MAPE).",
    },
    {
        "id": "siemens_digital_twin_composer",
        "name": "Siemens Digital Twin Composer & Industrial Copilot (Xcelerator)",
        "category": "industrial_digital_twin",
        "vetted_date": "2026-12",
        "source_url": "https://news.siemens.com/en-us/siemens-unveils-technologies-to-accelerate-the-industrial-ai-revolution-at-ces-2026/",
        "capability": "Physics-accurate 3D plant digital twins with Omniverse libraries + generative PLC/SCADA copilot.",
    },
    {
        "id": "iso_10218_2025",
        "name": "ISO 10218:2025 & ANSI R15.06-2025",
        "category": "robot_safety_and_cybersecurity",
        "vetted_date": "2026-12",
        "source_url": "https://iautomation.com/how-iso-102182025-is-changing-collaborative-robot-safety/",
        "capability": "Integrates ISO/TS 15066 Power & Force Limiting validation and mandatory robot cybersecurity into industrial robot safety.",
    },
    {
        "id": "opc_ua_2025_isa95_nist",
        "name": "OPC UA (2025 Rev) + ISA-95 + NIST 2026 AI Manufacturing Validation",
        "category": "interop_and_governance",
        "vetted_date": "2026-12",
        "source_url": "https://standards.iteh.ai/articles/blog/manufacturing-engineering/opc-ua-standards-manufacturing-dec-2025",
        "capability": "Standardized StateMachine/aggregate telemetry, MOM-to-ERP models, and progressive autonomy governance.",
    },
]


def verify_resource_vetted(resource_id: str) -> bool:
    return any(r["id"] == resource_id and r.get("source_url", "").startswith("https://") for r in VETTED_PHYSICAL_AI_STACK)
