"""Safe loading and encoding helpers for supported image data."""

from __future__ import annotations

from io import BytesIO
from os import PathLike
from typing import BinaryIO

from PIL import Image, UnidentifiedImageError

from .validators import (
    CorruptImageError,
    ImageValidationError,
    SUPPORTED_INPUT_FORMATS,
    UnsupportedImageFormatError,
    normalize_format,
    validate_image,
)

ImageSource = bytes | bytearray | memoryview | str | PathLike[str] | BinaryIO | Image.Image


def load_image(source: ImageSource) -> Image.Image:
    """Load image bytes, a path, a binary stream, or a Pillow image.

    The returned image owns its pixel data and is safe to use after a source
    stream has been closed. Animated inputs use their first frame.
    """
    if source is None or isinstance(source, (bytes, bytearray, memoryview)) and not source:
        raise ImageValidationError("Image input is empty.")
    if isinstance(source, Image.Image):
        image = validate_image(source)
        image_format = image.format
        if image_format and image_format.upper() not in SUPPORTED_INPUT_FORMATS:
            raise UnsupportedImageFormatError(f"Unsupported input format {image_format}.")
        result = image.copy()
        result.format = image_format
        return result

    stream: BytesIO | str | PathLike[str] | BinaryIO
    stream = BytesIO(bytes(source)) if isinstance(source, (bytes, bytearray, memoryview)) else source
    try:
        with Image.open(stream) as opened:
            source_format = (opened.format or "").upper()
            if source_format not in SUPPORTED_INPUT_FORMATS:
                supported = ", ".join(sorted(SUPPORTED_INPUT_FORMATS))
                raise UnsupportedImageFormatError(f"Unsupported input format {source_format or '(unknown)'}; use {supported}.")
            opened.seek(0)
            opened.load()
            result = opened.copy()
            result.format = source_format
            return validate_image(result)
    except UnsupportedImageFormatError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise CorruptImageError("Image data is corrupted or is not a supported image.") from exc


def encode_image(image: Image.Image, image_format: str | None = None, *, quality: int | None = None) -> bytes:
    """Encode an image into bytes using a supported output format."""
    validate_image(image)
    output_format = normalize_format(image_format or image.format or "PNG")
    if quality is not None:
        if isinstance(quality, bool) or not isinstance(quality, int) or not 1 <= quality <= 100:
            raise ImageValidationError("Quality must be an integer between 1 and 100.")
    encoded_image = image
    if output_format == "JPEG":
        if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
            rgba = image.convert("RGBA")
            background = Image.new("RGB", rgba.size, "white")
            background.paste(rgba, mask=rgba.getchannel("A"))
            encoded_image = background
        elif image.mode not in {"RGB", "L", "CMYK"}:
            encoded_image = image.convert("RGB")
    elif output_format == "PNG" and image.mode == "CMYK":
        encoded_image = image.convert("RGB")
    elif output_format == "WEBP" and image.mode not in {"RGB", "RGBA", "L", "LA"}:
        encoded_image = image.convert("RGBA" if "A" in image.getbands() else "RGB")

    output = BytesIO()
    options: dict[str, int | bool] = {}
    if quality is not None and output_format in {"JPEG", "WEBP"}:
        options["quality"] = quality
    if output_format == "JPEG":
        options["optimize"] = True
    encoded_image.save(output, format=output_format, **options)
    return output.getvalue()
