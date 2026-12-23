"""Lossy WebP compression transformation."""

from dataclasses import dataclass
from io import BytesIO

from PIL import Image

from ..validators import InvalidTransformationError, validate_image


def compress_image(image: Image.Image, quality: int = 85) -> Image.Image:
    """Apply lossy WebP compression and decode the result back into an image.

    Compression is represented as an image-to-image operation so later
    pipeline steps receive the compressed pixel data. Use :func:`encode_image`
    to choose the final file encoding when serializing a pipeline result.
    """
    validate_image(image)
    if isinstance(quality, bool) or not isinstance(quality, int) or not 1 <= quality <= 100:
        raise InvalidTransformationError("Compression quality must be an integer between 1 and 100.")
    mode = "RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB"
    source = image.convert(mode)
    buffer = BytesIO()
    try:
        source.save(buffer, format="WEBP", quality=quality, method=4)
        buffer.seek(0)
        with Image.open(buffer) as compressed:
            compressed.load()
            result = compressed.copy()
    except OSError as exc:
        raise InvalidTransformationError("This Pillow build cannot perform WebP compression.") from exc
    result.format = image.format
    return result


@dataclass(frozen=True)
class CompressionTransformation:
    """Apply WebP lossy compression at the requested quality."""

    quality: int = 85
    name: str = "compression"

    def apply(self, image: Image.Image) -> Image.Image:
        return compress_image(image, self.quality)
