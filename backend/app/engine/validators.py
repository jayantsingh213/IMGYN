"""Shared image and transformation parameter validation."""

from __future__ import annotations

import math
from typing import Any

from PIL import Image

SUPPORTED_INPUT_FORMATS = frozenset({"JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF"})
SUPPORTED_OUTPUT_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})


class ImageValidationError(ValueError):
    """Raised when an image is empty, invalid, or has unusable dimensions."""


class UnsupportedImageFormatError(ImageValidationError):
    """Raised when Pillow recognizes a format the engine does not accept."""


class CorruptImageError(ImageValidationError):
    """Raised when image bytes cannot be decoded as a complete image."""


class InvalidTransformationError(ValueError):
    """Raised when a transformation name or parameter is invalid."""


class UnsupportedTransformationError(InvalidTransformationError):
    """Raised when a pipeline references an unknown transformation."""


class TransformationExecutionError(RuntimeError):
    """Raised when a valid transformation fails while processing an image."""


def validate_image(image: Image.Image | None) -> Image.Image:
    """Return *image* after checking its type and positive dimensions."""
    if image is None:
        raise ImageValidationError("Image is empty.")
    if not isinstance(image, Image.Image):
        raise ImageValidationError("Expected a Pillow Image instance.")
    if image.width <= 0 or image.height <= 0:
        raise ImageValidationError("Image width and height must be greater than zero.")
    return image


def normalize_format(image_format: str) -> str:
    """Normalize and validate an output format name."""
    if not isinstance(image_format, str) or not image_format.strip():
        raise InvalidTransformationError("Image format must be a non-empty string.")
    normalized = image_format.strip().upper()
    if normalized in {"JPG", "JPE"}:
        normalized = "JPEG"
    if normalized not in SUPPORTED_OUTPUT_FORMATS:
        supported = ", ".join(sorted(SUPPORTED_OUTPUT_FORMATS))
        raise UnsupportedImageFormatError(f"Unsupported output format {image_format!r}; use {supported}.")
    return normalized


def validate_positive_dimension(value: Any, name: str, maximum: int = 12000) -> int:
    """Validate a positive integer image dimension."""
    if isinstance(value, bool):
        raise InvalidTransformationError(f"{name} must be an integer between 1 and {maximum}.")
    try:
        integer = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise InvalidTransformationError(f"{name} must be an integer between 1 and {maximum}.") from exc
    if integer != value or not 1 <= integer <= maximum:
        raise InvalidTransformationError(f"{name} must be an integer between 1 and {maximum}.")
    return integer


def validate_number(value: Any, name: str, minimum: float, maximum: float) -> float:
    """Validate a finite numeric value in the inclusive requested range."""
    if isinstance(value, bool):
        raise InvalidTransformationError(f"{name} must be between {minimum} and {maximum}.")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise InvalidTransformationError(f"{name} must be between {minimum} and {maximum}.") from exc
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise InvalidTransformationError(f"{name} must be between {minimum} and {maximum}.")
    return number
