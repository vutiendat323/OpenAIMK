"""Pack a small picture as GLSL data, for Wobnimo 0.2, which has no image texture API.

The picture is quantized to 16 colours; each pixel is a 4-bit palette index, eight to a uint.
The returned text is a TypeScript module that exports the GLSL function as a string.
"""

from PIL import Image


def linear(value):
    value /= 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def pack_shader_image(image, function, constant, source, *, script, note):
    """Return the TypeScript module text for `image` (RGBA, already sized).

    `function` is the GLSL name (`vec4 <function>(vec2 uv)`, uv (0,0) top-left, (1,1)
    bottom-right, straight linear RGBA), `constant` the exported string's name, `source` the
    picture's path and `script` the generator's path, both as written in the header comment.
    `note` is the header's second comment line.
    """
    image = image.quantize(colors=16, method=Image.Quantize.FASTOCTREE)
    width, height = image.size
    pixels = image.tobytes()
    words = [
        sum(value << (4 * j) for j, value in enumerate(pixels[i : i + 8]))
        for i in range(0, len(pixels), 8)
    ]
    palette = image.getpalette("RGBA")
    palette += [0] * (64 - len(palette))  # fewer than 16 colours: unused entries stay clear
    colors = [
        ", ".join(
            [*(f"{linear(c):.6f}" for c in palette[i : i + 3]), f"{palette[i + 3] / 255:.6f}"]
        )
        for i in range(0, 64, 4)
    ]
    rows = ",\n".join(
        "    " + ", ".join(f"{v}u" for v in words[i : i + 8]) for i in range(0, len(words), 8)
    )
    entries = ",\n".join("    vec4(" + c + ")" for c in colors)
    return f"""// Generated from {source} by {script}.
// {note}
export const {constant} = `
vec4 {function}(vec2 uv) {{
  const uint pixels[{len(words)}] = uint[](
{rows}
  );
  const vec4 palette[16] = vec4[](
{entries}
  );
  ivec2 xy = ivec2(clamp(uv, 0.0, 0.99999) * vec2({width}.0, {height}.0));
  int index = xy.y * {width} + xy.x;
  uint color = (pixels[index / 8] >> uint((index % 8) * 4)) & 15u;
  return palette[int(color)];
}}
`
"""
