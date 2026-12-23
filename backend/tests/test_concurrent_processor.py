from __future__ import annotations

from io import BytesIO
from threading import Event, Lock, Thread

import pytest
from PIL import Image

from app.engine import (
    ConcurrentImageProcessor,
    ImageProcessingStatus,
    PipelineExecutor,
)


def png_bytes(color: str = "red", size: tuple[int, int] = (16, 12)) -> bytes:
    stream = BytesIO()
    Image.new("RGB", size, color).save(stream, format="PNG")
    return stream.getvalue()


class TrackingExecutor:
    """Small pipeline stand-in that measures concurrent calls safely."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.active = 0
        self.peak = 0

    def process(self, source: object, transformations: object) -> Image.Image:
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            return Image.new("RGB", (2, 2), "blue")
        finally:
            with self.lock:
                self.active -= 1


def test_processes_images_concurrently_and_respects_worker_limit() -> None:
    started = Event()
    release = Event()
    lock = Lock()
    active = 0
    peak = 0

    class GatedExecutor:
        def process(self, source: object, transformations: object) -> Image.Image:
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
                if active == 3:
                    started.set()
            assert release.wait(3), "test did not release worker gate"
            with lock:
                active -= 1
            return Image.new("RGB", (2, 2))

    output: list[object] = []
    thread = Thread(target=lambda: output.append(ConcurrentImageProcessor(3, GatedExecutor()).process_batch(range(12))))
    thread.start()
    try:
        assert started.wait(3), "three workers did not start concurrently"
        with lock:
            assert peak == 3
        release.set()
    finally:
        release.set()
        thread.join(5)
    assert not thread.is_alive()
    result = output[0]
    assert result.max_workers == 3  # type: ignore[attr-defined]
    assert result.peak_processing_images == 3  # type: ignore[attr-defined]
    assert result.total_images == 12  # type: ignore[attr-defined]


def test_results_keep_input_order_when_completion_order_differs() -> None:
    slow_started = Event()
    fast_finished = Event()
    completion_order: list[str] = []
    lock = Lock()

    class OutOfOrderExecutor:
        def process(self, source: object, transformations: object) -> Image.Image:
            if source == "slow":
                slow_started.set()
                assert fast_finished.wait(3)
            else:
                assert slow_started.wait(3)
                with lock:
                    completion_order.append("fast")
                fast_finished.set()
            with lock:
                if source == "slow":
                    completion_order.append("slow")
            return Image.new("RGB", (1, 1))

    result = ConcurrentImageProcessor(2, OutOfOrderExecutor()).process_batch(["slow", "fast"])  # type: ignore[arg-type]
    assert completion_order == ["fast", "slow"]
    assert [item.sequence_id for item in result.results] == [0, 1]
    assert [item.status for item in result.results] == [ImageProcessingStatus.COMPLETED] * 2


def test_failure_isolated_and_other_images_complete() -> None:
    result = ConcurrentImageProcessor(2).process_batch([b"not an image", png_bytes()])
    assert [item.status for item in result.results] == [ImageProcessingStatus.FAILED, ImageProcessingStatus.COMPLETED]
    assert "CorruptImageError" in (result.results[0].error_message or "")
    assert result.failed_images == 1
    assert result.completed_images == 1
    assert result.progress_percent == 100


def test_transformation_failure_is_isolated_per_image() -> None:
    class FailOnRed:
        name = "fail_on_red"

        def apply(self, image: Image.Image) -> Image.Image:
            if image.getpixel((0, 0))[0] > 200:
                raise RuntimeError("red image rejected")
            return image.copy()

    result = ConcurrentImageProcessor(2).process_batch(
        [png_bytes("red"), png_bytes("green")],
        [FailOnRed()],
    )
    assert [item.status for item in result.results] == [
        ImageProcessingStatus.FAILED,
        ImageProcessingStatus.COMPLETED,
    ]
    assert "red image rejected" in (result.results[0].error_message or "")


def test_status_transitions_and_final_counters() -> None:
    snapshots = []
    result = ConcurrentImageProcessor(1).process_batch(
        [png_bytes(), b"bad"],
        on_status_change=snapshots.append,
    )
    assert result.total_images == 2
    assert result.completed_images == 1
    assert result.failed_images == 1
    assert result.pending_images == result.processing_images == 0
    assert result.progress_percent == 100
    assert [item.status for item in result.image_statuses] == [
        ImageProcessingStatus.COMPLETED,
        ImageProcessingStatus.FAILED,
    ]
    assert snapshots
    assert snapshots[-1].completed_images + snapshots[-1].failed_images == 2
    assert any(snapshot.processing_images == 1 for snapshot in snapshots)


def test_real_pipeline_runs_transformations_sequentially_per_image() -> None:
    result = ConcurrentImageProcessor(2, PipelineExecutor()).process_batch(
        [png_bytes(), png_bytes("green")],
        [{"type": "resize", "width": 8, "height": 6}, {"type": "grayscale"}],
    )
    assert all(item.status is ImageProcessingStatus.COMPLETED for item in result.results)
    assert all(item.image is not None and item.image.size == (8, 6) for item in result.results)
    assert all(item.image is not None and item.image.mode == "L" for item in result.results)


def test_empty_batch_and_single_worker() -> None:
    empty = ConcurrentImageProcessor(4).process_batch([])
    assert empty.total_images == empty.completed_images == empty.failed_images == 0
    assert empty.progress_percent == 100

    executor = TrackingExecutor()
    result = ConcurrentImageProcessor(1, executor).process_batch(range(40))
    assert result.total_images == result.completed_images == 40
    assert executor.peak == result.peak_processing_images == 1


def test_stress_batch_preserves_all_sequence_ids() -> None:
    result = ConcurrentImageProcessor(6).process_batch([png_bytes() for _ in range(120)])
    assert result.total_images == result.completed_images == 120
    assert [item.sequence_id for item in result.results] == list(range(120))
    assert result.peak_processing_images <= result.max_workers == 6


@pytest.mark.parametrize("workers", [0, -1, True, 1.5])
def test_worker_count_must_be_positive_integer(workers: object) -> None:
    with pytest.raises(ValueError, match="positive integer"):
        ConcurrentImageProcessor(workers)  # type: ignore[arg-type]
