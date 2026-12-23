"""Immutable result and status models for image batch processing."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from PIL import Image


class ImageProcessingStatus(str, Enum):
    """Lifecycle state for a single image in a batch."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True)
class ImageStatus:
    """Status and optional error details for one sequence position."""

    sequence_id: int
    status: ImageProcessingStatus
    error_message: str | None = None


@dataclass(frozen=True)
class ImageResult:
    """Final outcome for one image, preserving its original sequence ID."""

    sequence_id: int
    status: ImageProcessingStatus
    image: Image.Image | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class BatchSnapshot:
    """Thread-safe point-in-time batch counters and per-image states."""

    total_images: int
    completed_images: int
    failed_images: int
    pending_images: int
    processing_images: int
    max_workers: int
    peak_processing_images: int
    progress_percent: float
    image_statuses: tuple[ImageStatus, ...]
    memory_budget_bytes: int = 0
    reserved_bytes: int = 0
    available_bytes: int = 0
    peak_reserved_bytes: int = 0
    waiting_images: int = 0
    admitted_images: int = 0
    rejected_images: int = 0


@dataclass(frozen=True)
class BatchResult:
    """Ordered results and final status summary for one batch."""

    results: tuple[ImageResult, ...]
    max_workers: int
    peak_processing_images: int
    memory_budget_bytes: int = 0
    reserved_bytes: int = 0
    available_bytes: int = 0
    peak_reserved_bytes: int = 0
    waiting_images: int = 0
    admitted_images: int = 0
    rejected_images: int = 0

    @property
    def total_images(self) -> int:
        return len(self.results)

    @property
    def completed_images(self) -> int:
        return sum(result.status is ImageProcessingStatus.COMPLETED for result in self.results)

    @property
    def failed_images(self) -> int:
        return sum(result.status is ImageProcessingStatus.FAILED for result in self.results)

    @property
    def pending_images(self) -> int:
        return sum(result.status is ImageProcessingStatus.PENDING for result in self.results)

    @property
    def processing_images(self) -> int:
        return sum(result.status is ImageProcessingStatus.PROCESSING for result in self.results)

    @property
    def progress_percent(self) -> float:
        """Percentage of images that reached a terminal state.

        A failed image counts as processed for progress purposes. An empty
        batch is complete and reports 100 percent.
        """
        if not self.results:
            return 100.0
        return round((self.completed_images + self.failed_images) * 100 / self.total_images, 2)

    @property
    def image_statuses(self) -> tuple[ImageStatus, ...]:
        return tuple(ImageStatus(result.sequence_id, result.status, result.error_message) for result in self.results)

    def snapshot(self) -> BatchSnapshot:
        """Return a consistent summary of the completed batch."""
        return BatchSnapshot(
            total_images=self.total_images,
            completed_images=self.completed_images,
            failed_images=self.failed_images,
            pending_images=self.pending_images,
            processing_images=self.processing_images,
            max_workers=self.max_workers,
            peak_processing_images=self.peak_processing_images,
            progress_percent=self.progress_percent,
            image_statuses=self.image_statuses,
            memory_budget_bytes=self.memory_budget_bytes,
            reserved_bytes=self.reserved_bytes,
            available_bytes=self.available_bytes,
            peak_reserved_bytes=self.peak_reserved_bytes,
            waiting_images=self.waiting_images,
            admitted_images=self.admitted_images,
            rejected_images=self.rejected_images,
        )
