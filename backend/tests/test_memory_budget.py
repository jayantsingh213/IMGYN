from __future__ import annotations

from io import BytesIO
from threading import Event, Lock, Thread

import pytest
from PIL import Image

from app.engine import ConcurrentImageProcessor, ImageProcessingStatus
from app.engine.memory_budget import FIFOByteBudget, measure_image_data_size


def png_bytes(color: str = "purple", size: tuple[int, int] = (12, 8)) -> bytes:
    stream = BytesIO()
    Image.new("RGB", size, color).save(stream, format="PNG")
    return stream.getvalue()


class DelayedExecutor:
    def __init__(self, gates: dict[bytes, tuple[Event, Event]] | None = None) -> None:
        self.gates = gates or {}
        self.lock = Lock()
        self.started: list[bytes] = []
        self.active = 0
        self.peak = 0

    def process(self, source: bytes, transformations: object) -> Image.Image:
        with self.lock:
            self.started.append(source)
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            if source in self.gates:
                began, release = self.gates[source]
                began.set()
                assert release.wait(5), "test did not release image worker"
            return Image.new("RGB", (1, 1))
        finally:
            with self.lock:
                self.active -= 1


def test_byte_budget_admission_is_fifo_and_never_exceeds_limit() -> None:
    budget = FIFOByteBudget(10)
    assert budget.reserve(0, 7)
    second_admitted = Event()
    second_waiting = Event()
    release_second = Event()
    third_admitted = Event()
    third_waiting = Event()
    order: list[int] = []

    def reserve_and_hold(
        sequence_id: int,
        size: int,
        admitted: Event,
        waiting: Event,
        release: Event | None = None,
    ) -> None:
        assert budget.reserve(sequence_id, size, on_waiting=waiting.set)
        order.append(sequence_id)
        admitted.set()
        if release is not None:
            assert release.wait(5)
        budget.release(sequence_id)

    second = Thread(target=reserve_and_hold, args=(1, 5, second_admitted, second_waiting, release_second))
    third = Thread(target=reserve_and_hold, args=(2, 2, third_admitted, third_waiting))
    second.start()
    assert second_waiting.wait(3)
    third.start()
    assert third_waiting.wait(3)
    assert not third_admitted.is_set()  # two bytes fit, but the five-byte head is blocked
    budget.release(0)
    try:
        assert second_admitted.wait(3)
        assert budget.snapshot()["reserved_bytes"] <= 10
        assert budget.snapshot()["reserved_bytes"] <= 10
    finally:
        release_second.set()
        second.join(5)
        third.join(5)
    assert order == [1, 2]
    metrics = budget.snapshot()
    assert metrics["reserved_bytes"] == 0
    assert metrics["peak_reserved_bytes"] <= 10
    assert metrics["waiting_images"] == 0


def test_processor_keeps_generator_lazy_while_fifo_head_is_blocked() -> None:
    first_source, second_source, small_later = b"1234567", b"12345", b"xy"
    first_began, release_first = Event(), Event()
    second_began, release_second = Event(), Event()
    third_yielded = Event()
    executor = DelayedExecutor({
        first_source: (first_began, release_first),
        second_source: (second_began, release_second),
    })
    snapshots = []

    def sources():
        yield first_source
        yield second_source
        third_yielded.set()
        yield small_later

    output: list[object] = []
    thread = Thread(target=lambda: output.append(
        ConcurrentImageProcessor(2, executor, memory_budget_bytes=10).process_batch(
            sources(), on_status_change=snapshots.append
        )
    ))
    thread.start()
    try:
        assert first_began.wait(3)
        assert not third_yielded.is_set()
        release_first.set()
        assert second_began.wait(3)
        assert third_yielded.wait(3)
        release_second.set()
    finally:
        release_first.set()
        release_second.set()
        thread.join(5)
    assert not thread.is_alive()
    result = output[0]
    assert result.admitted_images == 3  # type: ignore[attr-defined]
    assert result.reserved_bytes == 0  # type: ignore[attr-defined]
    assert result.peak_reserved_bytes <= 10  # type: ignore[attr-defined]
    assert [item.sequence_id for item in result.results] == [0, 1, 2]  # type: ignore[attr-defined]
    assert any(snapshot.waiting_images >= 1 for snapshot in snapshots)


def test_memory_is_released_after_success_and_processing_failure() -> None:
    valid = png_bytes()
    result = ConcurrentImageProcessor(2, memory_budget_bytes=len(valid) * 2).process_batch([valid, b"corrupt"])
    assert [item.status for item in result.results] == [ImageProcessingStatus.COMPLETED, ImageProcessingStatus.FAILED]
    assert result.reserved_bytes == 0
    assert result.available_bytes == result.memory_budget_bytes
    assert result.admitted_images == 2
    assert result.peak_reserved_bytes <= result.memory_budget_bytes


def test_admitted_images_process_concurrently_within_worker_and_byte_limits() -> None:
    first_began, release_first = Event(), Event()
    second_began, release_second = Event(), Event()
    executor = DelayedExecutor({
        b"first": (first_began, release_first),
        b"other": (second_began, release_second),
    })
    output: list[object] = []
    # The two sources have equal measured size so they fit exactly together.
    sources = [b"first", b"other"]
    thread = Thread(target=lambda: output.append(
        ConcurrentImageProcessor(2, executor, memory_budget_bytes=10).process_batch(sources)
    ))
    thread.start()
    try:
        assert first_began.wait(3)
        assert second_began.wait(3)
        assert executor.peak == 2
    finally:
        release_first.set()
        release_second.set()
        thread.join(5)
    assert not thread.is_alive()
    result = output[0]
    assert result.completed_images == 2  # type: ignore[attr-defined]
    assert result.peak_reserved_bytes == 10  # type: ignore[attr-defined]
    assert result.reserved_bytes == 0  # type: ignore[attr-defined]


def test_oversized_image_is_rejected_and_later_input_runs() -> None:
    valid = png_bytes()
    result = ConcurrentImageProcessor(2, memory_budget_bytes=len(valid)).process_batch([b"z" * (len(valid) + 1), valid])
    assert [item.status for item in result.results] == [ImageProcessingStatus.FAILED, ImageProcessingStatus.COMPLETED]
    assert "exceeding the configured memory budget" in (result.results[0].error_message or "")
    assert result.rejected_images == 1
    assert result.admitted_images == 1
    assert result.reserved_bytes == 0


def test_size_measurement_is_consistent_and_restores_stream_position() -> None:
    data = b"abcdef"
    stream = BytesIO(data)
    stream.seek(2)
    assert measure_image_data_size(data) == 6
    assert measure_image_data_size(stream) == 4
    assert stream.tell() == 2
    assert measure_image_data_size(Image.new("RGB", (3, 2))) == 18


def test_many_images_under_small_budget_leave_no_reservations() -> None:
    payload = png_bytes()
    budget_size = len(payload) * 3
    executor = DelayedExecutor()
    result = ConcurrentImageProcessor(4, executor, memory_budget_bytes=budget_size).process_batch([payload] * 150)
    assert result.total_images == result.completed_images == 150
    assert result.peak_reserved_bytes <= budget_size
    assert result.reserved_bytes == 0
    assert result.available_bytes == budget_size
    assert executor.peak <= 4
    assert result.waiting_images == 0


def test_budget_rejects_invalid_values_and_double_release() -> None:
    for value in (0, -1, True, 1.5):
        with pytest.raises(ValueError):
            FIFOByteBudget(value)  # type: ignore[arg-type]
    budget = FIFOByteBudget(10)
    assert budget.reserve(4, 5)
    budget.release(4)
    with pytest.raises(RuntimeError, match="No active memory reservation"):
        budget.release(4)
    assert budget.snapshot()["reserved_bytes"] == 0
