# Concurrent Batch Image Processing Platform

The frontend currently uses local mock data. The Pillow engine is available as an independent Python package, including concurrent batch execution. Backend API integration remains a later phase.

## Repository layout

```text
.
├── backend/                 # FastAPI service
│   ├── app/
│   │   ├── engine/          # Standalone Pillow pipeline and transformations
│   │   ├── main.py          # Application factory and health route
│   │   └── __init__.py
│   ├── tests/               # API and engine tests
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

## Run the image engine independently

From the `backend/` directory, this command creates an in-memory image, applies an ordered resize and grayscale pipeline, and writes `sample-output.png`. It does not start or call FastAPI.

```powershell
python -c "from PIL import Image; from app.engine import PipelineExecutor, encode_image; image = Image.new('RGB', (1200, 800), 'navy'); result = PipelineExecutor().execute(image, [{'type': 'resize', 'width': 600, 'height': 400}, {'type': 'grayscale'}]); open('sample-output.png', 'wb').write(encode_image(result, 'PNG')); print(result.size, result.mode)"
```

`ConcurrentImageProcessor(max_workers=N)` processes independent images in a `ThreadPoolExecutor`. Each image runs its transformation pipeline sequentially; results retain input order and report per-image completion or failure. Batch snapshots expose pending, processing, completed, and failed counts. Worker limits are per batch call. FIFO admission and in-flight memory budgeting are not part of this engine phase.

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
