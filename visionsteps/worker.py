"""อ่านกล้องและประมวลผลนอกเธรดหน้าจอ หน้าจอจึงไม่ค้างเมื่อเครื่องช้า"""

from __future__ import annotations

import copy
import sys
import threading
import time

import cv2
from PySide6.QtCore import QThread, Signal


class Worker(QThread):
    done = Signal(object, object, float)  # ภาพต้นฉบับ, ผลทุกขั้น, เวลารวม ms
    camera_failed = Signal(str)

    def __init__(self):
        super().__init__()
        self._cond = threading.Condition()
        self._pipe = self._frame = self._camera = None
        self._dirty = self._stop = False
        self._ready = True  # หน้าจอแสดงผลครั้งก่อนเสร็จแล้ว

    def _update(self, **values):
        with self._cond:
            for key, value in values.items():
                setattr(self, key, value)
            self._cond.notify()

    def set_pipeline(self, pipe):
        self._update(_pipe=copy.deepcopy(pipe), _dirty=True)

    def set_image(self, image):
        self._update(_frame=image, _camera=None, _dirty=True)

    def set_camera(self, index):
        self._update(_camera=index)

    def shown(self):
        self._update(_ready=True)

    def stop(self):
        self._update(_stop=True)
        self.wait(5000)

    def run(self):
        cap, opened, misses = None, None, 0
        try:
            while True:
                with self._cond:
                    self._cond.wait_for(
                        lambda live=opened is not None: self._stop or live or self._camera is not None or (self._dirty and self._ready)
                    )
                    if self._stop:
                        return
                    wanted = self._camera
                if wanted != opened:
                    if cap is not None:
                        cap.release()
                    cap, opened, misses = None, wanted, 0
                    if wanted is None:
                        continue
                    cap = cv2.VideoCapture(wanted, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                frame = None
                if cap is not None:
                    ok, frame = cap.read()
                    if not ok:
                        misses += 1
                        if not cap.isOpened() or misses > 30:
                            cap.release()
                            cap = opened = None
                            self._update(_camera=None)
                            self.camera_failed.emit("อ่านภาพจากกล้องไม่ได้ ตรวจสายกล้อง ปิดโปรแกรมอื่นที่ใช้กล้องอยู่ หรือลองกล้องหมายเลขอื่น")
                        time.sleep(0.03)
                        continue
                    misses = 0
                with self._cond:
                    if frame is not None and self._camera == opened:
                        self._frame, self._dirty = frame, True
                    if not (self._dirty and self._ready) or self._frame is None or self._pipe is None:
                        if self._frame is None or self._pipe is None:
                            self._dirty = False
                        continue
                    source, pipe = self._frame, self._pipe
                    self._dirty = self._ready = False
                start = time.perf_counter()
                results = pipe.run(source)
                self.done.emit(source, results, (time.perf_counter() - start) * 1000)
        finally:
            if cap is not None:
                cap.release()
