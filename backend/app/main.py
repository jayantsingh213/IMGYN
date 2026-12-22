"""FastAPI application entry point."""

from fastapi import FastAPI


def create_app() -> FastAPI:
    """Create and configure the API application."""
    application = FastAPI(
        title="Concurrent Batch Image Processing API",
        version="0.1.0",
        description="API foundation for the batch image processing platform.",
    )

    @application.get("/health", tags=["health"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
