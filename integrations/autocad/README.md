# AutoCAD Integration (`.lsp` / `.scr` / `accoreconsole.exe` / `.NET`)

This folder provides the ready-to-use AutoCAD sidecar integration for heavy 2D DWG sanitization and read-only profiling:

- `sanitize_dwg.lsp` — AutoLISP routine running `AUDIT`, `-PURGE` (RegApps + All), and `SCALELISTEDIT` reset.
- `sanitize_dwg.scr` — Headless AutoCAD Core Console script invoking `sanitize_dwg.lsp`.
- `run_accoreconsole.py` — Safe Python wrapper that **always copies the source DWG** to a separate output path before invoking `accoreconsole.exe` so the authoritative drawing is never mutated in place.
- `CadLabPerfPlugin.cs` — AutoCAD `.NET` diagnostic plugin (`CADLAB_PROFILE`) emitting a read-only JSON entity report.

## Requirements
- Licensed **AutoCAD** desktop install (provides `accoreconsole.exe`) or set `ACCORECONSOLE_PATH`.
- Visual Studio / **.NET SDK** with `AcCoreMgd.dll`, `AcDbMgd.dll`, `AcMgd.dll` to compile `CadLabPerfPlugin.cs`.
