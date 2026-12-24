"""Independent 9:16 (1080x1920) YouTube Shorts thumbnail generator and validator."""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageStat

# YouTube Data API v3 thumbnails.set ceiling is 50 MiB for non-Movies categories.
YOUTUBE_THUMBNAIL_MAX_BYTES = 50 * 1024 * 1024
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")


@dataclass
class ThumbnailValidationResult:
    valid: bool
    reasons: list[str]
    width: int = 0
    height: int = 0
    file_size_bytes: int = 0


def _default_hindi_font_name() -> str:
    if platform.system() == "Windows":
        return "Nirmala UI"
    return "Noto Sans Devanagari"


def _find_hindi_font_path() -> Path | None:
    candidates: list[Path] = []
    if platform.system() == "Windows":
        candidates.extend(
            [
                Path("C:/Windows/Fonts/Nirmala.ttc"),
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


def _wrap_headline_words(text: str, max_chars_per_line: int = 20) -> list[str]:
    words = [w for w in text.strip().split() if w]
    if not words:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_chars_per_line or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines[:3]


def _escape_ffmpeg_filter_path(path: Path) -> str:
    return path.resolve().as_posix().replace(":", r"\:")


def generate_cover_thumbnail(
    *,
    base_image_path: Path,
    headline_hindi: str,
    output_jpg_path: Path,
    channel_label: str = "REBIRTH OF NALANDA",
    ffmpeg_bin: str = "ffmpeg",
) -> Path:
    """Create a 1080x1920 9:16 Shorts thumbnail with branding and Hindi text inside the central safe area.

    Uses FFmpeg libass (HarfBuzz) when available for accurate Devanagari conjunct/matra shaping,
    with Pillow fallback if FFmpeg is absent.
    """
    output_jpg_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(base_image_path) as src:
        canvas = src.convert("RGBA").resize((1080, 1920), Image.Resampling.LANCZOS)
        canvas = ImageEnhance.Contrast(canvas).enhance(1.08)

    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    # Subtle edge darkening at top & bottom for documentary framing
    for y in range(0, 320):
        alpha = int(120 * (1 - y / 320.0))
        odraw.line([(0, y), (1080, y)], fill=(8, 6, 4, alpha))
    for y in range(1560, 1920):
        alpha = int(150 * ((y - 1560) / 360.0))
        odraw.line([(0, y), (1080, y)], fill=(8, 6, 4, alpha))

    # Central safe-zone scrim (y=880..1520) so Hindi headline & brand remain 100% readable across all crops
    for y in range(880, 1520):
        dist = abs(y - 1200) / 320.0
        alpha = int(215 * max(0.0, 1.0 - (dist**1.6)))
        odraw.line([(0, y), (1080, y)], fill=(10, 7, 5, alpha))

    composited = Image.alpha_composite(canvas, overlay).convert("RGB")
    # Consistent Rebirth of Nalanda gold vertical accent bar inside safe zone (x=110, y=1020..1064)
    ImageDraw.Draw(composited).rectangle([(110, 1020), (118, 1064)], fill=(240, 188, 86))

    lines = _wrap_headline_words(headline_hindi, max_chars_per_line=20)
    if not lines:
        lines = [headline_hindi.strip()]

    if shutil.which(ffmpeg_bin):
        scrim_png = output_jpg_path.with_name("_thumb_scrim.png")
        ass_path = output_jpg_path.with_name("_thumb_overlay.ass")
        composited.save(scrim_png, format="PNG")

        font_name = _default_hindi_font_name()
        headline_text = r"\N".join(line.replace("{", "").replace("}", "") for line in lines)
        brand_text = channel_label.replace("{", "").replace("}", "")

        ass_content = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Brand,{font_name},38,&H0070CAF5,&H000000FF,&H00100C08,&H80000000,-1,0,0,0,100,100,2,0,1,3,2,7,135,100,1020,1
Style: Headline,{font_name},92,&H00E8F8FF,&H000000FF,&H00080A0E,&H90000000,-1,0,0,0,100,100,0,0,1,5,3,7,110,110,1085,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:05.00,Brand,,0,0,0,,{brand_text}
Dialogue: 0,0:00:00.00,0:00:05.00,Headline,,0,0,0,,{headline_text}
"""
        ass_path.write_text(ass_content, encoding="utf-8")
        ass_esc = _escape_ffmpeg_filter_path(ass_path)
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-i",
                str(scrim_png),
                "-vf",
                f"ass='{ass_esc}'",
                "-q:v",
                "2",
                str(output_jpg_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        scrim_png.unlink(missing_ok=True)
        ass_path.unlink(missing_ok=True)
        if proc.returncode == 0 and output_jpg_path.exists():
            return output_jpg_path

    # Pillow fallback if FFmpeg is unavailable
    draw = ImageDraw.Draw(composited)
    font_path = _find_hindi_font_path()
    if font_path:
        font_idx = 1 if font_path.suffix.lower() == ".ttc" else 0
        headline_font = ImageFont.truetype(str(font_path), 82, index=font_idx)
        brand_font = ImageFont.truetype(str(font_path), 34, index=font_idx)
    else:
        headline_font = ImageFont.load_default()
        brand_font = ImageFont.load_default()

    draw.text((134, 1020), channel_label, font=brand_font, fill=(245, 202, 112))
    y_cursor = 1090
    for line in lines:
        for dx, dy in ((-3, -3), (3, -3), (-3, 3), (3, 3), (0, 5)):
            draw.text((110 + dx, y_cursor + dy), line, font=headline_font, fill=(10, 8, 6))
        draw.text((110, y_cursor), line, font=headline_font, fill=(255, 248, 232))
        y_cursor += 104

    composited.save(output_jpg_path, format="JPEG", quality=92, optimize=True)
    return output_jpg_path


def validate_thumbnail_image(
    *,
    thumbnail_path: Path,
    headline_hindi: str,
    topic_title: str,
    thumbnail_prompt_en: str,
    expected_width: int = 1080,
    expected_height: int = 1920,
) -> ThumbnailValidationResult:
    """Validate thumbnail dimensions, format, file size, visual variance, Devanagari text, and topic alignment."""
    reasons: list[str] = []
    width = 0
    height = 0
    size_bytes = thumbnail_path.stat().st_size if thumbnail_path.exists() else 0

    if not thumbnail_path.exists():
        return ThumbnailValidationResult(valid=False, reasons=["thumbnail file missing"])

    if size_bytes <= 10_000:
        reasons.append(f"thumbnail too small ({size_bytes} bytes)")
    if size_bytes > YOUTUBE_THUMBNAIL_MAX_BYTES:
        reasons.append(f"thumbnail exceeds 50 MiB API limit ({size_bytes} bytes)")

    try:
        with Image.open(thumbnail_path) as img:
            width, height = img.size
            fmt = (img.format or "").upper()
            if fmt not in ("JPEG", "PNG"):
                reasons.append(f"unsupported thumbnail format {fmt!r}")
            if (width, height) != (expected_width, expected_height):
                reasons.append(f"unexpected dimensions {width}x{height} != {expected_width}x{expected_height}")
            stat = ImageStat.Stat(img.convert("RGB"))
            avg_stddev = sum(stat.stddev) / 3.0
            if avg_stddev < 12.0:
                reasons.append(f"thumbnail image lacks visual contrast/detail (stddev={avg_stddev:.1f})")
    except Exception as exc:
        reasons.append(f"unreadable image: {exc}")

    clean_headline = headline_hindi.strip()
    words = [w for w in clean_headline.split() if w]
    if not DEVANAGARI_RE.search(clean_headline):
        reasons.append("thumbnail headline must contain Devanagari Hindi script")
    if "\ufffd" in clean_headline:
        reasons.append("thumbnail headline contains corrupted replacement characters")
    if not (2 <= len(words) <= 7):
        reasons.append(f"thumbnail headline word count {len(words)} outside readable 2-7 word range")

    stopwords = {"the", "and", "for", "with", "from", "that", "into", "ancient", "india", "indian", "historical"}
    topic_tokens = {
        tok
        for tok in re.findall(r"[a-zA-Z]{4,}", topic_title.lower())
        if tok not in stopwords
    }
    prompt_lower = thumbnail_prompt_en.lower()
    if topic_tokens and not any(tok in prompt_lower for tok in topic_tokens):
        if "nalanda" not in prompt_lower and "history" not in prompt_lower and "manuscript" not in prompt_lower:
            reasons.append("thumbnail prompt lacks clear topical alignment with topic_title")

    return ThumbnailValidationResult(
        valid=not reasons,
        reasons=reasons,
        width=width,
        height=height,
        file_size_bytes=size_bytes,
    )
