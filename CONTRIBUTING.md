# Contributing

Thanks for helping improve IMGYN. Keep changes focused, preserve the phase architecture, and avoid changing FIFO, ordering, worker, or memory-accounting behavior without tests for the invariants.

## Local setup

- Backend: Python 3.10+ and the dependencies in `backend/requirements.txt`.
- Frontend: Node.js 20.19+ or 22.12+ and npm.
- Full local stack: Docker Engine/Desktop with the Compose plugin.

See the root README for backend and frontend setup commands.

## Before opening a pull request

From `backend/`:

```sh
python -m pytest -q
python -m pytest -q -m stress
python -m compileall -q app tests benchmarks
```

From `frontend/`:

```sh
npm ci
npm test
npm run build
```

When changing containers, also validate `docker compose config` and build both images where Docker is available. Do not commit `.env`, generated image output, local benchmark runs unless relevant, or secrets. The checked-in Phase 8 benchmark report is an actual recorded baseline.

## Pull request expectations

- Explain the user-visible behavior or engineering issue being addressed.
- Include focused tests for new behavior and concurrency/resource invariants.
- Update README or architecture/deployment docs when behavior or configuration changes.
- Report commands run and any local tool limitations.
- Do not claim an external deployment succeeded unless it was actually deployed and checked.

