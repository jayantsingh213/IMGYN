"""Concurrent image processing with FIFO memory-budget admission."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from threading import Lock

from PIL import Image

from .image_loader import ImageSource
from .memory_budget import FIFOByteBudget, measure_image_data_size
from .models import BatchResult, BatchSnapshot, ImageProcessingStatus, ImageResult, ImageStatus
from .pipeline import PipelineExecutor, TransformationSpec

logger = logging.getLogger(__name__)
StatusCallback = Callable[[BatchSnapshot], None]
ResultCallback = Callable[[ImageResult], None]
DEFAULT_MEMORY_BUDGET_BYTES = 512 * 1024 * 1024


class _BatchState:
    """Per-call status state guarded independently of the byte ledger."""

    def __init__(self, max_workers: int, budget: FIFOByteBudget, on_status_change: StatusCallback | None) -> None:
        self.max_workers = max_workers
        self.budget = budget
        self.on_status_change = on_status_change
        self._lock = Lock()
        self._callback_lock = Lock()
        self._statuses: dict[int, ImageStatus] = {}
        self._peak_processing_images = 0

    def register(self, sequence_id: int) -> None:
        with self._lock:
            self._statuses[sequence_id] = ImageStatus(sequence_id, ImageProcessingStatus.PENDING)
        self.notify_current()

    def transition(self, sequence_id: int, status: ImageProcessingStatus, error_message: str | None = None) -> None:
        with self._lock:
            previous = self._statuses[sequence_id].status
            allowed = {
                ImageProcessingStatus.PENDING: {ImageProcessingStatus.PROCESSING, ImageProcessingStatus.FAILED},
                ImageProcessingStatus.PROCESSING: {ImageProcessingStatus.COMPLETED, ImageProcessingStatus.FAILED},
                ImageProcessingStatus.COMPLETED: set(),
                ImageProcessingStatus.FAILED: set(),
            }
            if status not in allowed[previous]:
                raise RuntimeError(f"Invalid image state transition: {previous.value} -> {status.value}.")
            self._statuses[sequence_id] = ImageStatus(sequence_id, status, error_message)
            self._peak_processing_images = max(
                self._peak_processing_images,
                sum(item.status is ImageProcessingStatus.PROCESSING for item in self._statuses.values()),
            )
        self.notify_current()

    def notify_current(self) -> None:
        if self.on_status_change is not None:
            self._notify(self.snapshot())

    def snapshot(self) -> BatchSnapshot:
        with self._lock:
            statuses = tuple(self._statuses[key] for key in sorted(self._statuses))
            counts = {status: 0 for status in ImageProcessingStatus}
            for item in statuses:
                counts[item.status] += 1
            total = len(statuses)
            terminal = counts[ImageProcessingStatus.COMPLETED] + counts[ImageProcessingStatus.FAILED]
            progress = 100.0 if total == 0 else round(terminal * 100 / total, 2)
            peak_processing = self._peak_processing_images
        memory = self.budget.snapshot()
        return BatchSnapshot(
            total_images=total,
            completed_images=counts[ImageProcessingStatus.COMPLETED],
            failed_images=counts[ImageProcessingStatus.FAILED],
            pending_images=counts[ImageProcessingStatus.PENDING],
            processing_images=counts[ImageProcessingStatus.PROCESSING],
            max_workers=self.max_workers,
            peak_processing_images=peak_processing,
            progress_percent=progress,
            image_statuses=statuses,
            **memory,
        )

    def _notify(self, snapshot: BatchSnapshot) -> None:
        try:
            with self._callback_lock:
                self.on_status_change(snapshot)  # type: ignore[misc]
        except Exception:
            logger.exception("Batch status callback failed")


class ConcurrentImageProcessor:
    """Process independent images concurrently under a FIFO input-byte budget.

    Original data size is the encoded source length for bytes, file size for a
    path, remaining length for a seekable stream, or decoded pixel-buffer size
    for a Pillow image. This reservation controls admission only; outputs and
    transformation intermediates mean it cannot guarantee total process RAM.
    """

    def __init__(
        self,
        max_workers: int = 4,
        pipeline_executor: PipelineExecutor | None = None,
        *,
        memory_budget_bytes: int = DEFAULT_MEMORY_BUDGET_BYTES,
    ) -> None:
        if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
            raise ValueError("max_workers must be a positive integer.")
        # Validate the budget at construction; each batch receives its own ledger.
        FIFOByteBudget(memory_budget_bytes)
        self.max_workers = max_workers
        self.memory_budget_bytes = memory_budget_bytes
        self.pipeline_executor = pipeline_executor or PipelineExecutor()

    def process_batch(
        self,
        images: Iterable[ImageSource],
        transformations: Iterable[TransformationSpec] = (),
        *,
        on_status_change: StatusCallback | None = None,
        on_result: ResultCallback | None = None,
    ) -> BatchResult:
        """Consume inputs lazily and process admitted images concurrently.

        The producer measures and reserves one input before requesting the
        next. A blocked head therefore prevents later, smaller images from
        bypassing it. Sequence IDs are assigned in source iteration order.
        """
        if images is None:
            raise ValueError("images must be an iterable, not None.")
        try:
            ordered_transformations = tuple(transformations)
        except TypeError as exc:
            raise ValueError("transformations must be an iterable.") from exc

        budget = FIFOByteBudget(self.memory_budget_bytes)
        state = _BatchState(self.max_workers, budget, on_status_change)
        futures: dict[Future[ImageResult], int] = {}
        completed_results: dict[int, ImageResult] = {}

        def record_result(result: ImageResult) -> None:
            completed_results[result.sequence_id] = result
            if on_result is not None:
                try:
                    on_result(result)
                except Exception:
                    logger.exception("Batch result callback failed for image %d", result.sequence_id)

        with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="image-worker") as pool:
            for sequence_id, source in enumerate(images):
                state.register(sequence_id)
                try:
                    size_bytes = measure_image_data_size(source)
                except Exception as exc:
                    message = f"Could not measure original image data: {type(exc).__name__}: {exc}"
                    state.transition(sequence_id, ImageProcessingStatus.FAILED, message)
                    record_result(ImageResult(sequence_id, ImageProcessingStatus.FAILED, error_message=message))
                    continue

                try:
                    admitted = budget.reserve(sequence_id, size_bytes, on_waiting=state.notify_current)
                except Exception as exc:
                    message = f"Memory admission failed: {type(exc).__name__}: {exc}"
                    state.transition(sequence_id, ImageProcessingStatus.FAILED, message)
                    record_result(ImageResult(sequence_id, ImageProcessingStatus.FAILED, error_message=message))
                    continue
                state.notify_current()
                if not admitted:
                    message = (
                        f"Image requires {size_bytes} bytes, exceeding the configured "
                        f"memory budget of {self.memory_budget_bytes} bytes."
                    )
                    state.transition(sequence_id, ImageProcessingStatus.FAILED, message)
                    record_result(ImageResult(sequence_id, ImageProcessingStatus.FAILED, error_message=message))
                    continue

                try:
                    future = pool.submit(
                        self._process_one,
                        sequence_id,
                        source,
                        ordered_transformations,
                        state,
                        budget,
                    )
                    futures[future] = sequence_id
                except Exception as exc:
                    budget.release(sequence_id)
                    state.notify_current()
                    message = f"Could not schedule image: {type(exc).__name__}: {exc}"
                    state.transition(sequence_id, ImageProcessingStatus.FAILED, message)
                    completed_results[sequence_id] = ImageResult(sequence_id, ImageProcessingStatus.FAILED, error_message=message)

            for future in as_completed(futures):
                sequence_id = futures[future]
                try:
                    record_result(future.result())
                except Exception as exc:
                    message = f"Unexpected worker failure: {type(exc).__name__}: {exc}"
                    record_result(ImageResult(sequence_id, ImageProcessingStatus.FAILED, error_message=message))
                    logger.exception("Unexpected worker failure for image %d", sequence_id)

        ordered_results = tuple(completed_results[index] for index in range(len(completed_results)))
        final = state.snapshot()
        return BatchResult(
            results=ordered_results,
            max_workers=self.max_workers,
            peak_processing_images=final.peak_processing_images,
            memory_budget_bytes=final.memory_budget_bytes,
            reserved_bytes=final.reserved_bytes,
            available_bytes=final.available_bytes,
            peak_reserved_bytes=final.peak_reserved_bytes,
            waiting_images=final.waiting_images,
            admitted_images=final.admitted_images,
            rejected_images=final.rejected_images,
        )

    def _process_one(
        self,
        sequence_id: int,
        source: ImageSource,
        transformations: tuple[TransformationSpec, ...],
        state: _BatchState,
        budget: FIFOByteBudget,
    ) -> ImageResult:
        state.transition(sequence_id, ImageProcessingStatus.PROCESSING)
        try:
            output: Image.Image = self.pipeline_executor.process(source, transformations)
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            state.transition(sequence_id, ImageProcessingStatus.FAILED, message)
            return ImageResult(sequence_id, ImageProcessingStatus.FAILED, error_message=message)
        else:
            state.transition(sequence_id, ImageProcessingStatus.COMPLETED)
            return ImageResult(sequence_id, ImageProcessingStatus.COMPLETED, image=output)
        finally:
            budget.release(sequence_id)
            state.notify_current()


def process_batch(
    images: Iterable[ImageSource],
    transformations: Iterable[TransformationSpec] = (),
    *,
    max_workers: int = 4,
    memory_budget_bytes: int = DEFAULT_MEMORY_BUDGET_BYTES,
    on_status_change: StatusCallback | None = None,
    on_result: ResultCallback | None = None,
) -> BatchResult:
    """Convenience function for processing one independent image batch."""
    return ConcurrentImageProcessor(
        max_workers=max_workers,
        memory_budget_bytes=memory_budget_bytes,
    ).process_batch(images, transformations, on_status_change=on_status_change, on_result=on_result)
