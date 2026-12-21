---
name: spc-nelson-eval
description: One-sided Ppu, two-sided Cpk, and Nelson Rules 2 & 3 for stamping process stability.
---
# SPC & Nelson Trend Evaluation
- For stamping thinning (%) with an upper spec limit (USL) and physical floor at 0%, compute one-sided `Ppu = (USL - mean) / (3 * s)` rather than symmetric `Cpk`.
- Flag Nelson Rule 2 when >= 9 consecutive points fall on the same side of the mean.
- Flag Nelson Rule 3 when >= 6 consecutive points strictly increase or decrease (monotonic wear/thermal drift).
- Require `n >= 30` consecutive parts for production PPAP capability claims.
