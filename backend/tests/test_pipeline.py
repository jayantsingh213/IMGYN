from dataclasses import dataclass
from io import BytesIO

import pytest
from PIL import Image

from app.engine import (
    InvalidTransformationError,
    PipelineExecutor,
    UnsupportedTransformationError,
    encode_image,
    process_image,
)
from app.engine.transformations import GrayscaleTransformation, ResizeTransformation


def png_bytes(size: tuple[int, int] = (24, 12)) -> bytes:
    output = BytesIO()
    Image.new("RGB", size, "#cc5588").save(output, format="PNG")
    return output.getvalue()


def test_pipeline_preserves_order_and_passes_each_output_forward() -> None:
    calls: list[tuple[str, tuple[int, int]]] = []

    @dataclass
    class RecordAndResize:
        name: str
        size: tuple[int, int] | None = None

        def apply(self, image: Image.Image) -> Image.Image:
            calls.append((self.name, image.size))
            return Image.new(image.mode, self.size, 25) if self.size else image.copy()

    executor = PipelineExecutor()
    output = executor.execute(Image.new("RGB", (24, 12)), [RecordAndResize("first", (10, 8)), RecordAndResize("second")])

    assert calls == [("first", (24, 12)), ("second", (10, 8))]
    assert output.size == (10, 8)


def test_pipeline_applies_mapping_configs_in_sequence() -> None:
    output = process_image(png_bytes(), [
        {"type": "resize", "width": 8, "height": 8, "fit": "contain"},
        {"type": "grayscale"},
        {"type": "format conversion", "format": "PNG"},
    ])

    assert output.size == (8, 4)
    assert output.mode == "L"
    assert output.format == "PNG"


def test_pipeline_accepts_reusable_transformation_objects() -> None:
    output = PipelineExecutor().process(png_bytes(), [ResizeTransformation(12, 12), GrayscaleTransformation()])

    assert output.size == (12, 6)
    assert output.mode == "L"


def test_pipeline_rejects_unsupported_and_invalid_specs() -> None:
    executor = PipelineExecutor()
    image = Image.new("RGB", (4, 4))

    with pytest.raises(UnsupportedTransformationError):
        executor.execute(image, [{"type": "pixelate"}])
    with pytest.raises(InvalidTransformationError):
        executor.execute(image, [{"type": "resize", "width": 4}])
    with pytest.raises(InvalidTransformationError):
        executor.execute(image, None)  # type: ignore[arg-type]


def test_pipeline_rejects_invalid_transformation_parameters() -> None:
    with pytest.raises(InvalidTransformationError):
        process_image(png_bytes(), [{"type": "gaussian_blur", "radius": -1}])


def test_process_to_bytes_encodes_final_image() -> None:
    data = PipelineExecutor().process_to_bytes(
        png_bytes(),
        [{"type": "resize", "width": 10, "height": 10}, {"type": "format_conversion", "format": "JPEG"}],
    )
    result = Image.open(BytesIO(data))
    result.load()

    assert result.format == "JPEG"
    assert result.size == (10, 5)


def test_encode_image_defaults_to_png() -> None:
    data = encode_image(Image.new("RGBA", (6, 5), (255, 0, 0, 120)))
    result = Image.open(BytesIO(data))
    result.load()

    assert result.format == "PNG"
    assert result.mode == "RGBA"
