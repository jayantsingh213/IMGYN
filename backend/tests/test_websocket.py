from __future__ import annotations

import io
import json
import uuid
from pathlib import Path
from threading import Event

from fastapi import WebSocketDisconnect
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.engine import PipelineExecutor
from app.main import create_app
from app.settings import BackendSettings


def png_bytes(color: str = "red", size: tuple[int, int] = (24, 16)) -> bytes:
    stream = io.BytesIO()
    Image.new("RGB", size, color).save(stream, format="PNG")
    return stream.getvalue()


def settings_for(tmp_path: Path, **overrides: object) -> BackendSettings:
    from dataclasses import replace

    return replace(BackendSettings(temp_storage_dir=tmp_path / "managed"), **overrides)


def post_batch(client: TestClient, images: list[tuple[str, bytes]], transformations: list[dict] | None = None):
    files = [("files", (name, data, "application/octet-stream")) for name, data in images]
    return client.post(
        "/api/v1/batches",
        data={"transformations": json.dumps(transformations or [])},
        files=files,
    )


class GatedPipeline:
    def __init__(self) -> None:
        self.started = Event()
        self.release = Event()

    def process(self, source, transformations):
        self.started.set()
        assert self.release.wait(5), "test did not release pipeline worker"
        return PipelineExecutor().process(source, transformations)


def _terminal_events(socket) -> list[dict]:
    events = []
    while True:
        event = socket.receive_json()
        events.append(event)
        if event["type"] in {"batch_completed", "batch_failed"}:
            return events


def test_websocket_rejects_invalid_and_unknown_batches(tmp_path: Path) -> None:
    app = create_app(settings_for(tmp_path))
    with TestClient(app) as client:
        for batch_id, expected_code in (("not-a-uuid", 4400), (str(uuid.uuid4()), 4404)):
            with pytest.raises(WebSocketDisconnect) as error:
                with client.websocket_connect(f"/api/v1/ws/batches/{batch_id}") as socket:
                    socket.receive_json()
            assert error.value.code == expected_code


def test_events_are_broadcast_to_multiple_clients_and_disconnect_isolated(tmp_path: Path) -> None:
    app = create_app(settings_for(tmp_path, max_workers=2))
    pipeline = GatedPipeline()
    app.state.job_manager._processor.pipeline_executor = pipeline
    with TestClient(app) as client:
        response = post_batch(client, [("realtime.png", png_bytes())])
        assert response.status_code == 202
        batch_id = response.json()["batch_id"]
        assert pipeline.started.wait(3)

        with client.websocket_connect(f"/api/v1/ws/batches/{batch_id}") as first:
            with client.websocket_connect(f"/api/v1/ws/batches/{batch_id}") as second:
                first_initial = [first.receive_json() for _ in range(4)]
                second_initial = [second.receive_json() for _ in range(4)]
                assert all(event["batch_id"] == batch_id for event in first_initial + second_initial)
                assert {event["type"] for event in first_initial} >= {
                    "batch_progress", "worker_update", "queue_update", "memory_update"
                }
                first.close()
                pipeline.release.set()
                assert app.state.job_manager.wait_for_batch_completion(batch_id, timeout=5)
                events = _terminal_events(second)

        event_types = [event["type"] for event in events]
        assert "image_started" in event_types
        assert "image_completed" in event_types
        assert "memory_update" in event_types
        assert "queue_update" in event_types
        assert "worker_update" in event_types
        assert event_types.index("image_started") < event_types.index("image_completed")
        assert event_types.index("image_completed") < event_types.index("batch_completed")
        for event in events:
            assert set(event) == {"type", "batch_id", "timestamp", "data"}
            assert event["timestamp"].endswith("+00:00")


def test_one_disconnected_client_does_not_block_batch_processing(tmp_path: Path) -> None:
    app = create_app(settings_for(tmp_path))
    pipeline = GatedPipeline()
    app.state.job_manager._processor.pipeline_executor = pipeline
    with TestClient(app) as client:
        response = post_batch(client, [("disconnect.png", png_bytes())])
        batch_id = response.json()["batch_id"]
        assert pipeline.started.wait(3)
        with client.websocket_connect(f"/api/v1/ws/batches/{batch_id}") as socket:
            for _ in range(4):
                socket.receive_json()
            socket.close()
        pipeline.release.set()
        assert app.state.job_manager.wait_for_batch_completion(batch_id, timeout=5)
        assert client.get(f"/api/v1/batches/{batch_id}").json()["status"] == "completed"


def test_websocket_events_use_live_engine_counts(tmp_path: Path) -> None:
    settings = BackendSettings(temp_storage_dir=tmp_path / "managed", max_workers=3, memory_budget_bytes=100_000)
    app = create_app(settings)
    pipeline = GatedPipeline()
    app.state.job_manager._processor.pipeline_executor = pipeline
    with TestClient(app) as client:
        response = post_batch(client, [("metrics.png", png_bytes())])
        batch_id = response.json()["batch_id"]
        assert pipeline.started.wait(3)
        with client.websocket_connect(f"/api/v1/ws/batches/{batch_id}") as socket:
            initial = [socket.receive_json() for _ in range(4)]
            worker = next(event["data"] for event in initial if event["type"] == "worker_update")
            memory = next(event["data"] for event in initial if event["type"] == "memory_update")
            assert worker["max_workers"] == 3
            assert worker["active_workers"] == 1
            assert worker["idle_workers"] == 2
            assert memory["reserved_bytes"] == len(png_bytes())
            assert memory["available_bytes"] == settings.memory_budget_bytes - len(png_bytes())
            pipeline.release.set()
            assert app.state.job_manager.wait_for_batch_completion(batch_id, timeout=5)
            events = _terminal_events(socket)
            final_memory = [event["data"] for event in events if event["type"] == "memory_update"][-1]
            assert final_memory["reserved_bytes"] == 0
