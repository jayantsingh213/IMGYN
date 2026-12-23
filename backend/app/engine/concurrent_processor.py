"""Thread-pool based processing for independent images in a batch."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from threading import Lock

from PIL import Image

from .image_loader import ImageSource
from .models import (
    BatchResult,
    BatchSnapshot,
    ImageProcessingStatus,
    ImageResult,
    ImageStatus,
)
from .pipeline import PipelineExecutor, TransformationSpec

logger = logging.getLogger(__name__)
StatusCallback = Callable[[BatchSnapshot], None]


class _BatchState:
    """Per-call state guarded by one lock; never shared between batches."""

    def __init__(self, max_workers: int, on_status_change: StatusCallback | None) -> None:
        self.max_workers = max_workers
        self.on_status_change = on_status_change
        self._lock = Lock()
        self._callback_lock = Lock()
        self._statuses: dict[int, ImageStatus] = {}
        self._peak_processing_images = 0

    def register(self, sequence_id: int) -> None:
        with self._lock:
            self._statuses[sequence_id] = ImageStatus(sequence_id, ImageProcessingStatus.PENDING)
            snapshot = self._snapshot_unlocked()
        self._notify(snapshot)

    def transition(self, sequence_id: int, status: ImageProcessingStatus, error_message: str | None = None) -> None:
        with self._lock:
            previous = self._statuses[sequence_id].status
            allowed = {
                ImageProcessingStatus.PENDING: {ImageProcessingStatus.PROCESSING},
                ImageProcessingStatus.PROCESSING: {ImageProcessingStatus.COMPLETED, ImageProcessingStatus.FAILED},
                ImageProcessingStatus.COMPLETED: set(),
                ImageProcessingStatus.FAILED: set(),
            }
            if status not in allowed[previous]:
                raise RuntimeError(f"Invalid image state transition: {previous.value} -> {status.value}.")
            self._statuses[sequence_id] = ImageStatus(sequence_id, status, error_message)
            processing = sum(item.status is ImageProcessingStatus.PROCESSING for item in self._statuses.values())
            self._peak_processing_images = max(self._peak_processing_images, processing)
            snapshot = self._snapshot_unlocked()
        self._notify(snapshot)

    def snapshot(self) -> BatchSnapshot:
        with self._lock:
            return self._snapshot_unlocked()

    def _snapshot_unlocked(self) -> BatchSnapshot:
        statuses = tuple(self._statuses[key] for key in sorted(self._statuses))
        counts = {status: 0 for status in ImageProcessingStatus}
        for item in statuses:
            counts[item.status] += 1
        total = len(statuses)
        terminal = counts[ImageProcessingStatus.COMPLETED] + counts[ImageProcessingStatus.FAILED]
        progress = 100.0 if total == 0 else round(terminal * 100 / total, 2)
        return BatchSnapshot(
            total_images=total,
            completed_images=counts[ImageProcessingStatus.COMPLETED],
            failed_images=counts[ImageProcessingStatus.FAILED],
            pending_images=counts[ImageProcessingStatus.PENDING],
            processing_images=counts[ImageProcessingStatus.PROCESSING],
            max_workers=self.max_workers,
            peak_processing_images=self._peak_processing_images,
            progress_percent=progress,
            image_statuses=statuses,
        )

    def _notify(self, snapshot: BatchSnapshot) -> None:
        if self.on_status_change is None:
            return
        # Serialize callback delivery. Callback failures are logged but cannot
        # turn a successful image operation into a failed job.
        with self._callback_lock:
            try:
                self.on_status_change(snapshot)
            except Exception:  # noqa: BLE001 - observer code is outside worker processing
                logger.exception("Batch status callback failed")


class ConcurrentImageProcessor:
    """Process image inputs concurrently while preserving input result order.

    Each call creates an isolated :class:`ThreadPoolExecutor` and batch state.
    The configured worker count is therefore a strict upper bound on tasks
    executing at the same time in that call. Different images use the existing
    sequential :class:`PipelineExecutor` independently.
    """

    def __init__(self, max_workers: int = 4, pipeline_executor: PipelineExecutor | None = None) -> None:
        if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
            raise ValueError("max_workers must be a positive integer.")
        self.max_workers = max_workers
        self.pipeline_executor = pipeline_executor or PipelineExecutor()

    def process_batch(
        self,
        images: Iterable[ImageSource],
        transformations: Iterable[TransformationSpec] = (),
        *,
        on_status_change: StatusCallback | None = None,
    ) -> BatchResult:
        """Process an iterable of images with one ordered pipeline per image.

        Sequence IDs are zero-based and assigned in input order. Failures are
        returned as failed image results while the executor continues with
        other items. ``on_status_change`` receives immutable snapshots from
        the calling/worker threads as the batch advances.
        """
        if images is None:
            raise ValueError("images must be an iterable, not None.")
        try:
            ordered_transformations = tuple(transformations)
        except TypeError as exc:
            raise ValueError("transformations must be an iterable.") from exc

        state = _BatchState(self.max_workers, on_status_change)
        futures: dict[Future[ImageResult], int] = {}
        completed_results: dict[int, ImageResult] = {}

        with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="image-worker") as pool:
            try:
                for sequence_id, source in enumerate(images):
                    state.register(sequence_id)
                    future = pool.submit(self._process_one, sequence_id, source, ordered_transformations, state)
                    futures[future] = sequence_id
            except Exception:
                # Executor context waits for already submitted jobs. Input
                # iterator failures have no image sequence to attach to, so
                # surface that programming/input-source error to the caller.
                for future in futures:
                    future.cancel()
                raise

            for future in as_completed(futures):
                sequence_id = futures[future]
                try:
                    completed_results[sequence_id] = future.result()
                except Exception as exc:  # defensive boundary around worker implementation
                    message = f"{type(exc).__name__}: {exc}"
                    completed_results[sequence_id] = ImageResult(
                        sequence_id=sequence_id,
                        status=ImageProcessingStatus.FAILED,
                        error_message=message,
                    )
                    logger.exception("Unexpected worker failure for image %d", sequence_id)

        ordered_results = tuple(completed_results[index] for index in range(len(completed_results)))
        final_state = state.snapshot()
        return BatchResult(
            results=ordered_results,
            max_workers=self.max_workers,
            peak_processing_images=final_state.peak_processing_images,
        )

    def _process_one(
        self,
        sequence_id: int,
        source: ImageSource,
        transformations: tuple[TransformationSpec, ...],
        state: _BatchState,
    ) -> ImageResult:
        state.transition(sequence_id, ImageProcessingStatus.PROCESSING)
        try:
            output: Image.Image = self.pipeline_executor.process(source, transformations)
        except Exception as exc:  # each input failure is isolated to its result
            message = f"{type(exc).__name__}: {exc}"
            state.transition(sequence_id, ImageProcessingStatus.FAILED, message)
            return ImageResult(sequence_id, ImageProcessingStatus.FAILED, error_message=message)
        state.transition(sequence_id, ImageProcessingStatus.COMPLETED)
        return ImageResult(sequence_id, ImageProcessingStatus.COMPLETED, image=output)


def process_batch(
    images: Iterable[ImageSource],
    transformations: Iterable[TransformationSpec] = (),
    *,
    max_workers: int = 4,
    on_status_change: StatusCallback | None = None,
) -> BatchResult:
    """Convenience function for processing one independent image batch."""
    return ConcurrentImageProcessor(max_workers=max_workers).process_batch(
        images,
        transformations,
        on_status_change=on_status_change,
    )
