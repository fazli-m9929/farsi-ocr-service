import asyncio
import base64
import json
import logging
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

from fastapi.responses import PlainTextResponse, Response, StreamingResponse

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


async def batch_pages(files, orientation, model):
    for number, file in enumerate(files, 1):
        try:
            result = await ocr(file=file, orientation=orientation, model=model)
            text = document_text(result.data)
        except HTTPException as exc:
            yield number, file.filename, None, None, exc
        except Exception:
            logging.getLogger(__name__).exception("Batch image %s failed", number)
            yield number, file.filename, None, None, HTTPException(500, "OCR processing failed")
        else:
            yield number, file.filename, text, result, None
        finally:
            await file.close()


def zip_pages(pages):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for number, filename, page in pages:
            basename = (filename or "").replace("\\", "/").split("/")[-1]
            stem = basename.rsplit(".", 1)[0] or "page"
            stem = re.sub(r'[<>:"|?*\x00-\x1f]', "_", stem)
            archive.writestr(f"{number:03d}-{stem}.txt", page.encode("utf-8"))
    return buffer.getvalue()


async def batch_progress(results, include_regions):
    pages = []
    async for number, filename, text, result, error in results:
        if error is None:
            pages.append((number, filename, text))
        event = {"number": number, "error": str(error.detail) if error else None}
        if include_regions and result is not None:
            event["result"] = result.model_dump()
        yield json.dumps(event) + "\n"
    archive = base64.b64encode(zip_pages(pages)).decode("ascii") if pages else None
    yield json.dumps({"archive": archive}) + "\n"


@router.post("/api/v1/ocr/batch", response_class=PlainTextResponse)
async def batch_ocr(
    files: list[UploadFile] = File(...),
    orientation: DocumentOrientation = Form("auto"),
    model: Literal["paddle", "ketab"] = Form("paddle"),
    output: Literal["txt", "zip", "progress"] = Form("txt"),
    include_regions: bool = Form(False),
):
    results = batch_pages(files, orientation, model)
    if output == "progress":
        return StreamingResponse(batch_progress(results, include_regions), media_type="application/x-ndjson",
                                 headers={"X-Accel-Buffering": "no"})

    pages = []
    first_error = None
    async for number, filename, text, _, error in results:
        if error is None:
            pages.append((number, filename, text))
        elif first_error is None:
            first_error = HTTPException(error.status_code, f"{number}. {filename}: {error.detail}")
    if not pages and first_error:
        raise first_error
    headers = {"X-OCR-Failed": str(len(files) - len(pages))}
    if output == "zip":
        headers["Content-Disposition"] = 'attachment; filename="ocr-batch.zip"'
        return Response(zip_pages(pages), media_type="application/zip", headers=headers)
    headers["Content-Disposition"] = 'attachment; filename="ocr-batch.txt"'
    return PlainTextResponse("\n\n\f\n\n".join(page for _, _, page in pages), headers=headers)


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
