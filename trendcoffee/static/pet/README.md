# Wobnimo Volt fallback renders

Source: https://github.com/Pouryaak/wobnimo, published npm package `wobnimo@0.2.0`.
MIT license: ../licenses/wobnimo-MIT.txt.

The five WebP images are rendered from the kiosk's customized Volt character using
Wobnimo's `snapshot` API (384 CSS pixels, pixelRatio 1, framing 1.05, floor 0,
seed 0.5, and `voltPalette` from `frontend/src/components/pet/volt.ts`).

The chest lamp and housing are removed. The METEK logo is printed directly on the
existing curved body shell, with no board, backing or extra geometry.
`METEKLogo.png` is the original
user-supplied logo, copied from `/tmp/METEKLogo.png`. Regenerate its compact shader
data with `python3 frontend/scripts/generate-pet-logo.py` (requires Pillow).
Wobnimo 0.2 has no image texture API, so `volt.ts` adds the logo to this character's
cached material shader. The print follows the body with normal lighting and
occlusion; facial expressions and animation remain upstream. Snapshot rendering
must import `snapshot` and `volt.ts` through the same module resolver so it uses
the customized shader cache. The fallback images include the same print.

The kiosk passes actual assistant playback states to `Mascot.setState`.
Volt's speaking-mouth animation is synthetic; this integration does not estimate
phonemes or synchronize individual mouth shapes to audio.

# Robot Trend fallback renders

Robot Trend is the owner's green and white "Trend AI" robot (design:
`docs/superpowers/specs/2026-12-02-kiosk-trend-robot-design.md`). Its spec is
`frontend/src/components/pet/trendSpec.ts`; `trend.ts` prints "Trend AI" on the chest and
replaces the engine's screen faces (Volt's set) with Robot Trend's own, in the picture's style:
smooth cyan lines, thin brows, rounded eyes and a half-disc mouth, the picture's face in idle.
These changes are in the kiosk's cached shader only; Volt's poses and motion stay.

`TrendAIText.png` is rendered from Be Vietnam Pro Bold by
`python3 frontend/scripts/generate-trend-text.py` (Pillow), which also writes `trendText.ts`.
The five `trend-<state>.webp` images use the same `snapshot` options as Volt's (384 CSS pixels,
pixelRatio 1, framing 1.05, floor 0, seed 0.5) with `trendPalette`, held 2.2 s instead of 1.5 s
(the engine's first blink starts at about 1.4 s). Regenerate them, and the review turns and
faces in `output/trend-robot/`, with
`.venv/bin/python -I frontend/scripts/render-pet-snapshots.py` from the repository root.
