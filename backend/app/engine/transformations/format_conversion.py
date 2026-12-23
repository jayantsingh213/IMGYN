"""Output format and compatible color mode conversion."""

from dataclasses import dataclass

from PIL import Image

from ..validators import normalize_format, validate_image


def convert_format(image: Image.Image, image_format: str) -> Image.Image:
    """Prepare an image for JPEG, PNG, or WebP encoding and set its format."""
    validate_image(image)
    target = normalize_format(image_format)
    if target == "JPEG":
        if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
            rgba = image.convert("RGBA")
            background = Image.new("RGB", rgba.size, "white")
            background.paste(rgba, mask=rgba.getchannel("A"))
            result = background
        elif image.mode not in {"RGB", "L", "CMYK"}:
            result = image.convert("RGB")
        else:
            result = image.copy()
    elif target == "PNG":
        result = image.convert("RGB") if image.mode == "CMYK" else image.copy()
    else:
        result = image.copy() if image.mode in {"RGB", "RGBA", "L", "LA"} else image.convert("RGBA" if "A" in image.getbands() else "RGB")
    result.format = target
    return result


@dataclass(frozen=True)
class FormatConversionTransformation:
    """Prepare an image for encoding into a selected output format."""

    format: str
    name: str = "format_conversion"

    def apply(self, image: Image.Image) -> Image.Image:
        return convert_format(image, self.format)
