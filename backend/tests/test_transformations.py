from io import BytesIO

import pytest
from PIL import Image, ImageChops

from app.engine.transformations import (
    CompressionTransformation,
    FormatConversionTransformation,
    GaussianBlurTransformation,
    GrayscaleTransformation,
    ResizeTransformation,
    WatermarkTransformation,
    compress_image,
    convert_format,
    gaussian_blur,
    grayscale,
    resize_image,
    watermark_image,
)
from app.engine.validators import InvalidTransformationError, UnsupportedImageFormatError


def sample_image(mode: str = "RGB", size: tuple[int, int] = (20, 10)) -> Image.Image:
    image = Image.new(mode, size, (180, 40, 80) if mode == "RGB" else (180, 40, 80, 190))
    return image


def test_resize_supports_contain_cover_and_stretch() -> None:
    image = sample_image()

    contained = resize_image(image, 10, 10)
    covered = resize_image(image, 10, 10, fit="cover")
    stretched = resize_image(image, 10, 10, fit="stretch")

    assert contained.size == (10, 5)
    assert covered.size == (10, 10)
    assert stretched.size == (10, 10)


def test_resize_rejects_invalid_dimensions_and_fit() -> None:
    with pytest.raises(InvalidTransformationError):
        resize_image(sample_image(), 0, 10)
    with pytest.raises(InvalidTransformationError):
        resize_image(sample_image(), 10, 10, fit="unknown")


def test_grayscale_converts_rgb_and_preserves_alpha() -> None:
    rgb_result = grayscale(sample_image())
    rgba_result = grayscale(sample_image("RGBA"))

    assert rgb_result.mode == "L"
    assert rgb_result.getpixel((0, 0)) == 86
    assert rgba_result.mode == "RGBA"
    assert rgba_result.getpixel((0, 0))[3] == 190


def test_gaussian_blur_preserves_dimensions() -> None:
    image = Image.new("RGB", (12, 9), "black")
    for x in range(image.width):
        for y in range(image.height):
            image.putpixel((x, y), (x * 20, y * 25, 120))
    result = gaussian_blur(image, 2.5)

    assert result.size == image.size
    assert ImageChops.difference(result, image).getbbox() is not None


def test_compression_round_trips_webp_pixels_and_dimensions() -> None:
    image = sample_image(size=(17, 11))
    result = compress_image(image, quality=72)

    assert result.size == image.size
    assert result.mode == "RGB"
    encoded = BytesIO()
    result.save(encoded, format="WEBP")
    assert encoded.getvalue().startswith(b"RIFF")


@pytest.mark.parametrize("image_format", ["JPEG", "PNG", "WEBP"])
def test_format_conversion_sets_compatible_mode(image_format: str) -> None:
    result = convert_format(sample_image("RGBA"), image_format)
    encoded = BytesIO()
    result.save(encoded, format=image_format)
    encoded.seek(0)
    with Image.open(encoded) as reopened:
        reopened.load()
        assert reopened.format == image_format
        assert reopened.size == (20, 10)
    assert result.format == image_format
    if image_format == "JPEG":
        assert result.mode == "RGB"


def test_watermark_text_changes_image_pixels() -> None:
    image = Image.new("RGB", (100, 60), "#505050")
    result = watermark_image(image, text="imgyn", position="bottom-right", opacity=1, margin=2)

    assert result.size == image.size
    assert ImageChops.difference(result, image).getbbox() is not None


def test_watermark_image_and_invalid_settings() -> None:
    image = Image.new("RGB", (40, 30), "white")
    logo = Image.new("RGBA", (8, 8), (255, 0, 0, 255))
    result = watermark_image(image, watermark=logo, position="center", opacity=1)

    assert result.getpixel((20, 15)) == (255, 0, 0)
    with pytest.raises(InvalidTransformationError):
        watermark_image(image, text="x", watermark=logo)
    with pytest.raises(InvalidTransformationError):
        watermark_image(image, text="x", opacity=1.1)


def test_transformation_objects_are_reusable() -> None:
    operations = [ResizeTransformation(8, 8), GrayscaleTransformation(), GaussianBlurTransformation(0)]
    image = sample_image()

    first = operations[0].apply(image)
    second = operations[1].apply(first)
    third = operations[2].apply(second)

    assert third.size == (8, 4)
    assert third.mode == "L"
    assert isinstance(CompressionTransformation(80).apply(image), Image.Image)
    assert isinstance(FormatConversionTransformation("PNG").apply(image), Image.Image)
    assert isinstance(WatermarkTransformation(text="demo").apply(image), Image.Image)


def test_unknown_output_format_is_rejected() -> None:
    with pytest.raises(UnsupportedImageFormatError):
        convert_format(sample_image(), "SVG")
