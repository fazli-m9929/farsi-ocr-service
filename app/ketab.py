from functools import cache
from threading import Lock

import logging

import cv2
import onnxruntime as ort
from fastapi import APIRouter, File, HTTPException, UploadFile
from ketab_ocr import KetabOCR
from ketab_ocr.ocr import LINE_FINDER, hub_download
from ketab_ocr.book.lines.detect import line_crop
from ketab_ocr.book.models.text_lines import TextLineDetector

from .config import settings
from .models import OCRDatum, OCRResponse
from .utils import decode_image
from .worker import OCRPool

router = APIRouter()
_model_lock = Lock()


@cache
def load_models():
    gpu = settings.DEVICE.startswith("gpu")
    if gpu and "CUDAExecutionProvider" not in ort.get_available_providers():
        raise RuntimeError("Install ONNX Runtime with CUDA support for DEVICE=gpu")
    path = hub_download(LINE_FINDER)
    detector = TextLineDetector(path)
    reader = KetabOCR.from_hub(lines=None)
    if gpu:
        device_id = int(settings.DEVICE.partition(":")[2] or 0)
        for session in (detector.session, reader.session):
            session.set_providers([("CUDAExecutionProvider", {"device_id": device_id})])
            if session.get_providers()[0] != "CUDAExecutionProvider":
                raise RuntimeError("Could not activate CUDA for Ketab OCR")
            session.disable_fallback()
    return detector, reader


@router.post("/api/v1/ocr/ketab", response_model=OCRResponse)
def ketab_ocr(file: UploadFile = File(...)):
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(400, "Uploaded file must be an image")
    payload = file.file.read()
    if not payload:
        raise HTTPException(400, "Uploaded image is empty")
    try:
        image = decode_image(payload)
    except (ValueError, cv2.error) as exc:
        raise HTTPException(400, "Unable to decode image") from exc

    corrected, orientation = OCRPool().correct_document_orientation(image)
    gray = cv2.cvtColor(corrected, cv2.COLOR_BGR2GRAY)

    with _model_lock:
        try:
            detector, reader = load_models()
        except Exception as exc:
            logging.getLogger(__name__).exception("Ketab model initialization failed")
            raise HTTPException(503, "Ketab OCR models could not be loaded") from exc
    boxes = sorted(detector.detect(gray), key=lambda box: (box[1], -box[2]))
    crops = [line_crop(gray, box) for box in boxes]
    texts = reader.read_many(crops, split=False) if crops else []
    data = [
        OCRDatum(
            index=i, orientation="0", text=text,
            poly=[[left, top], [right, top], [right, bottom], [left, bottom]]
        ) for i, ((left, top, right, bottom), text) in enumerate(zip(boxes, texts, strict=True))
    ]
    return OCRResponse(orientation=orientation, data=data)
