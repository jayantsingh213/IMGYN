"""Central environment-backed settings for the API and in-memory job manager."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path


def _positive_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer.") from exc
    if value < 1:
        raise ValueError(f"{name} must be a positive integer.")
    return value


def _nonnegative_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a non-negative integer.") from exc
    if value < 0:
        raise ValueError(f"{name} must be a non-negative integer.")
    return value


@dataclass(frozen=True)
class BackendSettings:
    """Runtime limits and paths, configurable by environment variables."""

    max_workers: int = 4
    memory_budget_bytes: int = 512 * 1024 * 1024
    max_upload_bytes: int = 20 * 1024 * 1024
    max_files_per_batch: int = 50
    max_image_pixels: int = 40_000_000
    max_concurrent_batches: int = 2
    max_queued_batches: int = 8
    temp_storage_dir: Path = Path(tempfile.gettempdir()) / "imgyn"
    allowed_formats: tuple[str, ...] = ("JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF")
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    job_retention_seconds: int = 24 * 60 * 60
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        positive = {
            "max_workers": self.max_workers,
            "memory_budget_bytes": self.memory_budget_bytes,
            "max_upload_bytes": self.max_upload_bytes,
            "max_files_per_batch": self.max_files_per_batch,
            "max_image_pixels": self.max_image_pixels,
            "max_concurrent_batches": self.max_concurrent_batches,
            "job_retention_seconds": self.job_retention_seconds,
        }
        if any(isinstance(value, bool) or not isinstance(value, int) or value < 1 for value in positive.values()):
            raise ValueError("Backend numeric limits must be positive integers.")
        if isinstance(self.max_queued_batches, bool) or not isinstance(self.max_queued_batches, int) or self.max_queued_batches < 0:
            raise ValueError("max_queued_batches must be a non-negative integer.")
        supported = {"JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF"}
        if not self.allowed_formats or not set(self.allowed_formats) <= supported:
            raise ValueError("allowed_formats must contain supported image format names.")
        if self.log_level.upper() not in {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}:
            raise ValueError("log_level must be one of CRITICAL, ERROR, WARNING, INFO, or DEBUG.")

    @classmethod
    def from_environment(cls) -> "BackendSettings":
        formats = tuple(item.strip().upper() for item in os.getenv("IMGYN_ALLOWED_FORMATS", "JPEG,PNG,WEBP,GIF,BMP,TIFF").split(",") if item.strip())
        origins = tuple(item.strip() for item in os.getenv("IMGYN_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if item.strip())
        return cls(
            max_workers=_positive_int("IMGYN_MAX_WORKERS", 4),
            memory_budget_bytes=_positive_int("IMGYN_MEMORY_BUDGET_BYTES", 512 * 1024 * 1024),
            max_upload_bytes=_positive_int("IMGYN_MAX_UPLOAD_BYTES", 20 * 1024 * 1024),
            max_files_per_batch=_positive_int("IMGYN_MAX_FILES_PER_BATCH", 50),
            max_image_pixels=_positive_int("IMGYN_MAX_IMAGE_PIXELS", 40_000_000),
            max_concurrent_batches=_positive_int("IMGYN_MAX_CONCURRENT_BATCHES", 2),
            max_queued_batches=_nonnegative_int("IMGYN_MAX_QUEUED_BATCHES", 8),
            temp_storage_dir=Path(os.getenv("IMGYN_TEMP_STORAGE_DIR", str(Path(tempfile.gettempdir()) / "imgyn"))).expanduser(),
            allowed_formats=formats,
            cors_origins=origins,
            job_retention_seconds=_positive_int("IMGYN_JOB_RETENTION_SECONDS", 24 * 60 * 60),
            log_level=os.getenv("IMGYN_LOG_LEVEL", "INFO").upper(),
        )

    @property
    def max_live_batches(self) -> int:
        return self.max_concurrent_batches + self.max_queued_batches
