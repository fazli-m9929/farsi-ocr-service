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
from .models import DocumentOrientation
from .utils import (
    crop_poly,
    decode_image,
    rotate_image,
)


class OCRQueueFull(Exception):
    pass

class _OCRJob:
    def __init__(
        self,
        image_bytes: bytes,
        future: Future,
        orientation: DocumentOrientation = "auto",
    ):
        self.image_bytes = image_bytes
        self.future = future
        self.orientation = orientation

class OCRWorker:
    def __init__(
        self,
        worker_idx: int,
    ):
        self.worker_idx = worker_idx
        
        self._detection_lock = threading.Lock()
        self.det = TextDetection(
            model_name=settings.DET_MODEL,
            device=settings.DEVICE,
            enable_mkldnn=False,
        )
        
        self._orientation_lock = threading.Lock()
        self.ori = TextLineOrientationClassification(
            model_name=settings.ORIENTATION_MODEL,
            device=settings.DEVICE,
            enable_mkldnn=False,
        )
        
        self.rec = TextRecognition(
            model_name=settings.REC_MODEL,
            device=settings.DEVICE,
            enable_mkldnn=False,
        )
        
        self._queue = Queue(
            maxsize=settings.MAX_QUEUE_SIZE,
        )
        
        self._thread = threading.Thread(
            target=self._process_queue,
            daemon=True,
            name=f"ocr-worker-{worker_idx}",
        )
        
        self._thread.start()
    
    def submit(
        self,
        image_bytes: bytes,
        orientation: DocumentOrientation = "auto",
    ) -> Future:
        future = Future()
        
        job = _OCRJob(
            image_bytes=image_bytes,
            future=future,
            orientation=orientation,
        )
        
        try:
            self._queue.put_nowait(job)
        
        except Full:
            raise OCRQueueFull(
                f"OCR worker {self.worker_idx} queue is full"
            )
        
        return future
    
    def queue_size(self) -> int:
        return self._queue.qsize()
    
    def _process_queue(self):
        while True:
            job: _OCRJob = self._queue.get()
            
            try:
                result = self._compute_ocr(
                    job.image_bytes, job.orientation
                )
                
                job.future.set_result(
                    result
                )
            
            except Exception as exc:
                job.future.set_exception(
                    exc
                )
            
            finally:
                self._queue.task_done()
    
    def correct_document_orientation(self, image: np.ndarray) -> tuple[np.ndarray, str]:
        # A Ketab request and this worker's Paddle job may share this predictor.
        with self._orientation_lock:
            result = self.ori.predict(image)
            orientation = str(result[0]["label_names"][0])
        return rotate_image(image, orientation), orientation

    def _detect(
        self,
        image: np.ndarray,
    ):
        with self._detection_lock:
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
        orientation: DocumentOrientation = "auto",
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
        
        # Recognition
        recognition_results = (
            self._recognize(
                crops
            )
        )
        
        # Construct API data
        data = []
        
        for crop_item, rec_result in zip(
            crop_items,
            recognition_results,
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
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = (
                super().__new__(cls)
            )
            
            cls._instance._initialize()
        
        return cls._instance
    
    def _initialize(self):
        if settings.DEVICE.startswith("gpu"):
            import paddle

            index = int(settings.DEVICE.partition(":")[2] or 0)
            if not paddle.is_compiled_with_cuda() or paddle.device.cuda.device_count() <= index:
                raise RuntimeError(f"{settings.DEVICE} requires a CUDA build of Paddle and a visible GPU")
        self.workers = [
            OCRWorker(
                worker_idx=i
            )
            for i in range(
                settings.THREAD_NUM
            )
        ]
        
        self._worker_count = len(
            self.workers
        )
        
        self._counter = 0
        
        self._counter_lock = (
            threading.Lock()
        )
    
    def _next_worker(
        self,
    ) -> OCRWorker:
        with self._counter_lock:
            worker = self.workers[
                self._counter
            ]
            
            self._counter = (
                self._counter + 1
            ) % self._worker_count
        
        return worker
    
    def prepare_regions(self, image: np.ndarray, orientation: DocumentOrientation = "auto") -> tuple[list[dict], str]:
        return self._next_worker().prepare_regions(image, orientation)

    def submit(
        self,
        image_bytes: bytes,
        orientation: DocumentOrientation = "auto",
    ) -> Future:
        worker = self._next_worker()
        
        return worker.submit(
            image_bytes, orientation
        )
    
    def status(self) -> dict:
        return {
            "workers": [
                {
                    "worker": worker.worker_idx,
                    "queue_size": worker.queue_size(),
                }
                for worker in self.workers
            ]
        }
