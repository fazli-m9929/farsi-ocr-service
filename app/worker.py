import logging
import threading

from concurrent.futures import Future
from queue import Full, Queue

import numpy as np
import cv2

from paddleocr import (
    TextDetection,
    TextLineOrientationClassification,
    TextRecognition,
)

from .config import settings
from .ketab import load_reader
from .models import DocumentOrientation
from .utils import (
    crop_poly,
    decode_image,
    rotate_image,
)


class OCRQueueFull(Exception):
    pass

class OCRUnavailable(Exception):
    pass


class OCRWorker:
    def __init__(self, worker_idx, load_lock):
        self.worker_idx = worker_idx
        self.load_lock = load_lock
        self.readers = {"paddle": "loading", "ketab": "loading"}
        self.active_model = None
        self.queue = Queue(maxsize=settings.MAX_QUEUE_SIZE)
        self.thread = threading.Thread(target=self.run, name=f"ocr-worker-{worker_idx}", daemon=True)

    def run(self):
        reader = "paddle"
        try:
            # Serialize initialization so workers do not populate model caches concurrently.
            with self.load_lock:
                options = dict(device=settings.DEVICE, enable_mkldnn=False)
                if settings.DEVICE.startswith("gpu"):
                    import paddle
                    index = int(settings.DEVICE.partition(":")[2] or 0)
                    if not paddle.is_compiled_with_cuda() or paddle.device.cuda.device_count() <= index:
                        raise RuntimeError(f"{settings.DEVICE} requires a CUDA build of Paddle and a visible GPU")
                self.det = TextDetection(model_name=settings.DET_MODEL, **options)
                self.ori = TextLineOrientationClassification(model_name=settings.ORIENTATION_MODEL, **options)
                self.rec = TextRecognition(model_name=settings.REC_MODEL, **options)
                self.readers[reader] = "ready"
                reader = "ketab"
                self.ketab = load_reader()
                self.readers[reader] = "ready"
        except Exception:
            self.readers[reader] = "failed"
            if reader == "paddle":
                self.readers["ketab"] = "unavailable"
            logging.getLogger(__name__).exception("Worker %s could not load %s", self.worker_idx, reader)
            return

        while True:
            job = self.queue.get()
            if job is None:
                return
            image_bytes, orientation, model, future = job
            if not future.set_running_or_notify_cancel():
                continue
            self.active_model = model
            try:
                future.set_result(self._compute_ocr(image_bytes, orientation, model))
            except Exception as exc:
                future.set_exception(exc)
            finally:
                self.active_model = None
                del job, image_bytes, future

    def correct_document_orientation(self, image: np.ndarray) -> tuple[np.ndarray, str]:
        result = self.ori.predict(image)
        orientation = str(result[0]["label_names"][0])
        return rotate_image(image, orientation), orientation

    def _detect(
        self,
        image: np.ndarray,
    ):
        result = self.det.predict(image)

        polys = result[0][
            "dt_polys"
        ]
        
        return polys
    
    def _make_crops(
        self,
        image: np.ndarray,
        polys,
    ) -> list[dict]:
        items = []
        
        for index, poly in enumerate(polys):
            try:
                crop = crop_poly(
                    image,
                    poly,
                )
            
            except ValueError:
                continue
            
            items.append(
                {
                    "index": index,
                    "poly": poly,
                    "crop": crop,
                }
            )
        
        return items
    
    def _recognize(
        self,
        crops: list[np.ndarray],
    ) -> list[dict]:
        if not crops:
            return []
        
        rotated_crops = []
        metadata = []
        
        for crop_index, crop in enumerate(crops):
            candidates = [
                (
                    "0",
                    crop,
                ),
                (
                    "90",
                    cv2.rotate(
                        crop,
                        cv2.ROTATE_90_CLOCKWISE,
                    ),
                ),
                (
                    "270",
                    cv2.rotate(
                        crop,
                        cv2.ROTATE_90_COUNTERCLOCKWISE,
                    ),
                ),
                (
                    "180",
                    cv2.rotate(
                        crop,
                        cv2.ROTATE_180,
                    ),
                ),
            ]
            
            for orientation, rotated_crop in candidates:
                rotated_crops.append(
                    rotated_crop
                )
                
                metadata.append(
                    {
                        "crop_index": crop_index,
                        "orientation": orientation,
                    }
                )
        
        # One batched recognition call for all rotations
        results = self.rec.predict(
            rotated_crops
        )
        
        # Collect 4 candidates for each original crop
        candidates_by_crop = [
            []
            for _ in crops
        ]
        
        for meta, result in zip(
            metadata,
            results,
        ):
            score = float(
                result["rec_score"]
            )
            
            candidates_by_crop[
                meta["crop_index"]
            ].append(
                {
                    "orientation": meta["orientation"],
                    "text": result["rec_text"],
                    "score": score,
                }
            )
        
        # Pick highest-scoring orientation
        output = []
        
        for candidates in candidates_by_crop:
            best = max(
                candidates,
                key=lambda item: item["score"],
            )
            
            output.append(
                {
                    "orientation": best["orientation"],
                    "text": best["text"],
                    "score": best["score"],
                }
            )
        
        return output
    
    def prepare_regions(self, image: np.ndarray, orientation: DocumentOrientation = "auto") -> tuple[list[dict], str]:
        if orientation == "auto":
            corrected, orientation = self.correct_document_orientation(image)
        else:
            corrected = rotate_image(image, orientation)
        return self._make_crops(corrected, self._detect(corrected)), orientation

    def _compute_ocr(
        self,
        image_bytes: bytes,
        orientation: DocumentOrientation,
        model: str,
    ) -> dict:
        # Decode uploaded image
        image = decode_image(
            image_bytes
        )
        
        crop_items, document_orientation = self.prepare_regions(image, orientation)
        crops = [
            item["crop"]
            for item in crop_items
        ]
        
        if model == "ketab":
            gray = [cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) for crop in crops]
            texts = self.ketab.read_many(gray, split=False) if gray else []
            recognition_results = [{"orientation": "0", "text": text} for text in texts]
        else:
            recognition_results = self._recognize(crops)

        # Construct API data
        data = []
        
        for crop_item, rec_result in zip(
            crop_items,
            recognition_results,
            strict=True,
        ):
            poly = np.asarray(
                crop_item["poly"],
                dtype=float,
            ).tolist()
            
            item = {
                "index": crop_item["index"],
                "poly": poly,
                "text": rec_result["text"],
            }
            
            if rec_result["orientation"] is not None:
                item["orientation"] = (
                    rec_result["orientation"]
                )
            
            data.append(
                item
            )
        
        return {
            "orientation": document_orientation,
            "data": data,
        }

class OCRPool:
    def __init__(self):
        self.workers = []
        self.lock = threading.Lock()
        self.next_index = 0

    def start(self):
        with self.lock:
            load_lock = threading.Lock()
            self.workers = [OCRWorker(i, load_lock) for i in range(settings.THREAD_NUM)]
            self.next_index = 0
            for worker in self.workers:
                worker.thread.start()

    def stop(self):
        with self.lock:
            workers, self.workers = self.workers, []
        for worker in workers:
            if worker.thread.is_alive():
                worker.queue.put(None)
                worker.thread.join()

    def _ready(self):
        return bool(self.workers) and all(
            worker.thread.is_alive() and all(state == "ready" for state in worker.readers.values())
            for worker in self.workers
        )

    def submit(self, image_bytes, orientation="auto", model="paddle"):
        with self.lock:
            if not self._ready():
                raise OCRUnavailable("OCR workers are not ready")
            future = Future()
            for offset in range(len(self.workers)):
                index = (self.next_index + offset) % len(self.workers)
                try:
                    self.workers[index].queue.put_nowait((image_bytes, orientation, model, future))
                except Full:
                    continue
                self.next_index = (index + 1) % len(self.workers)
                return future
            raise OCRQueueFull("All OCR worker queues are full")

    def status(self):
        with self.lock:
            ready = self._ready()
            return {
                "status": "ok" if ready else "not_ready",
                "ready": ready,
                "workers": [
                    {
                        "worker": worker.worker_idx,
                        "queue_size": worker.queue.qsize(),
                        "queue_capacity": worker.queue.maxsize,
                        "active_model": worker.active_model,
                        "readers": worker.readers.copy(),
                    }
                    for worker in self.workers
                ],
            }
