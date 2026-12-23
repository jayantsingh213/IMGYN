from __future__ import annotations

import io
import json
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Event

from fastapi.testclient import TestClient
from PIL import Image

from app.engine import PipelineExecutor, load_image
from app.main import create_app
from app.settings import BackendSettings


def png_bytes(color: str = "red", size: tuple[int, int] = (24, 16)) -> bytes:
    stream = io.BytesIO()
    Image.new("RGB", size, color).save(stream, format="PNG")
    return stream.getvalue()


def settings_for(tmp_path: Path, **overrides: object) -> BackendSettings:
    settings = BackendSettings(temp_storage_dir=tmp_path / "managed")
    return replace(settings, **overrides)


def post_batch(client: TestClient, images: list[tuple[str, bytes]], transformations: list[dict] | None = None):
    files = [("files", (name, data, "application/octet-stream")) for name, data in images]
    return client.post(
        "/api/v1/batches",
        data={"transformations": json.dumps(transformations or [])},
        files=files,
    )


def wait_batch(client: TestClient, batch_id: str) -> dict:
    manager = client.app.state.job_manager
    assert manager.wait_for_batch_completion(batch_id, timeout=5)
    return client.get(f"/api/v1/batches/{batch_id}").json()


def test_health_and_config_endpoints(tmp_path: Path) -> None:
    app = create_app(settings_for(tmp_path, max_workers=3, memory_budget_bytes=123456))
    with TestClient(app) as client:
        health = client.get("/health")
        config = client.get("/api/v1/config")
        versioned_health = client.get("/api/v1/health")
        docs = client.get("/docs")
    assert health.status_code == 200
    assert health.json()["engine"]["max_workers"] == 3
    assert versioned_health.status_code == 200
    assert config.status_code == 200
    assert docs.status_code == 200
    assert {item["name"] for item in config.json()["transformations"]} == {
        "resize", "grayscale", "gaussian_blur", "compression", "format_conversion", "watermark"
    }


def test_multifile_batch_runs_engine_and_downloads_outputs_and_zip(tmp_path: Path) -> None:
    app = create_app(settings_for(tmp_path, max_workers=2))
    with TestClient(app) as client:
        response = post_batch(
            client,
            [("portrait.png", png_bytes()), ("second.png", png_bytes("blue"))],
            [{"type": "resize", "width": 12, "height": 8}, {"type": "grayscale"}],
        )
        assert response.status_code == 202, response.text
        batch_id = response.json()["batch_id"]
        batch_dir = app.state.settings.temp_storage_dir / batch_id
        final = wait_batch(client, batch_id)
        images = client.get(f"/api/v1/batches/{batch_id}/images").json()["images"]
        image_response = client.get(f"/api/v1/batches/{batch_id}/images/{images[0]['image_id']}")
        zip_response = client.get(f"/api/v1/batches/{batch_id}/download")
        listing = client.get("/api/v1/batches").json()

        assert final["status"] == "completed"
        assert final["completed_images"] == 2
        assert final["progress_percent"] == 100
        assert final["reserved_bytes"] == 0
        assert final["peak_reserved_bytes"] <= final["memory_budget_bytes"]
        assert [item["sequence_number"] for item in images] == [0, 1]
        assert all(item["status"] == "completed" for item in images)
        assert image_response.status_code == 200
        with Image.open(io.BytesIO(image_response.content)) as output:
            assert output.size == (12, 8)
            assert output.mode == "L"
        assert zip_response.status_code == 200
        with zipfile.ZipFile(io.BytesIO(zip_response.content)) as archive:
            assert len(archive.namelist()) == 2
        assert listing["total"] == 1
        assert not (batch_dir / "input").exists()
        assert not list(app.state.settings.temp_storage_dir.glob("upload-*"))


def test_upload_validation_empty_extension_corruption_and_transform_names(tmp_path: Path) -> None:
    app = create_app(settings_for(tmp_path))
    with TestClient(app) as client:
        empty = post_batch(client, [("empty.png", b"")])
        unsupported_extension = post_batch(client, [("payload.exe", png_bytes())])
        corrupted = post_batch(client, [("broken.png", b"not an image")])
        mismatch = post_batch(client, [("wrong.jpg", png_bytes())])
        unknown_transformation = post_batch(client, [("valid.png", png_bytes())], [{"type": "pixelate"}])
        invalid_parameter = post_batch(client, [("valid.png", png_bytes())], [{"type": "resize", "width": -1, "height": 8}])

    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "invalid_request"
    assert unsupported_extension.status_code == 415
    assert corrupted.status_code == 422
    assert mismatch.status_code == 422
    assert unknown_transformation.status_code == 422
    assert invalid_parameter.status_code == 422


def test_file_limits_and_batch_file_count_are_enforced(tmp_path: Path) -> None:
    app = create_app(settings_for(tmp_path, max_upload_bytes=50, max_files_per_batch=1))
    with TestClient(app) as client:
        too_large = post_batch(client, [("big.png", png_bytes())])
        too_many = post_batch(client, [("a.png", png_bytes("red", (1, 1))), ("b.png", png_bytes("blue", (1, 1)))])
    assert too_large.status_code == 413
    assert too_many.status_code == 413


def test_individual_failure_does_not_fail_other_images(tmp_path: Path) -> None:
    app = create_app(settings_for(tmp_path))

    class FailOnGreen:
        def process(self, source, transformations):
            image = load_image(source)
            pixel = image.convert("RGB").getpixel((0, 0))
            if pixel[1] > pixel[0]:
                raise RuntimeError("controlled image failure")
            return PipelineExecutor().execute(image, transformations)

    app.state.job_manager._processor.pipeline_executor = FailOnGreen()
    with TestClient(app) as client:
        response = post_batch(client, [("ok.png", png_bytes("red")), ("fails.png", png_bytes("green"))])
        batch_id = response.json()["batch_id"]
        final = wait_batch(client, batch_id)
        images = client.get(f"/api/v1/batches/{batch_id}/images").json()["images"]
        failed_download = client.get(f"/api/v1/batches/{batch_id}/images/{images[1]['image_id']}")
    assert final["status"] == "partially_failed"
    assert final["completed_images"] == 1
    assert final["failed_images"] == 1
    assert "controlled image failure" in images[1]["error_message"]
    assert failed_download.status_code == 409


def test_missing_batch_image_and_not_ready_download_errors(tmp_path: Path) -> None:
    app = create_app(settings_for(tmp_path))
    began, release = Event(), Event()

    class GatedPipeline:
        def process(self, source, transformations):
            began.set()
            assert release.wait(5)
            return PipelineExecutor().process(source, transformations)

    app.state.job_manager._processor.pipeline_executor = GatedPipeline()
    with TestClient(app) as client:
        missing = client.get("/api/v1/batches/missing")
        missing_images = client.get("/api/v1/batches/missing/images")
        missing_result = client.get("/api/v1/batches/missing/images/missing-image")
        missing_zip = client.get("/api/v1/batches/missing/download")
        response = post_batch(client, [("one.png", png_bytes())])
        batch_id = response.json()["batch_id"]
        assert began.wait(3)
        not_ready = client.get(f"/api/v1/batches/{batch_id}/download")
        release.set()
        assert app.state.job_manager.wait_for_batch_completion(batch_id, timeout=5)
    assert missing.status_code == missing_images.status_code == missing_result.status_code == missing_zip.status_code == 404
    assert not_ready.status_code == 409


def test_batch_capacity_is_bounded_and_temp_files_are_cleaned_on_shutdown(tmp_path: Path) -> None:
    app = create_app(settings_for(tmp_path, max_concurrent_batches=1, max_queued_batches=1))
    began, release = Event(), Event()

    class GatedPipeline:
        def process(self, source, transformations):
            began.set()
            assert release.wait(5)
            return PipelineExecutor().process(source, transformations)

    app.state.job_manager._processor.pipeline_executor = GatedPipeline()
    with TestClient(app) as client:
        first = post_batch(client, [("first.png", png_bytes())])
        assert first.status_code == 202
        first_id = first.json()["batch_id"]
        assert began.wait(3)
        second = post_batch(client, [("second.png", png_bytes("blue"))])
        third = post_batch(client, [("third.png", png_bytes("green"))])
        assert second.status_code == 202
        assert third.status_code == 429
        assert len(app.state.job_manager.list_batches()) == 2
        with ThreadPoolExecutor(max_workers=3) as callers:
            overflow = list(callers.map(
                lambda index: post_batch(client, [(f"overflow-{index}.png", png_bytes())]),
                range(3),
            ))
        assert [item.status_code for item in overflow] == [429, 429, 429]
        release.set()
        assert app.state.job_manager.wait_for_batch_completion(first_id, timeout=5)
        second_id = second.json()["batch_id"]
        assert app.state.job_manager.wait_for_batch_completion(second_id, timeout=5)
        roots = [app.state.settings.temp_storage_dir / first_id, app.state.settings.temp_storage_dir / second_id]
        assert all(root.exists() for root in roots)
    assert all(not root.exists() for root in roots)
