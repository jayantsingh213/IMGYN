"""Versioned REST endpoints; orchestration stays in the service layer."""

from __future__ import annotations

import asyncio
import logging
import shutil
import uuid
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from app.schemas import (
    BatchCreatedResponse,
    BatchListResponse,
    BatchResponse,
    BatchStatus,
    ConfigurationResponse,
    ImageListResponse,
    ImageStatusResponse,
    TransformationDescription,
)
from app.services.uploads import parse_transformations, safe_display_filename, validate_extension, verify_image_file

router = APIRouter(prefix="/api/v1")
logger = logging.getLogger(__name__)
_CHUNK_SIZE = 1024 * 1024


def _batch_response(batch) -> BatchResponse:
    counts = {"completed": 0, "failed": 0, "pending": 0, "processing": 0}
    for image in batch.images:
        if image.status in counts:
            counts[image.status] += 1
    return BatchResponse(
        batch_id=batch.batch_id,
        name=batch.name,
        created_at=batch.created_at,
        status=batch.status,
        total_images=len(batch.images),
        completed_images=counts["completed"],
        failed_images=counts["failed"],
        pending_images=counts["pending"],
        processing_images=counts["processing"],
        progress_percent=batch.progress_percent,
        max_workers=batch.max_workers,
        memory_budget_bytes=batch.memory_budget_bytes,
        reserved_bytes=batch.reserved_bytes,
        available_bytes=batch.available_bytes,
        peak_reserved_bytes=batch.peak_reserved_bytes,
        waiting_images=batch.waiting_images,
        admitted_images=batch.admitted_images,
        rejected_images=batch.rejected_images,
    )


def _image_response(image) -> ImageStatusResponse:
    return ImageStatusResponse(
        image_id=image.image_id,
        original_filename=image.original_filename,
        sequence_number=image.sequence_number,
        status=image.status,
        error_message=image.error_message,
        output_filename=image.output_filename,
        original_size_bytes=image.original_size_bytes,
        output_size_bytes=image.output_size_bytes,
        processing_duration_seconds=image.processing_duration_seconds,
    )


def _socket_event(event_type: str, batch_id: str, data: dict) -> dict:
    return {
        "type": event_type,
        "batch_id": batch_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }


def _socket_batch_snapshot(batch) -> dict:
    counts = {name: sum(image.status == name for image in batch.images) for name in ("pending", "processing", "completed", "failed")}
    return {
        "name": batch.name,
        "status": batch.status.value,
        "total_images": len(batch.images),
        "completed_images": counts["completed"],
        "failed_images": counts["failed"],
        "pending_images": counts["pending"],
        "processing_images": counts["processing"],
        "progress_percent": batch.progress_percent,
        "images": [
            {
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
            for image in batch.images
        ],
    }


async def _save_upload(upload: UploadFile, destination: Path, maximum_bytes: int) -> int:
    size = 0
    try:
        with destination.open("wb") as output:
            while chunk := await upload.read(_CHUNK_SIZE):
                size += len(chunk)
                if size > maximum_bytes:
                    raise HTTPException(status_code=413, detail=f"File exceeds the {maximum_bytes}-byte upload limit.")
                output.write(chunk)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    if size == 0:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="Uploaded files must not be empty.")
    return size


@router.get("/config", response_model=ConfigurationResponse, tags=["configuration"])
def get_config(request: Request) -> ConfigurationResponse:
    settings = request.app.state.settings
    return ConfigurationResponse(
        max_workers=settings.max_workers,
        memory_budget_bytes=settings.memory_budget_bytes,
        max_upload_bytes=settings.max_upload_bytes,
        max_files_per_batch=settings.max_files_per_batch,
        max_image_pixels=settings.max_image_pixels,
        max_concurrent_batches=settings.max_concurrent_batches,
        max_queued_batches=settings.max_queued_batches,
        allowed_formats=list(settings.allowed_formats),
        transformations=[
            TransformationDescription(name="resize", parameters=["width", "height", "fit"]),
            TransformationDescription(name="grayscale", parameters=[]),
            TransformationDescription(name="gaussian_blur", parameters=["radius"]),
            TransformationDescription(name="compression", parameters=["quality"]),
            TransformationDescription(name="format_conversion", parameters=["format"]),
            TransformationDescription(name="watermark", parameters=["text", "watermark_base64", "position", "opacity", "margin"]),
        ],
    )


@router.post("/batches", response_model=BatchCreatedResponse, status_code=status.HTTP_202_ACCEPTED, tags=["batches"])
async def create_batch(
    request: Request,
    files: Annotated[list[UploadFile], File(description="Multiple image files")],
    transformations: Annotated[str, Form(description="Ordered transformations as a JSON array")] = "[]",
    batch_name: Annotated[str, Form(max_length=80, description="Optional display name for this batch")] = "",
) -> BatchCreatedResponse:
    settings = request.app.state.settings
    manager = request.app.state.job_manager
    if not files:
        raise HTTPException(status_code=422, detail="Upload at least one image.")
    if len(files) > settings.max_files_per_batch:
        raise HTTPException(status_code=413, detail=f"A batch may contain at most {settings.max_files_per_batch} images.")
    try:
        pipeline = parse_transformations(transformations, settings)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    claim = manager.try_claim_submission()
    if claim is None:
        raise HTTPException(status_code=429, detail="Batch capacity is full. Retry after a queued or active batch finishes.")

    staging_dir = settings.temp_storage_dir / f"upload-{uuid.uuid4()}"
    accepted = False
    saved: list[tuple[str, Path]] = []
    try:
        staging_dir.mkdir(parents=True, exist_ok=False)
        for sequence, upload in enumerate(files):
            original_name = safe_display_filename(upload.filename)
            try:
                expected_format = validate_extension(original_name, settings)
            except ValueError as exc:
                raise HTTPException(status_code=415, detail=str(exc)) from exc
            source_path = staging_dir / f"upload-{sequence:04d}{Path(original_name).suffix.lower()}"
            await _save_upload(upload, source_path, settings.max_upload_bytes)
            try:
                await run_in_threadpool(verify_image_file, source_path, expected_format, settings)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=f"'{original_name}': {exc}") from exc
            saved.append((original_name, source_path))
        batch = manager.submit_batch(saved, pipeline, claim=claim, name=batch_name)
        accepted = True
        return BatchCreatedResponse(**_batch_response(batch).model_dump())
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)
        if not accepted:
            manager.release_submission_claim(claim)
        for upload in files:
            await upload.close()


@router.get("/batches", response_model=BatchListResponse, tags=["batches"])
def list_batches(request: Request, limit: int = Query(default=50, ge=1, le=100)) -> BatchListResponse:
    all_batches = request.app.state.job_manager.list_batches()
    return BatchListResponse(batches=[_batch_response(batch) for batch in all_batches[:limit]], total=len(all_batches))


@router.get("/batches/{batch_id}", response_model=BatchResponse, tags=["batches"])
def get_batch(batch_id: str, request: Request) -> BatchResponse:
    batch = request.app.state.job_manager.get_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found.")
    return _batch_response(batch)


@router.get("/batches/{batch_id}/images", response_model=ImageListResponse, tags=["batches"])
def get_batch_images(batch_id: str, request: Request) -> ImageListResponse:
    batch = request.app.state.job_manager.get_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found.")
    return ImageListResponse(batch_id=batch_id, images=[_image_response(image) for image in batch.images])


@router.get("/batches/{batch_id}/images/{image_id}", tags=["results"])
def download_image(batch_id: str, image_id: str, request: Request) -> FileResponse:
    found = request.app.state.job_manager.get_image(batch_id, image_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Batch or image not found.")
    batch, image = found
    if image.status in {"pending", "processing"}:
        raise HTTPException(status_code=409, detail="This image has not finished processing.")
    if image.status == "failed" or not image.output_filename:
        raise HTTPException(status_code=409, detail="This image failed and has no processed output.")
    path = batch.output_dir / image.output_filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Processed image output is no longer available.")
    return FileResponse(path, filename=image.output_filename, media_type="application/octet-stream")


@router.get("/batches/{batch_id}/download", tags=["results"])
def download_batch(batch_id: str, request: Request) -> FileResponse:
    manager = request.app.state.job_manager
    batch = manager.get_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found.")
    if batch.status in {BatchStatus.QUEUED, BatchStatus.PROCESSING}:
        raise HTTPException(status_code=409, detail="Batch results are not ready yet.")
    archive = manager.create_zip(batch_id)
    if archive is None:
        raise HTTPException(status_code=409, detail="The batch has no successful images to download.")
    return FileResponse(archive, filename=f"{batch_id}-results.zip", media_type="application/zip")


@router.websocket("/ws/batches/{batch_id}")
async def subscribe_to_batch(websocket: WebSocket, batch_id: str) -> None:
    """Subscribe to bounded real-time batch and scheduler updates."""
    manager = websocket.app.state.job_manager
    hub = websocket.app.state.event_hub
    try:
        uuid.UUID(batch_id)
    except (ValueError, AttributeError):
        await websocket.accept()
        await websocket.close(code=4400, reason="Invalid batch ID.")
        return
    batch = manager.get_batch(batch_id)
    if batch is None:
        await websocket.accept()
        await websocket.close(code=4404, reason="Batch not found.")
        return
    subscription = await hub.subscribe(batch_id)
    if subscription is None:
        await websocket.accept()
        await websocket.close(code=1013, reason="Too many subscribers for this batch.")
        return

    # Refresh after subscribing so state changes cannot fall into the gap
    # between the first REST snapshot and registering this socket.
    batch = manager.get_batch(batch_id)
    if batch is None:
        hub.unsubscribe(subscription)
        await websocket.accept()
        await websocket.close(code=4404, reason="Batch not found.")
        return

    await websocket.accept()
    active_workers = sum(image.status == "processing" for image in batch.images)
    async def send_events() -> None:
        while True:
            await websocket.send_json(await subscription.queue.get())

    async def watch_disconnect() -> None:
        while True:
            await websocket.receive_text()

    sender = None
    receiver = None
    try:
        initial_snapshot = _socket_batch_snapshot(batch)
        await websocket.send_json(_socket_event("batch_progress", batch_id, initial_snapshot))
        await websocket.send_json(_socket_event("worker_update", batch_id, {
            "max_workers": batch.max_workers,
            "active_workers": active_workers,
            "idle_workers": max(0, batch.max_workers - active_workers),
        }))
        await websocket.send_json(_socket_event("queue_update", batch_id, {
            "waiting_images": batch.waiting_images,
            "admitted_images": batch.admitted_images,
            "rejected_images": batch.rejected_images,
            "queue_position_available": False,
        }))
        await websocket.send_json(_socket_event("memory_update", batch_id, {
            "memory_budget_bytes": batch.memory_budget_bytes,
            "reserved_bytes": batch.reserved_bytes,
            "available_bytes": batch.available_bytes,
            "peak_reserved_bytes": batch.peak_reserved_bytes,
        }))
        if batch.status.value == "processing":
            await websocket.send_json(_socket_event("batch_started", batch_id, {"status": batch.status.value}))
        for image in batch.images:
            if image.status == "processing":
                event_type = "image_started"
            elif image.status == "completed":
                event_type = "image_completed"
            elif image.status == "failed":
                event_type = "image_failed"
            else:
                continue
            await websocket.send_json(_socket_event(event_type, batch_id, initial_snapshot["images"][image.sequence_number]))
        if batch.status.value in {"completed", "partially_failed", "failed"}:
            terminal_event = "batch_failed" if batch.status.value == "failed" else "batch_completed"
            await websocket.send_json(_socket_event(terminal_event, batch_id, {
                "status": batch.status.value,
                "progress_percent": batch.progress_percent,
            }))
        sender = asyncio.create_task(send_events())
        receiver = asyncio.create_task(watch_disconnect())
        done, pending = await asyncio.wait({sender, receiver}, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            exception = task.exception()
            if exception is not None and not isinstance(exception, WebSocketDisconnect):
                logger.debug("Batch WebSocket closed: %s", type(exception).__name__)
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("Batch WebSocket failed: %s", type(exc).__name__)
        with suppress(Exception):
            await websocket.close(code=1011, reason="WebSocket connection closed.")
    finally:
        for task in (sender, receiver):
            if task is not None and not task.done():
                task.cancel()
        tasks = [task for task in (sender, receiver) if task is not None]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        hub.unsubscribe(subscription)
