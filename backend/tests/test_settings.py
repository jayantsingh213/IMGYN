from pathlib import Path

import pytest

from app.settings import BackendSettings


def test_environment_settings_cover_deployment_limits_and_logging(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    values = {
        "IMGYN_MAX_WORKERS": "6",
        "IMGYN_MEMORY_BUDGET_BYTES": "123456",
        "IMGYN_MAX_UPLOAD_BYTES": "7890",
        "IMGYN_MAX_FILES_PER_BATCH": "12",
        "IMGYN_MAX_IMAGE_PIXELS": "234567",
        "IMGYN_MAX_CONCURRENT_BATCHES": "3",
        "IMGYN_MAX_QUEUED_BATCHES": "9",
        "IMGYN_TEMP_STORAGE_DIR": str(tmp_path / "temporary"),
        "IMGYN_ALLOWED_FORMATS": "JPEG,WEBP",
        "IMGYN_CORS_ORIGINS": "https://example.test,https://preview.example.test",
        "IMGYN_JOB_RETENTION_SECONDS": "456",
        "IMGYN_LOG_LEVEL": "debug",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)

    settings = BackendSettings.from_environment()
    assert settings.max_workers == 6
    assert settings.memory_budget_bytes == 123456
    assert settings.max_upload_bytes == 7890
    assert settings.max_files_per_batch == 12
    assert settings.max_image_pixels == 234567
    assert settings.max_concurrent_batches == 3
    assert settings.max_queued_batches == 9
    assert settings.temp_storage_dir == tmp_path / "temporary"
    assert settings.allowed_formats == ("JPEG", "WEBP")
    assert settings.cors_origins == ("https://example.test", "https://preview.example.test")
    assert settings.job_retention_seconds == 456
    assert settings.log_level == "DEBUG"


def test_invalid_log_level_is_rejected() -> None:
    with pytest.raises(ValueError, match="log_level"):
        BackendSettings(log_level="trace")
