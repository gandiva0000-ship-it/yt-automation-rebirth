"""Abstract image generation protocol and 9:16 canvas normalization helpers."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Protocol

from PIL import Image, ImageEnhance, ImageOps


@dataclass
class ImageGenResult:
    file_path: Path
    provider: str
    width: int
    height: int
    license_note: str


class ImageProvider(Protocol):
    name: str

    def is_configured(self) -> bool: ...

    def generate(
        self,
        *,
        prompt: str,
        negative_prompt: str,
        width: int,
        height: int,
        output_path: Path,
    ) -> ImageGenResult: ...


def save_vertical_frame(
    raw_bytes: bytes,
    output_path: Path,
    *,
    width: int = 1080,
    height: int = 1920,
    apply_documentary_grade: bool = True,
) -> tuple[int, int]:
    """Decode raw image bytes, fit cleanly to 9:16 (1080x1920), and save as PNG."""
    with Image.open(BytesIO(raw_bytes)) as img:
        rgb = ImageOps.exif_transpose(img).convert("RGB")
        fitted = ImageOps.fit(rgb, (width, height), method=Image.Resampling.LANCZOS)
        if apply_documentary_grade:
            fitted = ImageEnhance.Contrast(fitted).enhance(1.04)
            fitted = ImageEnhance.Color(fitted).enhance(1.05)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fitted.save(output_path, format="PNG", optimize=True)
        return fitted.size
