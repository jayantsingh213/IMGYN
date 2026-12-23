from __future__ import annotations

from io import BytesIO
from threading import Lock
import time

import pytest
from PIL import Image, ImageDraw

from app.engine import ConcurrentImageProcessor, ImageProcessingStatus, PipelineExecutor


def generated_payload(index: int) -> bytes:
    """Create repeatable, varied PNG/JPEG/WebP test data without fixtures on disk."""
    width = 128 + (index % 4) * 17
    height = 96 + (index % 3) * 19
    image = Image.new("RGB", (width, height), ((index * 29) % 256, (index * 47) % 256, (index * 71) % 256))
    draw = ImageDraw.Draw(image)
    draw.rectangle((index % 50, 5, width // 2, height // 2), outline="white", width=3)
    stream = BytesIO()
    image.save(stream, format=("PNG", "JPEG", "WEBP")[index % 3], quality=80)
    return stream.getvalue()


@pytest.mark.stress
@pytest.mark.parametrize("image_count", [10, 50, 100, 250])
def test_stress_workloads_preserve_results_and_resource_invariants(image_count: int) -> None:
    payloads = [generated_payload(index) for index in range(image_count)]
    failed_ids = {index for index in range(image_count) if index % 47 == 0}
    sources = (b"corrupted stress fixture" if index in failed_ids else payload for index, payload in enumerate(payloads))
    budget = max(len(payload) for payload in payloads) * 4
    guard = Lock()
    active = 0
    peak_active = 0

    class MeasuredPipeline:
        def process(self, source: object, transformations: object) -> Image.Image:
            nonlocal active, peak_active
            with guard:
                active += 1
                peak_active = max(peak_active, active)
            try:
                time.sleep(0.001)
                return PipelineExecutor().process(source, transformations)  # type: ignore[arg-type]
            finally:
                with guard:
                    active -= 1

    snapshots = []
    result = ConcurrentImageProcessor(4, MeasuredPipeline(), memory_budget_bytes=budget).process_batch(
        sources,
        [{"type": "resize", "width": 80, "height": 60}],
        on_status_change=snapshots.append,
    )

    assert result.total_images == image_count
    assert [item.sequence_id for item in result.results] == list(range(image_count))
    assert result.failed_images == len(failed_ids)
    assert result.completed_images == image_count - len(failed_ids)
    assert {item.sequence_id for item in result.results if item.status is ImageProcessingStatus.FAILED} == failed_ids
    assert result.peak_processing_images <= result.max_workers == 4
    assert peak_active <= 4
    assert result.peak_reserved_bytes <= budget
    assert result.reserved_bytes == 0
    assert result.available_bytes == budget
    assert result.waiting_images == 0
    assert all(snapshot.reserved_bytes <= snapshot.memory_budget_bytes for snapshot in snapshots)
    assert all(snapshot.reserved_bytes >= 0 for snapshot in snapshots)

