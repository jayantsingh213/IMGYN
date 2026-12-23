# Deployment Guide

This repository is prepared for Vercel (static frontend) and Render (FastAPI Web Service), and can also run both services locally with Docker Compose. No deployment is performed by this repository configuration; create and verify the services in your own accounts.

## Vercel frontend

1. Push the repository to GitHub and import it in Vercel.
2. Set **Root Directory** to `frontend`. The included `vercel.json` selects Vite, `npm ci`, `npm run build`, and `dist`; direct React Router paths are rewritten to `index.html`.
3. Add `VITE_API_BASE_URL` to the relevant Production and Preview environments. Set it to the HTTPS origin assigned to the Render API, with no trailing slash and no `/api/v1` suffix. Example shape: `https://<your-render-service>.onrender.com`.
4. Redeploy after changing this variable; Vite embeds it at build time. It is public browser configuration, so never put secrets in `VITE_*` variables.
5. Verify `/`, `/monitor`, and `/results` by loading/reloading those paths, then verify an API request and a `wss://` batch connection in browser developer tools.

Vercel references: [Vite deployment](https://vercel.com/docs/frameworks/frontend/vite), [frontend deployment and SPA routing](https://vercel.com/docs/frameworks/frontend).

## Render FastAPI backend

1. In Render, create a Blueprint from the GitHub repository and use `render.yaml`, or create a **Web Service** manually with root directory `backend`.
2. For a manual native Python service, use build command `pip install -r requirements.txt`, start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT --log-level ${IMGYN_LOG_LEVEL:-info}`, runtime Python, and health-check path `/health`. The Blueprint specifies the same values.
3. Set `IMGYN_CORS_ORIGINS` to a comma-separated list of exact browser origins, such as the production Vercel origin and a required Preview origin. Do not include a path or trailing slash. Add each custom domain explicitly. Leave no wildcard origin in production.
4. Configure worker, memory, upload, file-count, format, temp-directory, retention, and log settings with the `IMGYN_*` variables in `.env.example`. Pick limits that fit the selected Render instance's CPU, memory, and temporary storage.
5. Keep one service instance and one Uvicorn worker. The job manager and WebSocket event hub are process-local; multi-instance routing is not coordinated.
6. Verify `https://<service>.onrender.com/health`, `https://<service>.onrender.com/docs`, upload/processing, ZIP download, and WebSocket monitoring from the deployed frontend.

Render references: [web services and port binding](https://render.com/docs/web-services), [WebSockets](https://render.com/docs/websocket), [ephemeral and persistent disks](https://render.com/docs/disks), and [free service limitations](https://render.com/docs/free).

## Hosting and data limits

Render web services support public WebSockets. Render documents that WebSockets close when an instance is replaced, so the frontend's reconnect and REST polling fallback are necessary. Render's filesystem is ephemeral by default; uploaded and processed files disappear on restart/redeploy. Free web services can spin down after idle, which also loses local state. This application stores jobs in Python memory, so a restart also loses batch history and interrupts running work. This repository does not configure persistent storage or a durable queue. Attaching a disk alone would not preserve the in-memory job manager. Do not promise durable processing or use this deployment shape for workloads that require it.

Vercel hosts the frontend only. The frontend must call the Render origin directly through `VITE_API_BASE_URL`; browser requests are cross-origin and need the exact Vercel origin in Render's CORS allowlist. The WebSocket URL is derived from that API base and switches HTTPS pages to `wss://`.

## Docker Compose

From the repository root:

```sh
docker compose up --build
```

Open `http://localhost:8080`. Nginx proxies `/api` and WebSocket upgrades to the `backend` service. Backend health must pass before the frontend starts. The API is available at `http://localhost:8000`. Copy `.env.example` to `.env` for local configuration overrides. The API temp path is a size-limited tmpfs and is cleared when the container is recreated.

## Environment variables

| Variable | Used by | Purpose |
| --- | --- | --- |
| `VITE_API_BASE_URL` | Vercel/frontend build | API origin; empty for Compose's Nginx reverse proxy |
| `IMGYN_CORS_ORIGINS` | FastAPI | Exact comma-separated browser origins |
| `IMGYN_MAX_WORKERS` | FastAPI | Image workers per batch |
| `IMGYN_MEMORY_BUDGET_BYTES` | FastAPI | Per-batch original-input reservation budget |
| `IMGYN_MAX_CONCURRENT_BATCHES` | FastAPI | Active batch executor size |
| `IMGYN_MAX_QUEUED_BATCHES` | FastAPI | Accepted waiting batch count |
| `IMGYN_MAX_UPLOAD_BYTES` | FastAPI | Maximum bytes per uploaded image |
| `IMGYN_MAX_FILES_PER_BATCH` | FastAPI | Maximum image count per batch |
| `IMGYN_MAX_IMAGE_PIXELS` | FastAPI | Maximum decoded dimensions product |
| `IMGYN_ALLOWED_FORMATS` | FastAPI | Comma-separated supported image formats |
| `IMGYN_TEMP_STORAGE_DIR` | FastAPI | Managed temporary input/result directory |
| `IMGYN_JOB_RETENTION_SECONDS` | FastAPI | In-memory terminal-job retention policy |
| `IMGYN_LOG_LEVEL` | FastAPI/Uvicorn | `CRITICAL`, `ERROR`, `WARNING`, `INFO`, or `DEBUG` |

No deployment URL is hardcoded in the app or deployment configuration. Set account-assigned origins through deployment environment settings. Do not commit `.env` files or credentials.

