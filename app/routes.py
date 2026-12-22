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

from .pdf import render_page
from .layout import document_text, page_layout
from .models import DocumentOrientation, OCRResponse
from .worker import (
    OCRPool,
    OCRQueueFull,
    OCRUnavailable,
)


router = APIRouter()

pool = OCRPool()

@router.get(
    "/api/v1/health"
)
async def health(response: Response):
    status = pool.status()
    if not status["ready"]:
        response.status_code = 503
    return status


@router.post(
    "/api/v1/ocr",
    response_model=OCRResponse,
    response_model_exclude_none=True,
)
async def ocr(
    file: UploadFile = File(...),
    orientation: DocumentOrientation = Form("auto"),
    model: Literal["paddle", "ketab"] = Form("paddle"),
    page: int = Form(1, ge=1),
):
    if is_pdf(file):
        image_bytes, _ = await pdf_page(file, page)
    elif file.content_type and file.content_type.startswith("image/") and page == 1:
        image_bytes = await file.read()
    else:
        raise HTTPException(400, "Upload an image (page 1) or PDF")
    return await recognize(image_bytes, orientation, model)


def is_pdf(file):
    return file.content_type == "application/pdf" or (file.filename or "").lower().endswith(".pdf")


async def pdf_page(file, number):
    try:
        return await asyncio.to_thread(render_page, file.file, number)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


async def recognize(image_bytes, orientation, model):
    if not image_bytes:
        raise HTTPException(
            status_code=400,
            detail="Uploaded image is empty",
        )
    
    try:
        future = pool.submit(
            image_bytes, orientation, model
        )
    
    except (OCRQueueFull, OCRUnavailable) as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )
    
    try:
        result = await asyncio.wrap_future(future)
    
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


def archive_result(archive, number, filename, page, result):
    stem = archive_stem(number, filename)
    archive.writestr(f"{stem}/page-{page:03d}.json", result.model_dump_json().encode("utf-8"))


async def batch_pages(files, orientation, model, json_zip=None):
    for number, file in enumerate(files, 1):
        try:
            if is_pdf(file):
                number_in_pdf = 1
                texts = []
                while True:
                    image, count = await pdf_page(file, number_in_pdf)
                    result = await recognize(image, orientation, model)
                    texts.append(document_text(result.data))
                    if json_zip is not None:
                        archive_result(json_zip, number, file.filename, number_in_pdf, result)
                    del image, result
                    if number_in_pdf == count:
                        break
                    number_in_pdf += 1
                text = "\n\n\f\n\n".join(texts)
                result = None
            else:
                result = await ocr(file=file, orientation=orientation, model=model, page=1)
                text = document_text(result.data)
                if json_zip is not None:
                    archive_result(json_zip, number, file.filename, 1, result)
        except HTTPException as exc:
            yield number, file.filename, None, None, exc
        except Exception:
            logging.getLogger(__name__).exception("Batch image %s failed", number)
            yield number, file.filename, None, None, HTTPException(500, "OCR processing failed")
        else:
            yield number, file.filename, text, result, None
        finally:
            await file.close()


def archive_stem(number, filename):
    basename = (filename or "").replace("\\", "/").split("/")[-1]
    stem = basename.rsplit(".", 1)[0] or "page"
    stem = re.sub(r'[<>:"|?*\x00-\x1f]', "_", stem)
    return f"{number:03d}-{stem}"


def zip_pages(pages):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for number, filename, page in pages:
            archive.writestr(f"{archive_stem(number, filename)}.txt", page.encode("utf-8"))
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


async def progress_with_json(files, orientation, model, include_regions):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        results = batch_pages(files, orientation, model, json_zip=archive)
        async for line in batch_progress(results, include_regions):
            yield line
        has_results = bool(archive.namelist())
    if has_results:
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        yield json.dumps({"json_archive": encoded}) + "\n"


@router.post("/api/v1/ocr/batch", response_class=PlainTextResponse)
async def batch_ocr(
    files: list[UploadFile] = File(...),
    orientation: DocumentOrientation = Form("auto"),
    model: Literal["paddle", "ketab"] = Form("paddle"),
    output: Literal["txt", "zip", "progress"] = Form("txt"),
    include_regions: bool = Form(False),
    include_json: bool = Form(False),
):
    results = batch_pages(files, orientation, model)
    if output == "progress":
        stream = (progress_with_json(files, orientation, model, include_regions)
                  if include_json else batch_progress(results, include_regions))
        return StreamingResponse(stream, media_type="application/x-ndjson",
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
    page: int = Form(1, ge=1),
):
    result = await ocr(file=file, orientation=orientation, model=model, page=page)
    angle, blocks = page_layout(result.data)
    order = [[[region.item.index for region in row] for row in block] for block in blocks]
    return {"result": result, "tilt": angle, "blocks": order}


@router.post("/api/v1/pdf/page", response_class=Response)
async def pdf_page_image(file: UploadFile = File(...), page: int = Form(1, ge=1)):
    if not is_pdf(file):
        raise HTTPException(400, "Upload a PDF")
    image, count = await pdf_page(file, page)
    return Response(image, media_type="image/png", headers={"X-Page-Count": str(count)})
