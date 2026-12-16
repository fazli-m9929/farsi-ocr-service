import onnxruntime as ort
from ketab_ocr import KetabOCR

from .config import settings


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
