# Loss-Aware Intelligent CAD Interoperability Platform — PRD

**Author:** niss  
**Repository:** `https://github.com/Niss54/Cad-Lab`  
**Status:** Core milestone implemented in `interop/`, `api/interop.py`, `ui/src/interop/`

---

## 1. Research Goal

Move beyond naive **"file open success"** to **Data Fidelity, Loss Prediction, and Design Intent Verification** across heterogeneous CAD tools.

Core research question:
> Can a CAD interoperability system predict, preserve, reconstruct (with explicit provenance), and verify engineering information across different CAD applications instead of merely translating file geometry?

---

## 2. Explicit Technical Corrections Enforced in Code

1. **`openNURBS` is a 3DM read/write toolkit, not a full solid-modeling kernel.** Reflected in `NATIVE_FORMATS[".3dm"]`.
2. **STEP AP242 does NOT guarantee feature history or universal semantic PMI preservation.** Target translator capability varies per app; PMI presence without XDE/NIST verification is tagged `unverified`.
3. **Parasolid XT is strong for same-kernel exchange, not error-free unconditionally.** Schema version compatibility still matters.
4. **IGES should not be declared universally dead.** STEP AP242 is preferred for solids, while IGES remains a legacy surface-only fallback.
5. **DWG `AC1032` (2018–2027) and DXF `R2000` are NOT universal defaults.** Routing depends on the destination AutoCAD release version.
6. **Volume/surface-area equality alone does NOT prove geometric equivalence.** Every `FidelityReport` carries this caveat explicitly.
7. **Reconstructed/inferred features or IDs are never labeled as original native design intent.**
8. **Proprietary native formats require licensed SDKs/APIs.** No zero-license universal claim is made.

---

## 3. Modules & CLI

- `interop/router.py` — `detect_format()`, `recommend_route()`, `preflight_compatibility()`.
- `interop/ir.py` — `CanonicalCadIR`, `build_ir_from_file()` (provenance, units, geometry, topology, assembly, parametric features, PMI signals, persistent ID map).
- `interop/validator.py` — `validate_fidelity()`, `check_round_trip()`, `LossLedgerEntry` (`preserved` / `modified` / `lost` / `reconstructed` / `unverified` / `not_applicable`).
- `interop/cli.py` + `interop/__main__.py` — `python -m interop {inspect,route,preflight,compare,roundtrip}`.
- `api/interop.py` — mounted at `/interop/*` (`/route`, `/preflight`, `/inspect`, `/compare-samples`).
- `ui/src/interop/` — **Interop** tab inside `ui/src/App.tsx`.

---

## 4. Phased Roadmap

1. **Completed:** Multi-CAD format/version detection, intent & target-version router, preflight compatibility predictor, Canonical CAD-IR, Information Loss Ledger, round-trip checker, REST API, UI tab, and unit tests.
2. **Next:** Wire OCCT XDE + NIST STEP File Analyzer validation outputs into `interop/ir.py` and `interop/validator.py`.
3. **Future R&D:** Confidence-calibrated B-Rep feature recognition (always tagged `origin="reconstructed_ai"` and gated by human approval).
