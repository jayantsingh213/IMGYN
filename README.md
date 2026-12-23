# IMGYN — Concurrent Batch Image Processing Platform

IMGYN is a full-stack image batch processing application. Users upload images, configure ordered Pillow transformations, process independent images concurrently, monitor actual backend status, and download individual results or a ZIP archive.

> **Project status:** The API, processing engine, FIFO input-byte admission, WebSocket monitoring, Docker setup, and CI are implemented. Jobs and files are in-memory/local-temp state and are not durable across service restarts.

## Problem

Processing a collection of images one by one is slow, and ad hoc parallel processing can exceed resource limits, reorder results, or let one corrupt file stop the entire batch. IMGYN demonstrates how a bounded worker pool, strict FIFO memory admission, per-image failure isolation, and live progress reporting can work together in one deployable application.

## Features

- Upload multiple PNG, JPEG, WebP, GIF, BMP, and TIFF images with server-side content validation.
- Build ordered resize, grayscale, Gaussian blur, compression, conversion, and watermark pipelines.
- Process independent images concurrently with a configurable worker limit.
- Keep result order aligned with input order, regardless of completion order.
- Enforce strict FIFO admission based on original image data size; release every reservation after success or failure.
- Monitor batch, image, worker, queue, and memory-reservation status over WebSockets, with REST polling fallback.
- Retrieve results individually or as a ZIP.
- Run locally with Python and Node, or start the full stack with Docker Compose.

## Technology

| Area | Stack |
| --- | --- |
| Frontend | React 18, Vite, Tailwind CSS, React Router, Recharts, Framer Motion, Lucide |
| API | Python, FastAPI, Pydantic, Uvicorn |
| Image engine | Pillow |
| Concurrency | `ThreadPoolExecutor`, `threading.Condition`, bounded async event hub |
| Tests | Pytest, Node.js built-in test runner |
| Deployment targets | Vercel static frontend, Render Python web service, Docker Compose |

## Architecture

```mermaid
flowchart LR
  Browser[React browser app]
  API[FastAPI REST and WebSocket API]
  Uploads[Upload validation and temporary staging]
  Manager[In-memory JobManager]
  BatchPool[Bounded batch executor]
  Processor[ConcurrentImageProcessor]
  FIFO[FIFO byte budget]
  Workers[Bounded image ThreadPoolExecutor]
  Pipeline[Ordered Pillow pipeline]
  Files[Temporary input and output files]
  Hub[Bounded thread-to-async event hub]

  Browser -->|REST upload, status, downloads| API
  Browser <-->|Batch events| API
  API --> Uploads --> Manager
  Uploads --> Files
  Manager --> BatchPool --> Processor
  Processor --> FIFO
  FIFO --> Workers --> Pipeline
  Pipeline --> Files
  Processor -->|status callbacks| Hub --> API
  API -->|REST snapshots and downloads| Browser
```

### Workflow

1. The browser loads backend configuration and batch summaries from REST.
2. A multipart upload is checked for count, byte size, extension, configured format, and decodability. Server-generated names are used on disk.
3. `JobManager` accepts a batch within its configured in-process capacity and returns a batch ID promptly.
4. The concurrent engine consumes images in order, reserves each original input's measured byte size, and submits admitted images to a bounded worker pool.
5. Each worker executes that image's transformations sequentially. Other images can run at the same time.
6. Results are indexed by original sequence ID. A failure affects its own image only, and its memory reservation is released in a `finally` path.
7. Clients receive a WebSocket snapshot and live events; REST polling resumes if the socket cannot reconnect. Results are served from managed temporary files.

### Concurrency, FIFO, and memory accounting

Each batch uses at most `IMGYN_MAX_WORKERS` image workers. The API also has a bounded executor for concurrent and queued batches. Keep one Uvicorn process in deployments: job state, event subscriptions, and those executor limits are process-local.

The FIFO scheduler measures source data consistently: encoded length for bytes-like data, file size for paths, remaining length for seekable streams, and decoded pixel-buffer bytes for Pillow images. It reserves before submitting work. A later small image cannot bypass a larger earlier image waiting for capacity. An item larger than the total budget fails immediately. Reservations are released on success and failure.

This is an admission limit on original image data. It does **not** guarantee a cap on total Python process or operating-system memory; decoded images, transformed copies, output buffers, and runtime overhead also use RAM.

### WebSocket events

Endpoint: `ws(s)://<api-origin>/api/v1/ws/batches/{batch_id}`

Events use `{ "type": string, "batch_id": string, "timestamp": ISO-8601 string, "data": object }`. Supported types are `batch_started`, `batch_progress`, `image_started`, `image_completed`, `image_failed`, `worker_update`, `queue_update`, `memory_update`, `batch_completed`, and `batch_failed`. Worker threads publish into a bounded hub; slow clients can miss/coalesce intermediate metrics, but do not block processing. A new subscription receives a current state snapshot.

### REST API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Health and effective configuration; Render health check |
| `GET` | `/api/v1/config` | Limits, formats, and transformations |
| `POST` | `/api/v1/batches` | Submit multipart files and ordered transformations; returns `202` |
| `GET` | `/api/v1/batches` | List retained batches |
| `GET` | `/api/v1/batches/{batch_id}` | Batch status and resource metrics |
| `GET` | `/api/v1/batches/{batch_id}/images` | Ordered image states and output metadata |
| `GET` | `/api/v1/batches/{batch_id}/images/{image_id}` | Download one completed image |
| `GET` | `/api/v1/batches/{batch_id}/download` | ZIP of successful results |
| WebSocket | `/api/v1/ws/batches/{batch_id}` | Initial snapshot and live event stream |

Interactive documentation is served at `/docs`.

## Screenshots

No screenshots are included yet. Add captures from a running application here after verifying them; this repository does not use generated or illustrative screenshots as product evidence.

## Local development

Requirements: Python 3.10+ and Node.js 20.19+ or 22.12+.

### Backend

```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --reload
```

The backend reads environment variables from the process; it does not automatically load `.env`. The `.env` file is a local reference. Set variables in the shell, an environment manager, or your deployment dashboard.

### Frontend

In another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Vite runs at `http://localhost:5173` and proxies `/api` and WebSocket upgrades to `http://127.0.0.1:8000`. For a separate frontend/API origin, set `VITE_API_BASE_URL` to the API origin (for example `https://your-api.example`, with no `/api/v1` suffix) before building. The browser derives `ws:` or `wss:` from that base.

## Docker

Copy `.env.example` to `.env` if you want to customize the defaults, then run from the repository root:

```sh
docker compose up --build
```

Open `http://localhost:8080`; the API is also available at `http://localhost:8000`. In Compose, Nginx forwards `/api` and WebSocket upgrades to FastAPI, so the browser uses the same origin. Both services have health checks; FastAPI runs as an unprivileged user. The backend temp directory is a 1 GiB in-memory `tmpfs`; container restart removes those files. Set `FRONTEND_HOST_PORT`, `IMGYN_HOST_PORT`, and `IMGYN_*` variables in `.env` to change host ports or resource limits. Stop with `docker compose down`.

## Tests and benchmarks

From `backend/`:

```sh
python -m pytest -q
python -m pytest -q -m stress
```

The normal backend suite excludes the separately marked generated-image stress cases. The stress suite covers 10, 50, 100, and 250 images and asserts ordered results, isolated failures, worker limits, reservation limits, and release.

From `frontend/`:

```sh
npm test
npm run build
```

Run a configurable benchmark from `backend/`:

```sh
python benchmarks/run_benchmark.py --counts 10 50 100 250 --workers 1 2 4 8 --width 512 --height 384 --output benchmarks/results.json
```

The runner generates deterministic mixed-format inputs and records environment information, total batch duration, average pipeline-call duration, throughput, failures, peak reservation, and observed concurrency to JSON and Markdown. Inputs are generated before each timed case and the same deterministic encoded images are used for each worker count. This local benchmark excludes HTTP, upload, and ZIP overhead. It is a synthetic measurement, not a production capacity guarantee.

Recorded Phase 8 run (Python 3.13.5, Pillow 11.3.0, Windows 11, Intel64 Family 6 Model 154, 12 logical CPUs), 250 images at 512×384, resize to half dimensions:

| Workers | Duration | Images/sec | Failures | Peak reserved bytes |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 1.829532 s | 136.647 | 0 | 1,363,397 |
| 2 | 0.718368 s | 348.011 | 0 | 1,363,397 |
| 4 | 0.457631 s | 546.291 | 0 | 1,363,397 |
| 8 | 0.379413 s | 658.912 | 0 | 1,349,943 |

See [complete JSON measurements](backend/benchmarks/results-2026-12-23.json) and [the generated Markdown report](backend/benchmarks/results-2026-12-23.md). These values are actual measurements from one run, not fabricated or generalized results.

## Deployment

Deployment steps and caveats are in [docs/deployment.md](docs/deployment.md). The repository includes a Vercel configuration for the frontend and a Render Blueprint for the API. Do not put secrets in `VITE_` variables: Vite embeds those values in browser assets.

Render web services support WebSocket connections and FastAPI binds to Render's `$PORT`. A replacement/deploy can interrupt sockets. Render's default filesystem is ephemeral, and this app's batches are held in process memory; therefore queued/running jobs, batch history, uploaded source files, and outputs are lost when the service restarts. Use one backend instance/process for this design. A persistent disk alone would not persist the in-memory job manager or make multiple instances consistent. Free Render services can spin down after idle; the resulting restart also loses local data.

Vercel serves the Vite build as static files. Set `VITE_API_BASE_URL` in the Vercel Production/Preview environment to the corresponding Render API origin, and set Render's `IMGYN_CORS_ORIGINS` to the exact Vercel origin(s). WebSocket connections use `wss://` automatically for HTTPS pages. Preview and custom domains need their own exact CORS entries.

## Known limitations

- Job metadata, worker state, and WebSocket subscriptions are in memory; they do not survive restart and are not shared across replicas.
- Temporary uploads and outputs are local files. On Render's default ephemeral filesystem and Docker's Compose `tmpfs`, restarts remove them. There is no database, object store, or durable queue.
- Memory reservation accounts only for original input data admitted to the engine, not total RAM.
- Bounded WebSocket event queues can coalesce/drop intermediate metric events for slow clients; REST polling recovers current state.
- There is no authentication or per-user authorization. Do not expose the API publicly for sensitive/private files without adding access control and abuse limits.
- Frontend tests use Node's test runner for API, helper, and WebSocket logic. The repository has no browser DOM or visual regression suite.
- The benchmark workload is synthetic; target hosting CPU/RAM and realistic images must be measured before choosing limits.

## Future improvements

- Persist job metadata and outputs in an explicitly chosen durable storage architecture.
- Add authentication, quotas, and per-user access control.
- Add browser-level accessibility and visual regression tests.
- Add deployment smoke tests and repeated production-host benchmarks.
- Add a shared queue and cross-instance event delivery only if deployment scale requires them.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, test, and pull request guidance. Bug reports and feature requests use the templates under `.github/ISSUE_TEMPLATE/`.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
