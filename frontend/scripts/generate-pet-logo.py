"""Pack the chest logo for Wobnimo 0.2, which has no image texture API.

Run with system Python + Pillow: python3 frontend/scripts/generate-pet-logo.py
"""

from pathlib import Path

from PIL import Image
from shader_image import pack_shader_image

ROOT = Path(__file__).resolve().parents[1]
image = Image.open(ROOT / "public/pet/METEKLogo.png").convert("RGBA")
image = image.crop(image.getbbox())
image.thumbnail((128, 40), Image.Resampling.LANCZOS)
shader = pack_shader_image(
    image,
    "sampleMetekLogo",
    "metekLogoShader",
    "public/pet/METEKLogo.png",
    script="scripts/generate-pet-logo.py",
    note="Four-bit palette pixels keep the logo attached to the body without a texture API.",
)
(ROOT / "src/components/pet/metekLogo.ts").write_text(shader)
