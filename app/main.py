import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from .routes import pool, router


@asynccontextmanager
async def lifespan(app):
    pool.start()
    try:
        yield
    finally:
        await asyncio.to_thread(pool.stop)


app = FastAPI(
    lifespan=lifespan,
    title="OCR API",
    version="1.0.0",
)

app.include_router(
    router
)

static_dir = Path(__file__).with_name("static")
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/ui/", include_in_schema=False)
async def interface():
    return FileResponse(static_dir / "index.html")


@app.get("/ui/batch/", include_in_schema=False)
async def batch_interface():
    return FileResponse(static_dir / "batch.html")
