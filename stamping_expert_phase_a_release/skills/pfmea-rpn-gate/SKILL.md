---
name: pfmea-rpn-gate
description: AIAG-VDA PFMEA Severity 9-10 hard stop for safety, regulatory, crane, furnace, and laser hazards.
---
# AIAG-VDA PFMEA Safety Gate
- Any failure mode with Severity >= 9 (press collision interlock unverified, crane tandem-lift overload, hot-stamping furnace/hydrogen hazard, Class-4 laser interlock fault, crash-structure martensite loss) triggers an immediate `CRITICAL_BLOCK`.
- No autonomous execution or CapEx optimization may override a Severity 9-10 block.
