---
name: cad-physics-verify
description: Run ISO 286-2 fit checks, differential thermal expansion, DIN 7190/Lame press-fit analysis, PDF Bezier arc error checks, and Hardware CI/CD gates.
---

# Cad-Lab Skill: Physics & CI Verification

## Tools
- `cad_verify_physics_fit(nominal_mm, shaft_class, delta_t_k)` — checks slip risk & roughness-adjusted holding force.
- `cad_verify_bezier_error(radius_mm)` — verifies whether PDF arc approximation breaks CNC (`±0.01 mm`) or laser (`±0.05 mm`) tolerances.
- `cad_verify_ci_gates(path)` — runs deterministic PR gates + hidden adversarial thermal perturbation check.
- AI agents propose fixes only; deterministic kernels and physics gates hold release authority.
