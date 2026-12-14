from functools import cache
from threading import Lock

import logging

import cv2
import onnxruntime as ort
from typing import Annotated
from fastapi import APIRouter, Form, File, HTTPException, UploadFile
from ketab_ocr import KetabOCR

from .config import settings
from .models import DocumentOrientation, OCRDatum, OCRResponse
from .utils import decode_image
from .worker import OCRPool

router = APIRouter()
_model_lock = Lock()


@cache
def load_reader():
    gpu = settings.DEVICE.startswith("gpu")
    if gpu and "CUDAExecutionProvider" not in ort.get_available_providers():
        raise RuntimeError("Install ONNX Runtime with CUDA support for DEVICE=gpu")
    directory = settings.KETAB_MODEL_DIR
    if directory is None:
        reader = KetabOCR.from_hub(lines=None)
    else:
        reader = KetabOCR(directory / "models/v10.onnx")

    if gpu:
        device_id = int(settings.DEVICE.partition(":")[2] or 0)
        reader.session.set_providers([("CUDAExecutionProvider", {"device_id": device_id})])
        if reader.session.get_providers()[0] != "CUDAExecutionProvider":
            raise RuntimeError("Could not activate CUDA for Ketab OCR")
        reader.session.disable_fallback()
    return reader


@router.post("/api/v1/ocr/ketab", response_model=OCRResponse)
def ketab_ocr(file: UploadFile = File(...), orientation: Annotated[DocumentOrientation, Form()] = "auto"):
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(400, "Uploaded file must be an image")
    payload = file.file.read()
    if not payload:
        raise HTTPException(400, "Uploaded image is empty")
    try:
        image = decode_image(payload)
    except (ValueError, cv2.error) as exc:
        raise HTTPException(400, "Unable to decode image") from exc

    regions, orientation = OCRPool().prepare_regions(image, orientation)
    if not regions:
        return OCRResponse(orientation=orientation, data=[])

    with _model_lock:
        try:
            reader = load_reader()
        except Exception as exc:
            logging.getLogger(__name__).exception("Ketab reader initialization failed")
            raise HTTPException(503, "Ketab OCR reader could not be loaded") from exc

    crops = [cv2.cvtColor(region["crop"], cv2.COLOR_BGR2GRAY) for region in regions]
    texts = reader.read_many(crops, split=False)
    data = [
        OCRDatum(index=region["index"], orientation="0", text=text, poly=region["poly"].tolist())
        for region, text in zip(regions, texts, strict=True)
    ]
    return OCRResponse(orientation=orientation, data=data)
