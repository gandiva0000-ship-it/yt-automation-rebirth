"""Short-form 9:16 cover/thumbnail generator using Pillow."""

from __future__ import annotations

import platform
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def _find_hindi_font_path() -> Path | None:
    candidates: list[Path] = []
    if platform.system() == "Windows":
        candidates.extend(
            [
                Path("C:/Windows/Fonts/NirmalaB.ttf"),
                Path("C:/Windows/Fonts/Nirmala.ttf"),
                Path("C:/Windows/Fonts/mangalb.ttf"),
                Path("C:/Windows/Fonts/mangal.ttf"),
            ]
        )
    else:
        candidates.extend(
            [
                Path("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"),
                Path("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"),
                Path("/usr/share/fonts/opentype/noto/NotoSansDevanagari-Bold.otf"),
            ]
        )
    for c in candidates:
        if c.exists():
            return c
    return None


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        test = f"{current} {word}".strip()
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] <= max_width or not current:
            current = test
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def generate_cover_thumbnail(
    *,
    base_image_path: Path,
    headline_hindi: str,
    output_jpg_path: Path,
    channel_label: str = "REBIRTH OF NALANDA",
) -> Path:
    """Create a crisp 1080x1920 JPEG cover frame with subtle scrim and bold Hindi headline."""
    output_jpg_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(base_image_path) as src:
        canvas = src.convert("RGBA").resize((1080, 1920), Image.Resampling.LANCZOS)

    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    # Top and bottom cinematic gradient scrim
    for y in range(0, 560):
        alpha = int(165 * (1 - y / 560.0))
        odraw.line([(0, y), (1080, y)], fill=(10, 8, 6, alpha))
    for y in range(1320, 1920):
        alpha = int(205 * ((y - 1320) / 600.0))
        odraw.line([(0, y), (1080, y)], fill=(10, 8, 6, alpha))

    composited = Image.alpha_composite(canvas, overlay).convert("RGB")
    draw = ImageDraw.Draw(composited)

    font_path = _find_hindi_font_path()
    if font_path:
        headline_font = ImageFont.truetype(str(font_path), 76)
        brand_font = ImageFont.truetype(str(font_path), 34)
    else:
        headline_font = ImageFont.load_default()
        brand_font = ImageFont.load_default()

    # Brand pill at top
    draw.text((70, 90), channel_label, font=brand_font, fill=(245, 200, 110))

    # Hindi hook headline near upper-middle
    lines = _wrap_text(draw, headline_hindi.strip(), headline_font, max_width=920)[:3]
    y_cursor = 180
    for line in lines:
        draw.text((74, y_cursor + 4), line, font=headline_font, fill=(10, 10, 10))
        draw.text((70, y_cursor), line, font=headline_font, fill=(255, 248, 232))
        y_cursor += 96

    composited.save(output_jpg_path, format="JPEG", quality=92, optimize=True)
    return output_jpg_path
