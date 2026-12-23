"""FIFO reservations for original image input data.

The reservation measures encoded source bytes (bytes-like inputs, path file
size, or the remaining bytes in a seekable stream). Pillow images are measured
as their decoded pixel buffer byte length. This is an admission estimate for
original image data only; it is not a guarantee about total process RAM.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from os import PathLike
from pathlib import Path
from threading import Condition

from PIL import Image


def measure_image_data_size(source: object) -> int:
    """Measure one source without reading or retaining the whole batch.

    Non-seekable streams cannot be measured safely without consuming them, so
    they are rejected with a clear error when memory-budget admission is used.
    """
    if isinstance(source, (bytes, bytearray, memoryview)):
        return len(source)
    if isinstance(source, (str, PathLike)):
        return Path(source).stat().st_size
    if isinstance(source, Image.Image):
        return len(source.tobytes())
    if hasattr(source, "tell") and hasattr(source, "seek"):
        stream = source
        try:
            position = stream.tell()
            stream.seek(0, 2)
            end = stream.tell()
            stream.seek(position)
            return max(0, end - position)
        except (OSError, ValueError, AttributeError) as exc:
            raise ValueError("Image stream must be seekable for memory-budget admission.") from exc
    raise ValueError(f"Unsupported image source for size measurement: {type(source).__name__}.")


class FIFOByteBudget:
    """Thread-safe FIFO byte reservation ledger for one batch."""

    def __init__(self, memory_budget_bytes: int) -> None:
        if isinstance(memory_budget_bytes, bool) or not isinstance(memory_budget_bytes, int) or memory_budget_bytes < 1:
            raise ValueError("memory_budget_bytes must be a positive integer.")
        self.memory_budget_bytes = memory_budget_bytes
        self._condition = Condition()
        self._queue: deque[int] = deque()
        self._reservations: dict[int, int] = {}
        self._reserved_bytes = 0
        self._peak_reserved_bytes = 0
        self._admitted_images = 0
        self._rejected_images = 0

    def reserve(
        self,
        sequence_id: int,
        size_bytes: int,
        *,
        on_waiting: Callable[[], None] | None = None,
    ) -> bool:
        """Reserve bytes in sequence order, waiting until the head fits.

        Returns false immediately for an item larger than the full budget.
        """
        if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes < 0:
            raise ValueError("size_bytes must be a non-negative integer.")
        with self._condition:
            if size_bytes > self.memory_budget_bytes:
                self._rejected_images += 1
                return False
            if sequence_id in self._reservations or sequence_id in self._queue:
                raise ValueError(f"Sequence {sequence_id} already has a reservation request.")
            self._queue.append(sequence_id)
        if on_waiting is not None:
            on_waiting()
        with self._condition:
            try:
                while self._queue[0] != sequence_id or self._reserved_bytes + size_bytes > self.memory_budget_bytes:
                    self._condition.wait()
                self._queue.popleft()
                self._reserved_bytes += size_bytes
                self._reservations[sequence_id] = size_bytes
                self._admitted_images += 1
                self._peak_reserved_bytes = max(self._peak_reserved_bytes, self._reserved_bytes)
                self._condition.notify_all()
                return True
            except BaseException:
                if sequence_id in self._queue:
                    self._queue.remove(sequence_id)
                    self._condition.notify_all()
                raise

    def release(self, sequence_id: int) -> None:
        """Release exactly one previously admitted reservation."""
        with self._condition:
            if sequence_id not in self._reservations:
                raise RuntimeError(f"No active memory reservation for sequence {sequence_id}.")
            size_bytes = self._reservations.pop(sequence_id)
            self._reserved_bytes -= size_bytes
            if self._reserved_bytes < 0:  # defensive invariant guard
                self._reserved_bytes = 0
                raise RuntimeError("Memory reservation accounting became negative.")
            self._condition.notify_all()

    def snapshot(self) -> dict[str, int]:
        """Return a consistent, lock-protected metrics snapshot."""
        with self._condition:
            return {
                "memory_budget_bytes": self.memory_budget_bytes,
                "reserved_bytes": self._reserved_bytes,
                "available_bytes": self.memory_budget_bytes - self._reserved_bytes,
                "peak_reserved_bytes": self._peak_reserved_bytes,
                "waiting_images": len(self._queue),
                "admitted_images": self._admitted_images,
                "rejected_images": self._rejected_images,
            }
