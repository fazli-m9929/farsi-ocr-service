from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from .routes import router

app = FastAPI(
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
