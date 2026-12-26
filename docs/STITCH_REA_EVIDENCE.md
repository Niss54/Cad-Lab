# Google Stitch UI Audit & `morluto/rea` Evidence Notes

**Date:** 2026-12-27  
**Target inspected:** `https://stitch.google.com/` (`HTTP 200`, `<title>Stitch - Design with AI</title>`)  
**Reference RE toolkit:** `https://github.com/morluto/rea` (`rea-agents`, MIT License)

---

## 1. Real Evidence Extracted from `https://stitch.google.com/`

### Shell & Architecture
- The outer `stitch.google.com` page is a thin Angular shell (`<appcompanion-root>`) embedding the app inside a full-viewport cross-origin `<iframe>` (`https://app-companion-430619.appspot.com/`).

### Extracted Design Tokens (Outer Shell CSS + Visual Audit at `1440×900`)
- **Canvas background:** `#191a1f` (warm charcoal-obsidian)
- **Elevated surface / modal:** `#202124`–`#26272c`
- **Hairline border:** `#404040` (`1px solid`)
- **Modal corner radius:** `24px` (`rounded-3xl`)
- **Primary text:** `#f1f3f4` / `#ffffff`
- **Primary button:** High-contrast off-white pill (`#f1f3f4` background, `#191a1f` dark text)
- **Secondary button:** Dark-gray pill (`#26272c` background, `#f1f3f4` text)
- **Typography:** `Google Sans` / `Google Sans Text` (400/500/700), `line-height: 1.35`, compact `13px–14px` pro-tool scale
- **Floating banner:** Bottom `"Stitch Agent"` banner with subtle teal/blue border glow and `"Try it →"` pill button

---

## 2. How Cad-Lab Adapted These Tokens
- [ui/src/index.css](file:///c:/Users/nisha/OneDrive/Documents/Downloads/Caliper/ui/src/index.css) — Switched global dark-only tokens to `#191a1f` / `#202124` / `#26272c` / `#404040` / `#f1f3f4` / `#8ab4f8`.
- [ui/src/stitch/StitchLanding.tsx](file:///c:/Users/nisha/OneDrive/Documents/Downloads/Caliper/ui/src/stitch/StitchLanding.tsx) — Off-white pill primary CTAs, `#202124` chips with `#404040` borders, and floating **`Cad-Lab Agent · Try it →`** banner.
- [ui/src/stitch/AuthModal.tsx](file:///c:/Users/nisha/OneDrive/Documents/Downloads/Caliper/ui/src/stitch/AuthModal.tsx) — `rounded-3xl` `#202124` modal with `#404040` border & off-white pill submit button.
- [ui/src/stitch/StitchStudio.tsx](file:///c:/Users/nisha/OneDrive/Documents/Downloads/Caliper/ui/src/stitch/StitchStudio.tsx) — Matching `#191a1f` canvas, **right-side AI Architect chat sidebar**, and **VS Code–style double-click inline mini chat agent** on every element.

---

## 3. Honest Limitations Recorded
- `stitch.google.com` hosts its inner workspace inside a cross-origin iframe (`app-companion-430619.appspot.com`) gated by a welcome/terms modal (`Go Back` / `Continue`). We did **not** accept the modal or bypass cross-origin isolation.
- `morluto/rea` (`rea-agents`) was inspected for its evidence-based reverse-engineering approach (report exact observed tokens AND limits); no proprietary Google Stitch code was copied.
