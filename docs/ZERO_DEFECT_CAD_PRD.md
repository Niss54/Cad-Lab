# Zero-Defect CAD Verification Stack — PRD & Research Mapping

**Author:** niss  
**Repository:** `https://github.com/Niss54/Cad-Lab`  
**Status:** 4-layer deterministic & physics-aware foundation implemented in `verify/`, `api/verify.py`, `ui/src/verify/`, and `.github/workflows/cad-ci.yml`

---

## Research-to-Code Mapping

| Layer | Research Principle | Implemented Module |
|---|---|---|
| **1. Units, Precision & Standards** | Pint-style dimensional safety, Illustrator 72→96 DPI SVG trap, PDF cubic Bézier arc error, DXF R12 `$INSUNITS` check, Creo Relative Accuracy drift, ASME Y14.5-2018 vs ISO GPS audit, Euler-Poincaré check | [verify/units_precision.py](file:///c:/Users/nisha/OneDrive/Documents/Downloads/Caliper/verify/units_precision.py) |
| **2. Constraints & Formal Isolation** | Oriented Matroid chirality lock (`+1/-1`), two-circle branch solver, deletion-based Minimal Unsatisfiable Core (MUC) + MSS, parametric boundary fuzzer | [verify/constraints.py](file:///c:/Users/nisha/OneDrive/Documents/Downloads/Caliper/verify/constraints.py) |
| **3. Physics-Aware Fit & Tolerance** | ISO 286-2 Ø25/Ø50 fits, Worst-Case / RSS / Bender 1.5× / shifted-mean & uniform Monte Carlo DPMO, GD&T Virtual Condition & Bonus Tolerance, differential thermal expansion, DIN 7190 roughness flattening + Lamé press-fit, simplified SMS lever clash | [verify/physics_fit.py](file:///c:/Users/nisha/OneDrive/Documents/Downloads/Caliper/verify/physics_fit.py) |
| **4. Hardware CI/CD & Abstention** | CADCLAW-style exit codes (`0=PASS, 1=FAIL, 2=WARN, 3=ERROR`), BOM parity check, hidden adversarial thermal perturbation check (anti-in-loop-overfitting), P–C–C abstention states (`NEEDS_EVIDENCE`, `NEEDS_RULE_REVIEW`, etc.) | [verify/ci_gates.py](file:///c:/Users/nisha/OneDrive/Documents/Downloads/Caliper/verify/ci_gates.py) & `.github/workflows/cad-ci.yml` |

## Honest Scope Notes
- `verify/` uses zero external dependencies (pure Python 3.12 stdlib) so it runs identically in local dev, CI, and headless environments.
- Optional heavy solvers (`z3-solver`, `dReal`, `cvc5`, `Gmsh`/`Elmer`, `PolitoCAT`) are future plug-in upgrades; `find_muc_linear()` provides exact deletion-based MUC isolation on bound constraints today without mocking Z3.
- AI agents remain *proposal generators only*; deterministic kernels & physics gates hold final release authority.
