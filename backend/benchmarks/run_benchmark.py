"""Run repeatable local engine benchmarks and write JSON plus Markdown results.

Run from backend/: python benchmarks/run_benchmark.py --counts 10 50 100 250
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import sys
from threading import Lock
from time import perf_counter
from typing import Any

from PIL import Image, ImageDraw, __version__ as pillow_version

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.engine import ConcurrentImageProcessor, PipelineExecutor  # noqa: E402


def make_payload(index: int, width: int, height: int, image_format: str) -> bytes:
    """Return a deterministic image with enough detail to exercise encoding/decoding."""
    import io

    image = Image.new("RGB", (width, height), ((index * 31) % 256, (index * 53) % 256, (index * 79) % 256))
    draw = ImageDraw.Draw(image)
    cell = max(8, min(width, height) // 12)
    for x in range(0, width, cell * 2):
        for y in range(0, height, cell * 2):
            color = ((x + index * 13) % 256, (y + index * 17) % 256, (x + y) % 256)
            draw.rectangle((x, y, min(x + cell, width - 1), min(y + cell, height - 1)), fill=color)
    stream = io.BytesIO()
    image.save(stream, format=image_format, quality=82)
    return stream.getvalue()


class TimedPipeline:
    """Measure per-image pipeline wall time and simultaneous calls."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._durations: list[float] = []
        self._active = 0
        self.max_active = 0
        self._pipeline = PipelineExecutor()

    def process(self, source: object, transformations: object) -> Image.Image:
        started = perf_counter()
        with self._lock:
            self._active += 1
            self.max_active = max(self.max_active, self._active)
        try:
            return self._pipeline.process(source, transformations)  # type: ignore[arg-type]
        finally:
            duration = perf_counter() - started
            with self._lock:
                self._durations.append(duration)
                self._active -= 1

    @property
    def average_duration_seconds(self) -> float:
        return sum(self._durations) / len(self._durations) if self._durations else 0.0


def run_case(count: int, workers: int, width: int, height: int, memory_budget: int) -> dict[str, Any]:
    formats = ("PNG", "JPEG", "WEBP")
    # Generate once and reuse the identical byte workload for every worker count.
    sources = [make_payload(index, width, height, formats[index % len(formats)]) for index in range(count)]
    measured = TimedPipeline()
    started = perf_counter()
    result = ConcurrentImageProcessor(workers, measured, memory_budget_bytes=memory_budget).process_batch(
        sources,
        [{"type": "resize", "width": width // 2, "height": height // 2}],
    )
    duration = perf_counter() - started
    return {
        "number_of_images": count,
        "image_dimensions": {"width": width, "height": height},
        "formats": sorted(set(formats[index % len(formats)] for index in range(count))),
        "worker_count": workers,
        "memory_budget_bytes": memory_budget,
        "total_duration_seconds": round(duration, 6),
        "average_image_processing_seconds": round(measured.average_duration_seconds, 6),
        "images_per_second": round(count / duration, 3) if duration else 0.0,
        "failed_image_count": result.failed_images,
        "peak_reserved_bytes": result.peak_reserved_bytes,
        "maximum_concurrent_workers_observed": measured.max_active,
        "results_verified": result.total_images == count and result.completed_images == count,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--counts", type=int, nargs="+", default=[10, 50, 100, 250])
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 2, 4, 8])
    parser.add_argument("--width", type=int, default=512)
    parser.add_argument("--height", type=int, default=384)
    parser.add_argument("--memory-budget-mib", type=int, default=256)
    parser.add_argument("--output", type=Path, default=REPO_DIR / "benchmark-results.json")
    args = parser.parse_args()
    if any(value < 1 for value in [*args.counts, *args.workers, args.width, args.height, args.memory_budget_mib]):
        parser.error("counts, workers, dimensions, and memory budget must all be positive")

    budget = args.memory_budget_mib * 1024 * 1024
    records = [run_case(count, workers, args.width, args.height, budget) for count in args.counts for workers in args.workers]
    environment = {
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
        "python_version": platform.python_version(),
        "pillow_version": pillow_version,
        "platform": platform.platform(),
        "processor": platform.processor() or "not reported by platform module",
        "logical_cpu_count": os.cpu_count(),
    }
    report = {
        "environment": environment,
        "methodology": "Generated PNG/JPEG/WebP inputs; each worker configuration reuses identical encoded images; resize each image to half dimensions; times include admission, decode, transform, and result collection. Input reservation is not process RSS.",
        "results": records,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    markdown_path = args.output.with_suffix(".md")
    lines = [
        "# Local Engine Benchmark",
        "",
        f"Measured: {environment['measured_at_utc']}",
        f"Environment: Python {environment['python_version']}, Pillow {environment['pillow_version']}, {environment['platform']}",
        f"Processor: {environment['processor']}; logical CPUs: {environment['logical_cpu_count']}",
        "",
        report["methodology"],
        "",
        "| Images | Dimensions | Formats | Workers | Duration (s) | Avg image (s) | Images/s | Failures | Peak reserved (bytes) | Max active |",
        "| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for item in records:
        lines.append(
            f"| {item['number_of_images']} | {args.width}×{args.height} | {','.join(item['formats'])} | {item['worker_count']} | "
            f"{item['total_duration_seconds']:.6f} | {item['average_image_processing_seconds']:.6f} | "
            f"{item['images_per_second']:.3f} | {item['failed_image_count']} | {item['peak_reserved_bytes']} | "
            f"{item['maximum_concurrent_workers_observed']} |"
        )
    lines.extend([
        "",
        "All values above are measured by this run and are not portable performance promises. The reservation metric tracks original source bytes admitted by the engine, not process or operating-system RAM.",
        "The workload is synthetic and local; it does not include API upload, network, or ZIP download overhead. The measured per-image average is the pipeline-call wall time and can overlap across workers.",
        "",
    ])
    markdown_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.output}")
    print(f"Wrote {markdown_path}")
    for item in records:
        print(f"{item['number_of_images']:>3} images · {item['worker_count']} workers · {item['images_per_second']:>8.2f} images/s · {item['total_duration_seconds']:.3f}s · peak {item['peak_reserved_bytes']} B")


if __name__ == "__main__":
    main()
