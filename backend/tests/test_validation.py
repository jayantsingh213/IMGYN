from io import BytesIO

import pytest
from PIL import Image

from app.engine import CorruptImageError, ImageValidationError, UnsupportedImageFormatError, load_image


def test_empty_image_input_is_rejected() -> None:
    with pytest.raises(ImageValidationError, match="empty"):
        load_image(b"")


def test_corrupted_image_bytes_are_rejected() -> None:
    with pytest.raises(CorruptImageError):
        load_image(b"not an image")


def test_unsupported_recognized_image_format_is_rejected() -> None:
    buffer = BytesIO()
    Image.new("RGB", (8, 8), "blue").save(buffer, format="ICO", sizes=[(8, 8)])

    with pytest.raises(UnsupportedImageFormatError, match="Unsupported input format ICO"):
        load_image(buffer.getvalue())


def test_supported_image_load_is_detached_from_source_stream() -> None:
    buffer = BytesIO()
    Image.new("RGB", (9, 7), "green").save(buffer, format="PNG")
    loaded = load_image(buffer.getvalue())
    buffer.close()

    assert loaded.size == (9, 7)
    assert loaded.format == "PNG"
    assert loaded.getpixel((0, 0)) == (0, 128, 0)


def test_empty_pillow_image_argument_is_rejected() -> None:
    with pytest.raises(ImageValidationError):
        load_image(None)  # type: ignore[arg-type]


def test_unsupported_pillow_image_format_is_rejected() -> None:
    image = Image.new("RGB", (8, 8))
    image.format = "ICO"

    with pytest.raises(UnsupportedImageFormatError):
        load_image(image)
