# Caliper frontend — viewport-first design A
Reference: caliper-blender-layout-a.png

Decision: This is the user's selected direction. It supersedes the earlier DESIGN.md based on the narrower, three-column CAD concept. Do not combine the old 59%-width viewport layout with this one. The viewport-first geometry here is the primary requirement.

## 1. The result to build
A light, conventional CAD workspace with the grid and 3D model taking most of the screen. Blender's screen-space allocation is the layout reference: a large continuous viewport, tools at its edges, a narrow scene/properties area on the right, and a shallow proposal strip along the bottom. Caliper's local generation and verification features live inside that familiar editor shell.
The design should feel like software for inspecting an actual CAD part. The generated stand is a small, neutral shaded solid at the center. The device twin is hidden by default and available through the scene list. Avoid a detailed device render, dashboard cards, decorative AI graphics, and a large permanent feature tree.

## 2. Handoff scope and product truth
Implement frontend only. Keep existing backend code, API routes, request/response shapes, WebSocket events, CAD grammar, checks, device data, run lifecycle, and runtime configuration intact. Inspect the current frontend and map its actual capabilities into this layout before coding.
Preserve: target device selection, multiline design brief, designer count, Warm up where currently supported, Run, proposal selection/status, 3D viewer, device twin and keep-out visibility, check reports, STL export for eligible proposals, Results/replay navigation, and real hardware telemetry. A pictured control must not become a fake button. The image's model, candidate names, check outcomes, telemetry, Save/Share controls, "Object Mode," and some tool icons are illustrative. Show them only if the real application supports them, using real data. GX10 is the compute host, not the target device.

## 3. Frame geometry — 1672 × 941 reference
| Area | Approximate bounds in reference | Required implementation behavior |
|---|---|---|
| Document header | x 0–1672, y 0–46 | 46–50 px high. Caliper, document/run name, supported global actions. |
| 3D viewport | x 0–1328, y 47–775 | ~79.4% of frame width. One continuous grid, without a permanent left pane. |
| Scene list, right top | x 1329–1672, y 47–219 | ~172 px high. Short object/overlay hierarchy and visibility controls. |
| Caliper inspector, right lower | x 1329–1672, y 219–893 | Run inputs and checks in one independently scrollable 343 px pane. |
| Proposal strip | x 0–1328, y 776–893 | ~117 px high, below viewport only; one horizontal row. |
| Status bar | x 0–1672, y 893–941 | ~48 px high across the frame. |
At desktop width, the viewport gets at least 78% of available width, with the right side capped at 22% and preferably around 18–20%. Implement the inspector as clamp(296px, 20vw, 344px) where space permits. The viewport fills the remaining width. The grid must occupy at least 75% of the height below the document header before the shallow proposal/status strips are counted. No page-level horizontal scrollbar. Keep the viewport prominent even when content is empty.
The stand in the reference occupies only about 18% of viewport width and 25–30% of viewport height. Use fit-to-view and a sensible camera distance so the object has generous navigable space around it. The grid is the visual field; the model remains the visual subject.
Responsive reflow:
- ≥1280 px: keep the large viewport, narrow right stack, proposal strip, and status bar visible together. Right pane may resize between 296 and 360 px, never taking more than 22% of width.
- 1024–1279 px: right pane defaults to 296 px. Compact its control labels, let its contents scroll, and keep proposal thumbnails in their own horizontal scroll region. Do not shrink the viewport by adding a left tree.
- 768–1023 px: scene and Caliper areas become one toggleable right drawer. The viewport remains full height and at least 70% wide while the drawer is open. Proposal strip may collapse to a selected-candidate bar.
- <768 px or 200% zoom: show a full-width viewport with separate Scene, Brief, Checks, and Proposals drawers/tabs. All core actions remain reachable by keyboard and touch; avoid microscopic fixed columns.

## 4. Exact visual tokens for implementation
These values are specified CSS targets rationalized from the raster reference. Use these values consistently; do not derive a new palette, add gradients, or mix in a dark theme for this design.
--canvas #F6F8FA (full 3D work area); --chrome #FCFDFF (header, viewport controls, status); --panel #F7F8FA (narrow right scene and Caliper panes); --surface #FFFFFF (inputs, thumbnail backgrounds, popovers); --ink #202B38 (primary labels and icons); --secondary #536170 (descriptions, less important values); --muted #7B8793 (hidden/disabled text only); --divider #DDE2E8 (1 px pane and row separators); --field-border #CED6DF (inputs, unselected thumbnails); --blue #137BFD (selected tool, selected model edge, active tab, selection outline); --blue-text #095DBF (blue text on pale surfaces); --blue-soft #E5EFFD (selected scene row, subtle hover/active fill); --success #16834A; --warning #B76A00; --error #C9353E (status text/icons, always with a text label).
Color budget: surfaces and grid remain near-white; blue covers less than 5% of the frame. Status colors appear only when actual states warrant them. No purple, neon, teal branding, colored cards, or large filled action blocks.
Grid, model, opacity, and depth:
- Grid base: --canvas; minor grid lines rgba(89, 111, 134, 0.10) at 1 CSS px, major lines rgba(89, 111, 134, 0.16). Fade with distance/perspective. Avoid a heavy graph-paper pattern.
- World axes: red rgba(236, 86, 95, 0.55) and green rgba(54, 164, 80, 0.55), 1 px. The axis colors are CAD orientation aids, not brand accents.
- Model: opaque CAD material, base face #B9BEC3, highlight #D5D9DD, recessed face #9CA4AA, edges #4D555E at about 1 px. Use simple ambient occlusion for form; no photoreal reflection or dramatic shadow.
- Selected edge: #137BFD, 2 px. Selection should affect the relevant edge/body only, not flood the entire viewport.
- Device twin when toggled on: fill rgba(113, 139, 164, 0.06) and outline rgba(70, 101, 132, 0.30). Keep-outs use transparent fill and a 1 px dashed outline. Hidden by default in a populated part view.
- All chrome panels and inputs are 100% opaque. No glass/blur/translucent UI. Panel shadows are zero. Popovers may use 0 4px 14px rgba(32, 43, 56, 0.12).

## 5. Type, spacing, and controls
- Font: Inter, Arial, system-ui, sans-serif; system fallback is acceptable. UI labels 13–14 px with 18–20 px line height. Pane headings 15 px/22 px semibold. Document title 16 px/24 px medium. Status text 12 px/16 px. Numeric telemetry may use tabular figures. Avoid decorative type or all-caps microcopy.
- Spacing: 4 px unit. 8 px icon-to-label gap; 12 px related-control gap; 16 px panel padding; 20 px between inspector sections. All pane dividers are 1 px.
- Corners: 0 px on viewport and panes; 4 px on controls, thumbnail tiles, and popovers. No pills. Do not use card shadows for routine content.
- Icon family: one coherent outline set, 18–20 px glyphs at 1.5–1.75 px stroke. Icon-only buttons need accessible names and tooltips. Toolbar targets at least 36 × 36 px.
- Motion: 120–180 ms for hover/selection/drawer feedback only. No ambient animation, 3D fly-through on page load, or staged reveals. Respect reduced motion.
- Focus: visible 2 px blue focus ring with 2 px offset. Maintain WCAG 2.2 AA text contrast; use --blue-text rather than --blue for small blue text on white.

## 6. Layout details by area
Header and viewport controls: One short document header, then controls inside the viewport. Top-left canvas controls occupy a shallow row: actual view/selection modes only. The left vertical rail floats ~16 px from the edge and is about 48–52 px wide. Include only supported actions. Upper-right canvas holds the view cube. "Object Mode" is renamed or omitted unless Caliper truly has modes. No wide CAD ribbon and no toolbar spanning the inspector.
Right scene list: ordinary scene-tree rows for selected part, device twin, and port keep-outs. Selection and visibility are separate actions. One selected row with --blue-soft; hidden rows use --muted plus a clear hidden-eye icon. Populate from real loaded objects, not imagined feature history. About one quarter of the right column's height.
Right Caliper inspector: one selected "Caliper" tab and optional Settings tab only if settings exist. Target device, multiline task brief, designer count, Warm up (if present), and Run stay in this pane. A numeric stepper is fine instead of a slider. The Run button is moderate, about 40–44 px tall, blue outline on white.
Checks are rows beneath Run: fit, port clearance, stability, printability, plus any real check returned by the backend. Each row has category, state icon+word, and an expand control for measured details and repair history. Do not render outcomes until the selected real candidate reports them. Initial state is neutral "Not checked" or "Waiting." Preserve run input while switching candidates.
Central 3D viewport: the grid is continuous from the inner toolbar to the right inspector. No boxed viewer card, decorative canvas caption, hero headline, or large monitor. Default to isometric shaded-with-edges. Drag to orbit, wheel to zoom, explicit Fit action, keyboard-accessible alternatives. A selected proposal updates the mesh, camera fit when appropriate, scene list, and checks together. For an empty run, show a concise in-canvas prompt while keeping the grid visible.
Proposal strip: shallow (~117 px) and attached only to the viewport. ~6 variants across the reference width. Each tile: tiny CAD thumbnail, short name/index, factual status; selected tile has a 2 px blue border. No large nested cards. On smaller screens, scroll within the strip. Keyboard selection; status readable without color. If previews are unavailable, use a consistent part glyph and real text; never fabricate a different mesh.
Status bar: 44–48 px; connection, CPU/GPU/token/check readings where available, elapsed time if supported, and units. Unknown values are an em dash. Reserve value widths so updates don't jitter. Quiet and secondary; no dashboard cards. Errors as text near the affected state.

## 7. Required states and acceptance checks
Design within the same shell: pre-run/empty, warming up, generating, checking, passed, failed, candidate selected, STL unavailable, STL ready, disconnected, replay/results, loading mesh, long device names/prompts. The viewport remains dominant in every state. An approximate twin keeps a visible accuracy qualifier; no "guaranteed fit" wording follows from approximate geometry.
Before accepting: at ~1672 × 941 compare with the reference (viewport ~80% width, right stack ~20%, no left permanent tree); all major regions visible without page scroll; model modest in scale, CAD-shaded, twin hidden by default; all listed features still work through existing contracts; no pictured result, device, tool, save/share control, or telemetry value appears merely because it's in the reference; check narrow laptop width, keyboard focus, 200% zoom, longer labels, empty/loading/failure states; no horizontal page scrollbar or overflowing toolbar; backend, schemas, grammar, API unchanged. Report frontend files changed and any omitted image details.

## 8. Explicit exclusions
No prior three-column 59% viewport, permanent left feature tree, dark theme, large device render, giant model, decorative AI graphics, glowing outlines, floating dashboard cards, gradient controls, or invented CAD editing commands. The narrow right pane is not a second wide page. The grid owns the screen.
