"""Upload and transformation request validation shared by API routes."""

from __future__ import annotations

import base64
import binascii
import io
import json
from pathlib import Path, PurePosixPath
from typing import Any

from PIL import Image, UnidentifiedImageError

from app.engine.validators import (
    InvalidTransformationError,
    normalize_format,
    validate_number,
    validate_positive_dimension,
)
from app.settings import BackendSettings

EXTENSION_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
    ".gif": "GIF",
    ".bmp": "BMP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
}
TRANSFORMATION_NAMES = {
    "resize": "resize",
    "grayscale": "grayscale",
    "gaussian_blur": "gaussian_blur",
    "blur": "gaussian_blur",
    "compression": "compression",
    "format_conversion": "format_conversion",
    "watermark": "watermark",
}
TRANSFORMATION_PARAMETERS = {
    "resize": {"width", "height", "fit"},
    "grayscale": set(),
    "gaussian_blur": {"radius"},
    "compression": {"quality"},
    "format_conversion": {"format"},
    "watermark": {"text", "watermark_base64", "position", "opacity", "margin"},
}
WATERMARK_POSITIONS = {"top-left", "top-right", "bottom-left", "bottom-right", "center"}


def safe_display_filename(filename: str | None) -> str:
    """Return a bounded display-only name without path components or controls."""
    normalized = (filename or "image").replace("\\", "/")
    leaf = PurePosixPath(normalized).name
    cleaned = "".join(character for character in leaf if character.isprintable() and character not in "/\\")
    return (cleaned or "image")[:255]


def validate_extension(filename: str | None, settings: BackendSettings) -> str:
    suffix = Path(safe_display_filename(filename)).suffix.lower()
    image_format = EXTENSION_FORMATS.get(suffix)
    if image_format is None or image_format not in settings.allowed_formats:
        allowed = ", ".join(sorted(settings.allowed_formats))
        raise ValueError(f"Unsupported file extension. Allowed image formats: {allowed}.")
    return image_format


def verify_image_file(path: Path, expected_format: str, settings: BackendSettings) -> None:
    """Verify actual file content and require it to match its extension."""
    try:
        with Image.open(path) as image:
            actual = (image.format or "").upper()
            if actual not in settings.allowed_formats:
                raise ValueError("Uploaded image format is not allowed.")
            if actual != expected_format:
                raise ValueError("File extension does not match the uploaded image content.")
            if image.width <= 0 or image.height <= 0:
                raise ValueError("Image dimensions must be greater than zero.")
            if image.width * image.height > settings.max_image_pixels:
                raise ValueError(f"Image exceeds the {settings.max_image_pixels}-pixel limit.")
            image.load()
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Uploaded file is empty, corrupted, or not a supported image.") from exc


def parse_transformations(raw: str, settings: BackendSettings) -> tuple[dict[str, Any], ...]:
    """Parse and validate an ordered JSON pipeline using engine validators."""
    if len(raw.encode("utf-8")) > 64 * 1024:
        raise ValueError("Transformation configuration must not exceed 64 KiB.")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("Transformations must be a valid JSON array.") from exc
    if not isinstance(parsed, list):
        raise ValueError("Transformations must be a JSON array.")
    if len(parsed) > 20:
        raise ValueError("A pipeline can contain at most 20 transformations.")
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(parsed, start=1):
        prefix = f"Transformation {index}: "
        if not isinstance(item, dict):
            raise ValueError(prefix + "each transformation must be an object.")
        raw_name = item.get("type", item.get("name"))
        if not isinstance(raw_name, str):
            raise ValueError(prefix + "a string 'type' is required.")
        key = raw_name.strip().lower().replace("-", "_").replace(" ", "_")
        canonical = TRANSFORMATION_NAMES.get(key)
        if canonical is None:
            supported = ", ".join(sorted({"resize", "grayscale", "gaussian_blur", "compression", "format_conversion", "watermark"}))
            raise ValueError(prefix + f"unsupported transformation '{raw_name}'. Supported: {supported}.")
        allowed_keys = TRANSFORMATION_PARAMETERS[canonical] | {"type", "name"}
        extras = set(item) - allowed_keys
        if extras:
            raise ValueError(prefix + f"unknown parameter(s): {', '.join(sorted(extras))}.")
        config: dict[str, Any] = {"type": canonical}
        if canonical == "resize":
            try:
                width = validate_positive_dimension(item.get("width"), "width")
                height = validate_positive_dimension(item.get("height"), "height")
            except InvalidTransformationError as exc:
                raise ValueError(prefix + str(exc)) from exc
            fit = item.get("fit", "contain")
            if not isinstance(fit, str) or fit not in {"contain", "cover", "stretch"}:
                raise ValueError(prefix + "resize fit must be contain, cover, or stretch.")
            config.update(width=width, height=height, fit=fit)
        elif canonical == "gaussian_blur":
            try:
                config["radius"] = validate_number(item.get("radius", 2), "blur radius", 0, 100)
            except InvalidTransformationError as exc:
                raise ValueError(prefix + str(exc)) from exc
        elif canonical == "compression":
            quality = item.get("quality", 85)
            if isinstance(quality, bool) or not isinstance(quality, int) or not 1 <= quality <= 100:
                raise ValueError(prefix + "compression quality must be an integer from 1 to 100.")
            config["quality"] = quality
        elif canonical == "format_conversion":
            try:
                config["format"] = normalize_format(item.get("format"))
            except InvalidTransformationError as exc:
                raise ValueError(prefix + str(exc)) from exc
        elif canonical == "watermark":
            text = item.get("text")
            encoded = item.get("watermark_base64")
            if (text is None) == (encoded is None):
                raise ValueError(prefix + "provide exactly one of 'text' or 'watermark_base64'.")
            if text is not None:
                if not isinstance(text, str) or not text.strip() or len(text) > 500:
                    raise ValueError(prefix + "watermark text must contain 1 to 500 characters.")
                config["text"] = text
            else:
                if not isinstance(encoded, str) or len(encoded) > settings.max_upload_bytes * 2:
                    raise ValueError(prefix + "watermark_base64 is invalid or too large.")
                try:
                    watermark_bytes = base64.b64decode(encoded, validate=True)
                except (binascii.Error, ValueError) as exc:
                    raise ValueError(prefix + "watermark_base64 is invalid.") from exc
                if not watermark_bytes or len(watermark_bytes) > settings.max_upload_bytes:
                    raise ValueError(prefix + "watermark image is empty or exceeds the upload limit.")
                # Validate the watermark as actual image data and allowed format.
                try:
                    with Image.open(io.BytesIO(watermark_bytes)) as watermark_image:
                        if (watermark_image.format or "").upper() not in settings.allowed_formats:
                            raise ValueError(prefix + "watermark image format is not allowed.")
                        if watermark_image.width * watermark_image.height > settings.max_image_pixels:
                            raise ValueError(prefix + "watermark image exceeds the configured pixel limit.")
                        watermark_image.load()
                except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
                    raise ValueError(prefix + "watermark image is corrupted or unsupported.") from exc
                config["watermark"] = watermark_bytes
            position = item.get("position", "bottom-right")
            if not isinstance(position, str) or position not in WATERMARK_POSITIONS:
                raise ValueError(prefix + "watermark position is invalid.")
            try:
                opacity = validate_number(item.get("opacity", 0.55), "watermark opacity", 0, 1)
                margin = validate_number(item.get("margin", 12), "watermark margin", 0, 10000)
            except InvalidTransformationError as exc:
                raise ValueError(prefix + str(exc)) from exc
            if not margin.is_integer():
                raise ValueError(prefix + "watermark margin must be an integer.")
            config.update(position=position, opacity=opacity, margin=int(margin))
        normalized.append(config)
    return tuple(normalized)
