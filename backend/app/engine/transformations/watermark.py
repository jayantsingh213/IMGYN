"""Text and image watermark transformations."""

from dataclasses import dataclass
from os import PathLike
from typing import BinaryIO

from PIL import Image, ImageDraw, ImageFont

from ..image_loader import load_image
from ..validators import InvalidTransformationError, validate_image, validate_number

WatermarkSource = Image.Image | bytes | bytearray | str | PathLike[str] | BinaryIO
POSITIONS = {"top-left", "top-right", "bottom-left", "bottom-right", "center"}


def _position(canvas: tuple[int, int], overlay: tuple[int, int], position: str, margin: int) -> tuple[int, int]:
    width, height = canvas
    overlay_width, overlay_height = overlay
    coordinates = {
        "top-left": (margin, margin),
        "top-right": (width - overlay_width - margin, margin),
        "bottom-left": (margin, height - overlay_height - margin),
        "bottom-right": (width - overlay_width - margin, height - overlay_height - margin),
        "center": ((width - overlay_width) // 2, (height - overlay_height) // 2),
    }
    return coordinates[position]


def _apply_overlay(image: Image.Image, overlay: Image.Image, position: str, opacity: float, margin: int) -> Image.Image:
    if position not in POSITIONS:
        raise InvalidTransformationError(f"Watermark position must be one of: {', '.join(sorted(POSITIONS))}.")
    width, height = image.size
    if overlay.width > width or overlay.height > height:
        scale = min(width / overlay.width, height / overlay.height, 1.0)
        overlay = overlay.resize((max(1, round(overlay.width * scale)), max(1, round(overlay.height * scale))), Image.Resampling.LANCZOS)
    overlay = overlay.convert("RGBA")
    alpha = overlay.getchannel("A").point(lambda value: round(value * opacity))
    overlay.putalpha(alpha)
    has_alpha = "A" in image.getbands() or "transparency" in image.info
    base = image.convert("RGBA")
    x, y = _position(base.size, overlay.size, position, margin)
    base.alpha_composite(overlay, (x, y))
    result = base if has_alpha else base.convert("RGB")
    result.format = image.format
    return result


def watermark_image(
    image: Image.Image,
    *,
    text: str | None = None,
    watermark: WatermarkSource | None = None,
    position: str = "bottom-right",
    opacity: float = 0.55,
    margin: int = 12,
) -> Image.Image:
    """Overlay watermark text or a watermark image on the target image.

    Opacity is a fraction in the inclusive range 0–1. A watermark image is
    scaled down to fit but is never enlarged.
    """
    validate_image(image)
    opacity = validate_number(opacity, "watermark opacity", 0, 1)
    margin = int(validate_number(margin, "watermark margin", 0, 10000))
    if (text is None) == (watermark is None):
        raise InvalidTransformationError("Provide exactly one of watermark text or watermark image.")
    if text is not None:
        if not isinstance(text, str) or not text.strip():
            raise InvalidTransformationError("Watermark text must not be empty.")
        overlay = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        font = ImageFont.load_default()
        bounds = draw.textbbox((0, 0), text, font=font, stroke_width=1)
        text_width = max(1, bounds[2] - bounds[0])
        text_height = max(1, bounds[3] - bounds[1])
        overlay = Image.new("RGBA", (text_width + 12, text_height + 10), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        draw.text((6 - bounds[0], 4 - bounds[1]), text, font=font, fill=(255, 255, 255, 255), stroke_width=1, stroke_fill=(25, 25, 25, 210))
    else:
        overlay = load_image(watermark).convert("RGBA")
    return _apply_overlay(image, overlay, position, opacity, margin)


@dataclass(frozen=True)
class WatermarkTransformation:
    """Add either watermark text or a watermark image."""

    text: str | None = None
    watermark: WatermarkSource | None = None
    position: str = "bottom-right"
    opacity: float = 0.55
    margin: int = 12
    name: str = "watermark"

    def apply(self, image: Image.Image) -> Image.Image:
        return watermark_image(image, text=self.text, watermark=self.watermark, position=self.position, opacity=self.opacity, margin=self.margin)
