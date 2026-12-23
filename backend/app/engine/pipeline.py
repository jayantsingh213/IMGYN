"""Ordered pipeline executor for independent image transformations."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from PIL import Image

from .image_loader import ImageSource, encode_image, load_image
from .transformations.base import ImageTransformation
from .transformations import (
    CompressionTransformation,
    FormatConversionTransformation,
    GaussianBlurTransformation,
    GrayscaleTransformation,
    ResizeTransformation,
    WatermarkTransformation,
)
from .validators import (
    ImageValidationError,
    InvalidTransformationError,
    TransformationExecutionError,
    UnsupportedTransformationError,
    validate_image,
)

TransformationSpec = ImageTransformation | Mapping[str, Any]

_TRANSFORMATIONS = {
    "resize": ResizeTransformation,
    "grayscale": GrayscaleTransformation,
    "gaussian_blur": GaussianBlurTransformation,
    "blur": GaussianBlurTransformation,
    "compression": CompressionTransformation,
    "format_conversion": FormatConversionTransformation,
    "watermark": WatermarkTransformation,
}


def _build_transformation(spec: TransformationSpec) -> ImageTransformation:
    if isinstance(spec, Mapping):
        raw_name = spec.get("type", spec.get("name"))
        if not isinstance(raw_name, str):
            raise InvalidTransformationError("Transformation configuration requires a string 'type'.")
        key = raw_name.strip().lower().replace("-", "_").replace(" ", "_")
        transformation_type = _TRANSFORMATIONS.get(key)
        if transformation_type is None:
            raise UnsupportedTransformationError(f"Unsupported transformation: {raw_name!r}.")
        arguments = {name: value for name, value in spec.items() if name not in {"type", "name"}}
        try:
            return transformation_type(**arguments)
        except TypeError as exc:
            raise InvalidTransformationError(f"Invalid settings for {raw_name}: {exc}") from exc
    if hasattr(spec, "apply") and callable(spec.apply):
        return spec
    raise UnsupportedTransformationError(f"Unsupported transformation specification: {spec!r}.")


class PipelineExecutor:
    """Run transformations in order on an independent copy of the input.

    Pipelines accept reusable transformation objects or JSON-friendly mapping
    specifications such as ``{"type": "resize", "width": 800, "height": 600}``.
    Invalid specs are rejected before their step runs. A failed operation is
    wrapped with the step number and transformation name for useful diagnostics.
    """

    def execute(self, image: Image.Image, transformations: Iterable[TransformationSpec]) -> Image.Image:
        """Run an ordered iterable and return its final Pillow image."""
        validate_image(image)
        if transformations is None:
            raise InvalidTransformationError("Transformations must be an iterable, not None.")
        if isinstance(transformations, (str, bytes, Mapping)):
            raise InvalidTransformationError("Transformations must be an ordered iterable of transformation specs.")
        current = image.copy()
        output_format = image.format
        try:
            steps = list(transformations)
        except TypeError as exc:
            raise InvalidTransformationError("Transformations must be an ordered iterable.") from exc

        for index, spec in enumerate(steps, start=1):
            transformation = _build_transformation(spec)
            name = getattr(transformation, "name", transformation.__class__.__name__)
            try:
                result = transformation.apply(current)
                current = validate_image(result)
                if isinstance(transformation, FormatConversionTransformation):
                    output_format = current.format
                elif current.format:
                    output_format = current.format
            except (InvalidTransformationError, ImageValidationError):
                raise
            except Exception as exc:
                raise TransformationExecutionError(f"Transformation {index} ({name}) failed: {exc}") from exc

        current.format = output_format
        return current

    def process(self, source: ImageSource, transformations: Iterable[TransformationSpec]) -> Image.Image:
        """Load a supported image source, then execute its ordered pipeline."""
        return self.execute(load_image(source), transformations)

    def process_to_bytes(
        self,
        source: ImageSource,
        transformations: Iterable[TransformationSpec],
        *,
        image_format: str | None = None,
        quality: int | None = None,
    ) -> bytes:
        """Process an image and encode the result as a standalone byte string."""
        output = self.process(source, transformations)
        return encode_image(output, image_format, quality=quality)


def process_image(source: ImageSource, transformations: Iterable[TransformationSpec]) -> Image.Image:
    """Convenience function for loading and processing one image."""
    return PipelineExecutor().process(source, transformations)
