---
name: cad-technical-sheets
description: Generate A3/A4 technical drawing sheets with borders, title block, layer legend, and room schedules ready for PDF printing.
---

# Cad-Lab Skill: Technical Drawing Sheets & PDF Output

## Workflow
1. Validate the active drawing (`cad_validate_drawing`).
2. Call `cad_export_sheet_svg(out_svg="...", sheet="A3")`.
3. Open the SVG in any browser or headless Chromium to print/export to **PDF** without cubic Bézier tolerance loss for display documentation.
4. For precision CNC/laser cutting, NEVER generate toolpaths from PDF cubic Bézier arcs — check error first with `cad_verify_bezier_error` and ship DXF R2000+ / STEP AP242.
