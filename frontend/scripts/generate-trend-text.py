"""Render Robot Trend's "Trend AI" chest text and pack it for the Wobnimo shader.

Run with system Python + Pillow: python3 frontend/scripts/generate-trend-text.py
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from shader_image import pack_shader_image

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "node_modules/@fontsource/be-vietnam-pro/files/be-vietnam-pro-latin-700-normal.woff"
TEXT = "Trend AI"

# Draw large, then shrink: the edges keep a smooth alpha ramp at 128 px.
font = ImageFont.truetype(str(FONT), 160)
left, top, right, bottom = font.getbbox(TEXT)
image = Image.new("RGBA", (right + 40, bottom + 40), (255, 255, 255, 0))
ImageDraw.Draw(image).text((20, 20), TEXT, font=font, fill=(255, 255, 255, 255))
image = image.crop(image.getbbox())
image.thumbnail((128, 32), Image.Resampling.LANCZOS)
image.save(ROOT / "public/pet/TrendAIText.png")
shader = pack_shader_image(
    image,
    "sampleTrendText",
    "trendTextShader",
    "public/pet/TrendAIText.png",
    script="scripts/generate-trend-text.py",
    note="Four-bit palette pixels print the text on the chest without a texture API.",
)
(ROOT / "src/components/pet/trendText.ts").write_text(shader)
