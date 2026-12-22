# Concurrent Batch Image Processing Platform

Phase 1 establishes the frontend and backend development foundations. The image processing engine, job scheduling, and upload workflow are intentionally not implemented yet.

## Repository layout

```text
.
├── backend/                 # FastAPI service
│   ├── app/
│   │   ├── main.py          # Application factory and health route
│   │   └── __init__.py
│   ├── tests/               # Backend tests
│   └── requirements.txt
└── frontend/                # React + Vite + Tailwind CSS
    ├── src/
    ├── index.html
    ├── package.json
    └── vite.config.js
```

## Requirements

- Node.js 20.19+ or 22.12+
- Python 3.10+

## Run the backend

From the repository root, create and activate a virtual environment, then install the backend dependencies:

```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`; interactive API documentation is at `/docs`. Check `http://127.0.0.1:8000/health` for the service health response.

Run backend tests from `backend/` with:

```powershell
python -m pytest
```

## Run the frontend

In a separate terminal from the repository root:

```powershell
cd frontend
npm install
npm run dev
```

Vite serves the app at `http://localhost:5173`. The Vite development server proxies `/api` requests to the FastAPI server at `http://127.0.0.1:8000`.

## Development checks

```powershell
cd frontend
npm run build
```

```powershell
cd backend
python -m pytest
```
