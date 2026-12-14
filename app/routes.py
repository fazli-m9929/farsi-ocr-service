import asyncio
from typing import Literal

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    UploadFile,
)

from .ketab import ketab_ocr
from .models import DocumentOrientation, OCRResponse
from .worker import (
    OCRPool,
    OCRQueueFull,
)


router = APIRouter()

pool = OCRPool()

@router.get(
    "/api/v1/health"
)
async def health():
    return {
        "status": "ok",
        **pool.status(),
    }

@router.post("/ocr", response_model=OCRResponse)
@router.post(
    "/api/v1/ocr",
    response_model=OCRResponse,
    response_model_exclude_none=True,
)
async def ocr(
    file: UploadFile = File(...),
    orientation: DocumentOrientation = Form("auto"),
    model: Literal["paddle", "ketab"] = Form("paddle"),
):
    if model == "ketab":
        return await asyncio.to_thread(ketab_ocr, file, orientation)

    if not file.content_type:
        raise HTTPException(
            status_code=400,
            detail="Missing content type",
        )
    
    if not file.content_type.startswith(
        "image/"
    ):
        raise HTTPException(
            status_code=400,
            detail="Uploaded file must be an image",
        )
    
    image_bytes = await file.read()
    
    if not image_bytes:
        raise HTTPException(
            status_code=400,
            detail="Uploaded image is empty",
        )
    
    try:
        future = pool.submit(
            image_bytes, orientation
        )
    
    except OCRQueueFull as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )
    
    try:
        result = await asyncio.to_thread(
            future.result
        )
    
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )
    
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"OCR inference failed: {exc}",
        )
    
    return OCRResponse(
        **result
    )
