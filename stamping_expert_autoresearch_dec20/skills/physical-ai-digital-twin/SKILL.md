---
name: physical-ai-digital-twin
description: Vetted Physical AI, PhysicsNeMo surrogates, VLA robotics, and ISO 10218:2025 safety/cyber gates.
---
# Physical AI & Industrial Digital Twin Governance
- Only invoke resources registered and source-verified in `physical_ai/vetted_resources.py`.
- Enforce ISO 10218:2025 & ANSI R15.06-2025 Power & Force Limiting (PFL) validation and robot cybersecurity integrity checks before any autonomous press-cell or laser-cell robot motion.
- Gate Physics-AI surrogate predictions (PhysicsNeMo / AutoForm-ORNL) when surrogate residual/MAPE exceeds 8.0% or when structural martensite/split risk is predicted.
