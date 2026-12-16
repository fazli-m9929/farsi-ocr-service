import asyncio
import re
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile
from typing import Literal

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    UploadFile,
)

from fastapi.responses import PlainTextResponse, Response

from .layout import document_text, page_layout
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


@router.post("/api/v1/ocr/batch", response_class=PlainTextResponse)
async def batch_ocr(
    files: list[UploadFile] = File(...),
    orientation: DocumentOrientation = Form("auto"),
    model: Literal["paddle", "ketab"] = Form("paddle"),
    output: Literal["txt", "zip"] = Form("txt"),
):
    pages = []
    for number, file in enumerate(files, 1):
        try:
            result = await ocr(file=file, orientation=orientation, model=model)
            pages.append(document_text(result.data))
        except HTTPException as exc:
            raise HTTPException(exc.status_code, f"{number}. {file.filename}: {exc.detail}") from exc
        finally:
            await file.close()
    if output == "zip":
        buffer = BytesIO()
        with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
            for number, (file, page) in enumerate(zip(files, pages), 1):
                basename = (file.filename or "").replace("\\", "/").split("/")[-1]
                stem = basename.rsplit(".", 1)[0] or "page"
                stem = re.sub(r'[<>:"|?*\x00-\x1f]', "_", stem)
                archive.writestr(f"{number:03d}-{stem}.txt", page.encode("utf-8"))
        return Response(buffer.getvalue(), media_type="application/zip", headers={
            "Content-Disposition": 'attachment; filename="ocr-batch.zip"'
        })
    return PlainTextResponse("\n\n\f\n\n".join(pages), headers={
        "Content-Disposition": 'attachment; filename="ocr-batch.txt"'
    })

@router.post("/api/v1/ocr/preview")
async def preview_ocr(
    file: UploadFile = File(...),
    orientation: DocumentOrientation = Form("auto"),
    model: Literal["paddle", "ketab"] = Form("paddle"),
):
    result = await ocr(file=file, orientation=orientation, model=model)
    angle, blocks = page_layout(result.data)
    order = [[[region.item.index for region in row] for row in block] for block in blocks]
    return {"result": result, "tilt": angle, "blocks": order}
