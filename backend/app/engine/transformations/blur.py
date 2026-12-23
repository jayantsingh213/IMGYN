"""Gaussian blur transformation."""

from dataclasses import dataclass

from PIL import Image, ImageFilter

from ..validators import validate_image, validate_number


def gaussian_blur(image: Image.Image, radius: float = 2.0) -> Image.Image:
    """Apply a Gaussian blur with a radius from 0 through 100 pixels."""
    validate_image(image)
    radius = validate_number(radius, "blur radius", 0, 100)
    result = image.filter(ImageFilter.GaussianBlur(radius=radius))
    result.format = image.format
    return result


@dataclass(frozen=True)
class GaussianBlurTransformation:
    """Apply a Gaussian blur to an image."""

    radius: float = 2.0
    name: str = "gaussian_blur"

    def apply(self, image: Image.Image) -> Image.Image:
        return gaussian_blur(image, self.radius)
