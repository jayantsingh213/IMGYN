"""Public API response models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict


class BatchStatus(str, Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    PARTIALLY_FAILED = "partially_failed"
    FAILED = "failed"


class ImageStatusResponse(BaseModel):
    image_id: str
    original_filename: str
    sequence_number: int
    status: str
    error_message: str | None = None
    output_filename: str | None = None
    original_size_bytes: int
    output_size_bytes: int | None = None
    processing_duration_seconds: float | None = None


class BatchResponse(BaseModel):
    batch_id: str
    name: str
    created_at: datetime
    status: BatchStatus
    total_images: int
    completed_images: int
    failed_images: int
    pending_images: int
    processing_images: int
    progress_percent: float
    max_workers: int
    memory_budget_bytes: int
    reserved_bytes: int
    available_bytes: int
    peak_reserved_bytes: int
    waiting_images: int
    admitted_images: int
    rejected_images: int


class BatchCreatedResponse(BatchResponse):
    message: str = "Batch accepted for processing."


class BatchListResponse(BaseModel):
    batches: list[BatchResponse]
    total: int


class ImageListResponse(BaseModel):
    batch_id: str
    images: list[ImageStatusResponse]


class TransformationDescription(BaseModel):
    name: str
    parameters: list[str]
    model_config = ConfigDict(extra="forbid")


class ConfigurationResponse(BaseModel):
    max_workers: int
    memory_budget_bytes: int
    max_upload_bytes: int
    max_files_per_batch: int
    max_image_pixels: int
    max_concurrent_batches: int
    max_queued_batches: int
    allowed_formats: list[str]
    transformations: list[TransformationDescription]


class HealthResponse(BaseModel):
    status: str
    engine: ConfigurationResponse


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


class BatchEvent(BaseModel):
    """Envelope used for every batch WebSocket event."""

    type: str
    batch_id: str
    timestamp: datetime
    data: dict[str, Any]
