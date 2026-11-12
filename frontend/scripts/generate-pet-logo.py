"""Pack the chest logo for Wobnimo 0.2, which has no image texture API.

Run with system Python + Pillow: python3 frontend/scripts/generate-pet-logo.py
"""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
image = Image.open(ROOT / "public/pet/METEKLogo.png").convert("RGBA")
image = image.crop(image.getbbox())
image.thumbnail((128, 40), Image.Resampling.LANCZOS)
image = image.quantize(colors=16, method=Image.Quantize.FASTOCTREE)
width, height = image.size
pixels = image.tobytes()
words = [
    sum(value << (4 * j) for j, value in enumerate(pixels[i : i + 8]))
    for i in range(0, len(pixels), 8)
]
palette = image.getpalette("RGBA")


def linear(value):
    value /= 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


colors = [
    ", ".join([*(f"{linear(c):.6f}" for c in palette[i : i + 3]), f"{palette[i + 3] / 255:.6f}"])
    for i in range(0, 64, 4)
]
shader = f"""// Generated from public/pet/METEKLogo.png by scripts/generate-pet-logo.py.
// Four-bit palette pixels keep the logo attached to the body without a texture API.
export const metekLogoShader = `
vec4 sampleMetekLogo(vec2 uv) {{
  const uint pixels[{len(words)}] = uint[](
{",\n".join("    " + ", ".join(f"{v}u" for v in words[i : i + 8]) for i in range(0, len(words), 8))}
  );
  const vec4 palette[16] = vec4[](
{",\n".join("    vec4(" + c + ")" for c in colors)}
  );
  ivec2 xy = ivec2(clamp(uv, 0.0, 0.99999) * vec2({width}.0, {height}.0));
  int index = xy.y * {width} + xy.x;
  uint color = (pixels[index / 8] >> uint((index % 8) * 4)) & 15u;
  return palette[int(color)];
}}
`
"""
(ROOT / "src/components/pet/metekLogo.ts").write_text(shader)
