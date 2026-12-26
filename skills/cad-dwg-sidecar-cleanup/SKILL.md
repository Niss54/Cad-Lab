---
name: cad-dwg-sidecar-cleanup
description: Safely sanitize heavy AutoCAD DWG files via headless accoreconsole.exe and AutoLISP on a separate working copy.
---

# Cad-Lab Skill: DWG Sidecar Cleanup

## Rules
- Never overwrite the original authoritative DWG in place.
- Use `integrations/autocad/run_accoreconsole.py` (`sanitize_dwg.scr` + `sanitize_dwg.lsp`) which runs: `AUDIT _Y` → `-PURGE _R * _N` → `-PURGE _A * _N` → `SCALELISTEDIT _R _Y _E` → `QSAVE` on a copied DWG.
- Check `source_modified == False` in the returned JSON report.
