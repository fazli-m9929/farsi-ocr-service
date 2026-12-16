import threading
import time
import unittest
from unittest.mock import patch

from app import worker


class WorkerPoolTests(unittest.TestCase):
    def setUp(self):
        for name in ("TextDetection", "TextLineOrientationClassification", "TextRecognition"):
            self.enterContext(patch.object(worker, name))
        self.enterContext(patch.object(worker.settings, "DEVICE", "cpu"))
        self.enterContext(patch.object(worker.settings, "THREAD_NUM", 2))
        self.enterContext(patch.object(worker.settings, "MAX_QUEUE_SIZE", 1))
        self.reader = self.enterContext(patch.object(worker, "load_reader", side_effect=object))
        self.pool = worker.OCRPool()
        self.addCleanup(self.pool.stop)

    def wait_until(self, predicate):
        deadline = time.monotonic() + 5
        while not predicate():
            if time.monotonic() >= deadline:
                self.fail("Timed out waiting for worker state")
            time.sleep(.005)

    def test_no_requests_are_accepted_until_both_workers_are_ready(self):
        loading = threading.Event()
        release = threading.Event()
        self.addCleanup(release.set)

        def load_reader():
            loading.set()
            release.wait(5)
            return object()

        self.reader.side_effect = load_reader
        self.pool.start()
        self.assertTrue(loading.wait(5))
        self.assertFalse(self.pool.status()["ready"])
        with self.assertRaises(worker.OCRUnavailable):
            self.pool.submit(b"waiting", model="ketab")
        release.set()
        self.wait_until(lambda: self.pool.status()["ready"])

    def test_loading_failure_blocks_the_entire_pool(self):
        self.reader.side_effect = [object(), RuntimeError("missing reader")]
        with self.assertLogs(worker.__name__, level="ERROR"):
            self.pool.start()
            self.wait_until(lambda: any(w["readers"]["ketab"] == "failed"
                                        for w in self.pool.status()["workers"]))
        self.assertFalse(self.pool.status()["ready"])
        with self.assertRaises(worker.OCRUnavailable):
            self.pool.submit(b"image", model="paddle")

    def test_both_models_share_capacity_and_skip_full_queues(self):
        gates = [threading.Event(), threading.Event()]
        def recognize(instance, data, angle, model):
            if data == b"hold":
                gates[instance.worker_idx].wait(5)
            return model

        self.enterContext(patch.object(worker.OCRWorker, "_compute_ocr", recognize))
        for gate in gates:
            self.addCleanup(gate.set)
        self.pool.start()
        self.wait_until(lambda: self.pool.status()["ready"])
        self.assertEqual(self.reader.call_count, 2)
        self.assertIsNot(self.pool.workers[0].ketab, self.pool.workers[1].ketab)
        a = self.pool.submit(b"hold", model="ketab")
        b = self.pool.submit(b"hold", model="paddle")
        self.wait_until(lambda: [w["active_model"] for w in self.pool.status()["workers"]] == ["ketab", "paddle"])
        c = self.pool.submit(b"queued", model="paddle")
        d = self.pool.submit(b"queued", model="ketab")
        with self.assertRaises(worker.OCRQueueFull):
            self.pool.submit(b"full")
        gates[1].set()
        self.assertEqual(d.result(timeout=5), "ketab")
        # The next round-robin candidate (worker zero) still has a full queue.
        self.assertEqual(self.pool.submit(b"spill").result(timeout=5), "paddle")
        gates[0].set()
        self.assertEqual([f.result(timeout=5) for f in (a, b, c)], ["ketab", "paddle", "paddle"])
