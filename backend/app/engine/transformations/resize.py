"""Image resizing transformation."""

from dataclasses import dataclass

from PIL import Image, ImageOps

from ..validators import InvalidTransformationError, validate_image, validate_positive_dimension


def resize_image(image: Image.Image, width: int, height: int, *, fit: str = "contain") -> Image.Image:
    """Resize to fit the target box using ``contain``, ``cover``, or ``stretch``.

    ``contain`` preserves aspect ratio and returns dimensions no larger than
    the target. ``cover`` crops to exact target dimensions; ``stretch`` also
    returns exact dimensions but may alter the aspect ratio.
    """
    validate_image(image)
    width = validate_positive_dimension(width, "width")
    height = validate_positive_dimension(height, "height")
    if fit not in {"contain", "cover", "stretch"}:
        raise InvalidTransformationError("Resize fit must be 'contain', 'cover', or 'stretch'.")
    resample = Image.Resampling.LANCZOS
    if fit == "contain":
        result = ImageOps.contain(image, (width, height), method=resample)
    elif fit == "cover":
        result = ImageOps.fit(image, (width, height), method=resample)
    else:
        result = image.resize((width, height), resample=resample)
    result.format = image.format
    return result


@dataclass(frozen=True)
class ResizeTransformation:
    """Resize each image to a configured box."""

    width: int
    height: int
    fit: str = "contain"
    name: str = "resize"

    def apply(self, image: Image.Image) -> Image.Image:
        return resize_image(image, self.width, self.height, fit=self.fit)
