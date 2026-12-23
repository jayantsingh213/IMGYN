"""Grayscale transformation with alpha channel preservation."""

from dataclasses import dataclass

from PIL import Image

from ..validators import validate_image


def grayscale(image: Image.Image) -> Image.Image:
    """Convert an image to grayscale, preserving transparency when present."""
    validate_image(image)
    has_alpha = "A" in image.getbands() or "transparency" in image.info
    if has_alpha:
        rgba = image.convert("RGBA")
        luminance = rgba.convert("RGB").convert("L")
        result = Image.merge("RGBA", (luminance, luminance, luminance, rgba.getchannel("A")))
    else:
        result = image.convert("L")
    result.format = image.format
    return result


@dataclass(frozen=True)
class GrayscaleTransformation:
    """Convert an image to monochrome luminance."""

    name: str = "grayscale"

    def apply(self, image: Image.Image) -> Image.Image:
        return grayscale(image)
