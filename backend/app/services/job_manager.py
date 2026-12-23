"""Bounded in-memory batch manager around the independent image engine."""

from __future__ import annotations

import copy
import logging
import shutil
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.engine import ConcurrentImageProcessor, ImageProcessingStatus, encode_image
from app.engine.models import BatchSnapshot, ImageResult
from app.engine.pipeline import TransformationSpec
from app.settings import BackendSettings
from app.schemas import BatchStatus
from app.services.events import BatchEventHub

logger = logging.getLogger(__name__)
_OUTPUT_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


@dataclass
class ManagedImage:
    image_id: str
    original_filename: str
    sequence_number: int
    source_path: Path
    original_size_bytes: int
    status: str = "pending"
    error_message: str | None = None
    output_filename: str | None = None
    output_size_bytes: int | None = None
    processing_duration_seconds: float | None = None
    _started_at: float | None = field(default=None, repr=False)


@dataclass
class ManagedBatch:
    batch_id: str
    name: str
    created_at: datetime
    root_dir: Path
    output_dir: Path
    images: list[ManagedImage]
    transformations: tuple[TransformationSpec, ...]
    max_workers: int = 4
    status: BatchStatus = BatchStatus.QUEUED
    progress_percent: float = 0.0
    memory_budget_bytes: int = 0
    reserved_bytes: int = 0
    available_bytes: int = 0
    peak_reserved_bytes: int = 0
    waiting_images: int = 0
    admitted_images: int = 0
    rejected_images: int = 0
    zip_path: Path | None = None


class JobManager:
    """Own bounded background batch work and managed temporary outputs."""

    def __init__(self, settings: BackendSettings, event_hub: BatchEventHub | None = None) -> None:
        self.settings = settings
        self.event_hub = event_hub or BatchEventHub()
        self.settings.temp_storage_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._batches: dict[str, ManagedBatch] = {}
        self._completion_events: dict[str, threading.Event] = {}
        self._claims: set[str] = set()
        self._executor = ThreadPoolExecutor(
            max_workers=settings.max_concurrent_batches,
            thread_name_prefix="imgyn-batch",
        )
        self._processor = ConcurrentImageProcessor(
            max_workers=settings.max_workers,
            memory_budget_bytes=settings.memory_budget_bytes,
        )
        self._closed = False

    def try_claim_submission(self) -> str | None:
        """Reserve bounded live-job capacity before an upload is written."""
        with self._lock:
            self._purge_expired_unlocked()
            live = sum(batch.status in {BatchStatus.QUEUED, BatchStatus.PROCESSING} for batch in self._batches.values())
            if self._closed or live + len(self._claims) >= self.settings.max_live_batches:
                return None
            claim = str(uuid.uuid4())
            self._claims.add(claim)
            return claim

    def release_submission_claim(self, claim: str) -> None:
        with self._lock:
            self._claims.discard(claim)

    def submit_batch(
        self,
        images: list[tuple[str, Path]],
        transformations: tuple[TransformationSpec, ...],
        *,
        claim: str,
        name: str = "",
    ) -> ManagedBatch:
        """Register and queue one already validated batch."""
        if not images:
            raise ValueError("A batch must contain at least one image.")
        batch_id = str(uuid.uuid4())
        root_dir = self.settings.temp_storage_dir / batch_id
        input_dir = root_dir / "input"
        output_dir = root_dir / "output"
        try:
            input_dir.mkdir(parents=True, exist_ok=False)
            output_dir.mkdir(parents=True, exist_ok=False)
            managed_images = []
            for index, (name, source) in enumerate(images):
                stored_path = input_dir / f"{uuid.uuid4()}{source.suffix.lower()}"
                shutil.move(str(source), stored_path)
                managed_images.append(ManagedImage(str(uuid.uuid4()), name, index, stored_path, stored_path.stat().st_size))
        except Exception:
            shutil.rmtree(root_dir, ignore_errors=True)
            raise
        batch = ManagedBatch(
            batch_id=batch_id,
            name=name.strip()[:80] or f"Batch {batch_id[:8]}",
            created_at=datetime.now(timezone.utc),
            root_dir=root_dir,
            output_dir=output_dir,
            images=managed_images,
            transformations=transformations,
            max_workers=self.settings.max_workers,
            memory_budget_bytes=self.settings.memory_budget_bytes,
            available_bytes=self.settings.memory_budget_bytes,
        )
        with self._lock:
            if claim not in self._claims:
                shutil.rmtree(root_dir, ignore_errors=True)
                raise RuntimeError("Batch submission claim is missing or expired.")
            self._claims.remove(claim)
            if self._closed:
                shutil.rmtree(root_dir, ignore_errors=True)
                raise RuntimeError("Batch manager is shutting down.")
            self._batches[batch_id] = batch
            self._completion_events[batch_id] = threading.Event()
            try:
                self._executor.submit(self._run_batch, batch_id)
            except Exception:
                self._batches.pop(batch_id, None)
                self._completion_events.pop(batch_id, None)
                shutil.rmtree(root_dir, ignore_errors=True)
                raise
        return batch

    def get_batch(self, batch_id: str) -> ManagedBatch | None:
        with self._lock:
            self._purge_expired_unlocked()
            batch = self._batches.get(batch_id)
            return self._public_copy(batch) if batch is not None else None

    def list_batches(self) -> list[ManagedBatch]:
        with self._lock:
            self._purge_expired_unlocked()
            batches = sorted(self._batches.values(), key=lambda item: item.created_at, reverse=True)
            return [self._public_copy(batch) for batch in batches]

    def wait_for_batch_completion(self, batch_id: str, timeout: float | None = None) -> bool:
        """Wait for a batch to become terminal (useful for controlled callers/tests)."""
        with self._lock:
            event = self._completion_events.get(batch_id)
            if event is None:
                return False
        return event.wait(timeout)

    def get_image(self, batch_id: str, image_id: str) -> tuple[ManagedBatch, ManagedImage] | None:
        with self._lock:
            self._purge_expired_unlocked()
            batch = self._batches.get(batch_id)
            if batch is None:
                return None
            image = next((item for item in batch.images if item.image_id == image_id), None)
            return (self._public_copy(batch), copy.copy(image)) if image else None

    def create_zip(self, batch_id: str) -> Path | None:
        with self._lock:
            batch = self._batches.get(batch_id)
            if batch is None or batch.status in {BatchStatus.QUEUED, BatchStatus.PROCESSING}:
                return None
            successful = [image for image in batch.images if image.status == "completed" and image.output_filename]
            if not successful:
                return None
            archive_path = batch.output_dir / "results.zip"
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for image in successful:
                    archive.write(batch.output_dir / image.output_filename, arcname=image.output_filename)
            batch.zip_path = archive_path
            return archive_path

    def close(self) -> None:
        """Finish submitted jobs and remove this manager's temporary data."""
        with self._lock:
            self._closed = True
        self._executor.shutdown(wait=True, cancel_futures=False)
        with self._lock:
            roots = [batch.root_dir for batch in self._batches.values()]
            self._batches.clear()
        for root in roots:
            shutil.rmtree(root, ignore_errors=True)

    def _run_batch(self, batch_id: str) -> None:
        with self._lock:
            batch = self._batches.get(batch_id)
            if batch is None:
                return
            batch.status = BatchStatus.PROCESSING
            self.event_hub.publish(batch_id, "batch_started", self._progress_data(batch))
        try:
            paths = [image.source_path for image in batch.images]
            result = self._processor.process_batch(
                paths,
                batch.transformations,
                on_status_change=lambda snapshot: self._on_engine_snapshot(batch_id, snapshot),
                on_result=lambda image_result: self._store_result(batch_id, image_result),
            )
            with self._lock:
                current = self._batches.get(batch_id)
                if current is None:
                    return
                failed = sum(image.status == "failed" for image in current.images)
                completed = len(current.images) - failed
                current.progress_percent = 100.0
                current.reserved_bytes = result.reserved_bytes
                current.available_bytes = result.available_bytes
                current.peak_reserved_bytes = result.peak_reserved_bytes
                current.admitted_images = result.admitted_images
                current.rejected_images = result.rejected_images
                current.waiting_images = result.waiting_images
                current.status = (
                    BatchStatus.FAILED if failed == len(current.images)
                    else BatchStatus.PARTIALLY_FAILED if failed and completed
                    else BatchStatus.COMPLETED
                )
                final_type = "batch_failed" if current.status is BatchStatus.FAILED else "batch_completed"
                self.event_hub.publish(batch_id, final_type, self._progress_data(current))
        except Exception:
            logger.exception("Unexpected batch-level processing failure for %s", batch_id)
            with self._lock:
                current = self._batches.get(batch_id)
                if current is not None:
                    for image in current.images:
                        if image.status in {"pending", "processing"}:
                            image.status = "failed"
                            image.error_message = "Batch processing failed unexpectedly."
                    current.status = BatchStatus.FAILED
                    current.progress_percent = 100.0
                    self.event_hub.publish(batch_id, "batch_failed", self._progress_data(current))
        finally:
            with self._lock:
                current = self._batches.get(batch_id)
                input_dir = current.root_dir / "input" if current else None
                if current is not None:
                    current.transformations = ()
            if input_dir is not None:
                shutil.rmtree(input_dir, ignore_errors=True)
            with self._lock:
                event = self._completion_events.get(batch_id)
                if event is not None:
                    event.set()

    def _on_engine_snapshot(self, batch_id: str, snapshot: BatchSnapshot) -> None:
        with self._lock:
            batch = self._batches.get(batch_id)
            if batch is None:
                return
            lifecycle_events: list[tuple[str, dict]] = []
            for status in snapshot.image_statuses:
                if status.sequence_id >= len(batch.images):
                    continue
                image = batch.images[status.sequence_id]
                if status.status is ImageProcessingStatus.PROCESSING:
                    if image.status == "pending":
                        image.status = "processing"
                        image._started_at = time.monotonic()
                        lifecycle_events.append(("image_started", self._image_data(image)))
                elif status.status is ImageProcessingStatus.FAILED:
                    if image.status != "failed":
                        image.status = "failed"
                        image.error_message = self._safe_error(batch, status.error_message or "Image processing failed.")
                        if image._started_at is not None and image.processing_duration_seconds is None:
                            image.processing_duration_seconds = round(time.monotonic() - image._started_at, 4)
                        lifecycle_events.append(("image_failed", self._image_data(image)))
            batch.reserved_bytes = snapshot.reserved_bytes
            batch.available_bytes = snapshot.available_bytes
            batch.peak_reserved_bytes = snapshot.peak_reserved_bytes
            batch.waiting_images = snapshot.waiting_images
            batch.admitted_images = snapshot.admitted_images
            batch.rejected_images = snapshot.rejected_images
            terminal = snapshot.completed_images + snapshot.failed_images
            batch.progress_percent = round(terminal * 100 / len(batch.images), 2) if batch.images else 0.0
            for event_type, data in lifecycle_events:
                self.event_hub.publish(batch_id, event_type, data)
            self.event_hub.publish(batch_id, "batch_progress", self._progress_data(batch))
            active = snapshot.processing_images
            self.event_hub.publish(batch_id, "worker_update", {
                "max_workers": snapshot.max_workers,
                "active_workers": active,
                "idle_workers": max(0, snapshot.max_workers - active),
            })
            self.event_hub.publish(batch_id, "queue_update", {
                "waiting_images": snapshot.waiting_images,
                "admitted_images": snapshot.admitted_images,
                "rejected_images": snapshot.rejected_images,
                "queue_position_available": False,
            })
            self.event_hub.publish(batch_id, "memory_update", {
                "memory_budget_bytes": snapshot.memory_budget_bytes,
                "reserved_bytes": snapshot.reserved_bytes,
                "available_bytes": snapshot.available_bytes,
                "peak_reserved_bytes": snapshot.peak_reserved_bytes,
            })

    def _store_result(self, batch_id: str, result: ImageResult) -> None:
        if result.status is ImageProcessingStatus.FAILED or result.image is None:
            with self._lock:
                batch = self._batches.get(batch_id)
                if batch is None or result.sequence_id >= len(batch.images):
                    return
                image = batch.images[result.sequence_id]
                was_failed = image.status == "failed"
                image.status = "failed"
                image.error_message = self._safe_error(batch, result.error_message or "Processing completed without an output image.")
                if image._started_at is not None:
                    image.processing_duration_seconds = round(time.monotonic() - image._started_at, 4)
                if not was_failed:
                    self.event_hub.publish(batch_id, "image_failed", self._image_data(image))
                    self.event_hub.publish(batch_id, "batch_progress", self._progress_data(batch))
            return

        with self._lock:
            batch = self._batches.get(batch_id)
            if batch is None or result.sequence_id >= len(batch.images):
                return
            image = batch.images[result.sequence_id]
            image_format = result.image.format or "PNG"
            if image_format not in _OUTPUT_FORMATS:
                image_format = "PNG"
            filename = f"image-{image.sequence_number + 1:04d}.{_OUTPUT_FORMATS[image_format]}"
            output_path = batch.output_dir / filename
        try:
            encoded = encode_image(result.image, image_format)
            output_path.write_bytes(encoded)
        except Exception as exc:
            logger.exception("Could not store output image for batch %s sequence %s", batch_id, result.sequence_id)
            with self._lock:
                current = self._batches.get(batch_id)
                if current is not None:
                    image = current.images[result.sequence_id]
                    image.status = "failed"
                    image.error_message = f"Could not store processed image: {type(exc).__name__}."
                    if image._started_at is not None:
                        image.processing_duration_seconds = round(time.monotonic() - image._started_at, 4)
                    self.event_hub.publish(batch_id, "image_failed", self._image_data(image))
                    self.event_hub.publish(batch_id, "batch_progress", self._progress_data(current))
            return
        with self._lock:
            current = self._batches.get(batch_id)
            if current is not None:
                image = current.images[result.sequence_id]
                image.output_filename = filename
                image.output_size_bytes = len(encoded)
                image.status = "completed"
                image.error_message = None
                if image._started_at is not None:
                    image.processing_duration_seconds = round(time.monotonic() - image._started_at, 4)
                self.event_hub.publish(batch_id, "image_completed", self._image_data(image))
                self.event_hub.publish(batch_id, "batch_progress", self._progress_data(current))

    @staticmethod
    def _safe_error(batch: ManagedBatch, message: str) -> str:
        return message.replace(str(batch.root_dir), "[managed storage]")[:1000]

    @staticmethod
    def _public_copy(batch: ManagedBatch) -> ManagedBatch:
        """Copy response-facing state without duplicating watermark payloads."""
        snapshot = copy.copy(batch)
        snapshot.images = [copy.copy(image) for image in batch.images]
        snapshot.transformations = ()
        return snapshot

    @staticmethod
    def _image_data(image: ManagedImage) -> dict:
        return {
            "image_id": image.image_id,
            "original_filename": image.original_filename,
            "sequence_number": image.sequence_number,
            "status": image.status,
            "error_message": image.error_message,
            "output_filename": image.output_filename,
            "original_size_bytes": image.original_size_bytes,
            "output_size_bytes": image.output_size_bytes,
            "processing_duration_seconds": image.processing_duration_seconds,
        }

    @classmethod
    def _progress_data(cls, batch: ManagedBatch) -> dict:
        counts = {name: sum(image.status == name for image in batch.images) for name in ("pending", "processing", "completed", "failed")}
        return {
            "status": batch.status.value,
            "total_images": len(batch.images),
            "completed_images": counts["completed"],
            "failed_images": counts["failed"],
            "pending_images": counts["pending"],
            "processing_images": counts["processing"],
            "progress_percent": batch.progress_percent,
            "images": [cls._image_data(image) for image in batch.images],
        }

    def _purge_expired_unlocked(self) -> None:
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=self.settings.job_retention_seconds)
        expired = [
            batch_id for batch_id, batch in self._batches.items()
            if batch.status not in {BatchStatus.QUEUED, BatchStatus.PROCESSING} and batch.created_at < cutoff
        ]
        for batch_id in expired:
            batch = self._batches.pop(batch_id)
            self._completion_events.pop(batch_id, None)
            shutil.rmtree(batch.root_dir, ignore_errors=True)
