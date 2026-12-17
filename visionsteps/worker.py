"""อ่านกล้องและประมวลผลนอกเธรดหน้าจอ หน้าจอจึงไม่ค้างเมื่อเครื่องช้า"""

from __future__ import annotations

import copy
import itertools
import threading
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QThread, Signal

from . import cameras
from .cameras import MANUAL, CameraInfo

NO_FRAME_SECONDS = 2.5  # ไม่ได้ภาพนานเท่านี้ถือว่ากล้องหลุด
FIRST_FRAME_SECONDS = 6.0  # กล้องบางตัวเริ่มส่งภาพช้า
RETRY_SECONDS = 1.0


@dataclass(eq=False)
class CameraRequest:
    info: CameraInfo | None  # ไม่ระบุ = กล้องตัวแรกที่พบ
    saved: dict = field(default_factory=dict)  # ค่าที่ผู้ใช้ตั้งไว้
    start: dict = field(default_factory=dict)  # ค่าก่อนโปรแกรมแก้ ใช้ตอนกลับค่าเริ่มต้น


@dataclass(frozen=True)
class CameraReport:
    info: CameraInfo
    number: int  # คำสั่งล่าสุดที่ทำแล้ว
    values: dict  # ค่าปัจจุบัน เฉพาะรายการที่กล้องปรับได้จริง
    saved: dict
    start: dict
    refused: tuple | None = None  # (key, ค่าที่ขอ) เมื่อกล้องใช้ค่าอื่นแทน
    driver_window: bool = False  # หน้าต่างของไดรเวอร์เปิดอยู่
    has_driver_window: bool = False


class Worker(QThread):
    done = Signal(object, object, float)  # ภาพต้นฉบับ, ผลทุกขั้น, เวลารวม ms
    camera_failed = Signal(str)
    camera_opened = Signal(object)  # CameraInfo ได้ภาพแรกแล้ว ทั้งครั้งแรกและหลังเสียบกลับ
    camera_lost = Signal(object)  # CameraInfo หลุดระหว่างใช้ กำลังรอเสียบกลับ
    camera_report = Signal(object)  # CameraReport
    camera_rate = Signal(object, float)  # (กว้าง, สูง), ภาพต่อวินาทีที่ได้จริง
    camera_waiting = Signal(bool)  # True = ปิดกล้องไม่ได้จนกว่าหน้าต่างของไดรเวอร์จะปิด, False = ปิดแล้ว
    inspected = Signal(int, object, object)  # หมายเลขจาก inspect(), ภาพที่ใช้ตรวจ, ผลทุกขั้นของภาพนั้น ส่งก่อน done ของภาพเดียวกัน
    inspect_dropped = Signal(int)  # ภาพเปลี่ยนหรือเปลี่ยนกล้องก่อนได้ผล ไม่ได้ตรวจ

    def __init__(self):
        super().__init__()
        self._cond = threading.Condition()
        self._pipe = self._frame = self._camera = None
        self._commands: list[tuple] = []
        self._numbers = itertools.count(1)
        self._dirty = self._stop = False
        self._ready = True  # หน้าจอแสดงผลครั้งก่อนเสร็จแล้ว
        # การตรวจหนึ่งครั้งต้องได้ผลของภาพเดียวที่ชัดเจน: ภาพนิ่งที่ใช้อยู่ หรือภาพจากกล้องที่เริ่มอ่านหลังสั่งตรวจ
        self._inspect_numbers = itertools.count(1)
        self._waiting: list[int] = []  # รอภาพใหม่จากกล้อง
        self._tagged: list[int] = []  # ตรวจด้วย self._frame

    def _update(self, **values):
        with self._cond:
            for key, value in values.items():
                setattr(self, key, value)
            self._cond.notify()

    def set_pipeline(self, pipe):
        self._update(_pipe=copy.deepcopy(pipe), _dirty=True)

    def set_image(self, image):
        self._drop_inspections(_frame=image, _camera=None, _dirty=True)

    def set_camera(self, info: CameraInfo | None, saved=None, start=None):
        self._drop_inspections(_camera=CameraRequest(info, dict(saved or {}), dict(start or {})), _commands=[])

    def inspect(self) -> int:
        """สั่งตรวจหนึ่งครั้ง คืนหมายเลขไว้เทียบกับ inspected ภาพนิ่ง: ตรวจภาพที่ใช้อยู่ กล้อง: ตรวจภาพถัดไปที่อ่านหลังสั่ง"""
        with self._cond:
            number = next(self._inspect_numbers)
            if self._camera is None:
                self._tagged.append(number)
                self._dirty = True
            else:
                self._waiting.append(number)
            self._cond.notify()
        return number

    def cancel_inspections(self):
        """ทิ้งการตรวจที่ยังไม่ได้ผล โดยไม่ส่ง inspect_dropped"""
        self._update(_waiting=[], _tagged=[])

    def _drop_inspections(self, **values):
        """ภาพหรือกล้องเปลี่ยน การตรวจที่ค้างไม่มีภาพที่ตรงกับตอนสั่งแล้ว"""
        with self._cond:
            dropped = self._waiting + self._tagged
            self._waiting, self._tagged = [], []
        self._update(**values)
        for number in dropped:
            self.inspect_dropped.emit(number)

    def camera_command(self, name, key=None, value=None) -> int:
        """name: probe, set, reset หรือ driver คืนหมายเลขคำสั่งไว้เทียบกับ CameraReport.number"""
        with self._cond:
            number = next(self._numbers)
            if name == "set":  # กดปรับรัวๆ ให้ส่งเฉพาะค่าล่าสุด
                self._commands = [c for c in self._commands if c[1:3] != (name, key)]
            self._commands.append((number, name, key, value))
        return number

    def shown(self):
        self._update(_ready=True)

    def stop(self):
        self._update(_stop=True)
        self.wait(5000)

    def _give_up(self, request, text):
        with self._cond:
            if self._camera is not request:
                return  # ผู้ใช้เปลี่ยนกล้องไปแล้ว
            self._camera = None
        self.camera_failed.emit(text)

    def run(self):
        live = None
        try:
            while True:
                with self._cond:
                    self._cond.wait_for(
                        lambda live=live: self._stop or live is not None or self._camera is not None or (self._dirty and self._ready)
                    )
                    if self._stop:
                        return
                    wanted, commands, self._commands = self._camera, self._commands, []
                    asked = list(self._waiting)  # สั่งก่อนเริ่มอ่านภาพนี้ ภาพนี้จึงได้หลังสั่ง
                if (live.request if live else None) is not wanted:
                    if live is not None:
                        live.close()
                    live = None if wanted is None else _Live(self, wanted)
                frame = live.step(commands) if live else None
                with self._cond:
                    if frame is not None and self._camera is wanted:
                        self._frame, self._dirty = frame, True
                        if asked:
                            self._waiting = [n for n in self._waiting if n not in asked]
                            self._tagged += asked  # ภาพที่ติดหมายเลขแล้วถูกแทนก่อนประมวลผล หมายเลขย้ายไปภาพใหม่ ซึ่งก็ได้หลังสั่งเช่นกัน
                    if not (self._dirty and self._ready) or self._frame is None or self._pipe is None:
                        if self._frame is None or self._pipe is None:
                            self._dirty = False
                        continue
                    source, pipe = self._frame, self._pipe
                    tags, self._tagged = self._tagged, []
                    self._dirty = self._ready = False
                start = time.perf_counter()
                results = pipe.run(source)
                for number in tags:
                    self.inspected.emit(number, source, results)
                self.done.emit(source, results, (time.perf_counter() - start) * 1000)
        finally:
            if live is not None:
                live.close()


class _Live:
    """กล้องหนึ่งตัวที่กำลังใช้: เปิด รับคำสั่ง อ่านภาพ และเปิดใหม่เมื่อเสียบกลับ ทำงานในเธรดของ Worker"""

    def __init__(self, worker: Worker, request: CameraRequest):
        self.worker, self.request = worker, request
        self.info = request.info
        self.saved, self.start = request.saved, request.start
        self.source = None
        self.number = 0
        self.worked = False  # เคยได้ภาพแล้ว ถ้าหลุดจึงรอเสียบกลับ
        self.driver = False
        self._retry_at = 0.0

    # ---------- เปิดและปิด ----------
    def _connect(self):
        info = cameras.find_camera(self.info)
        if info is None:
            if not self.worked:
                text = "ไม่พบกล้องที่ต่ออยู่ เสียบสาย USB แล้วลองใหม่"
                if self.info is not None:
                    text = f"ไม่พบ {self.info.name} เสียบสายแล้วลองใหม่ หรือเลือกตัวอื่นในเมนู กล้อง"
                self.worker._give_up(self.request, text)
            return
        source = cameras.open_source(info)
        if not source.open():
            source.close()
            if not self.worked:
                self._cannot_read(info)
            return
        self.info, self.source = info, source
        if not self.start:
            self.start = source.snapshot()
        source.apply(self.saved)
        self._first, self._last = True, time.monotonic()
        self._count, self._since = 0, self._last

    def _cannot_read(self, info):
        self.worker._give_up(self.request, f"อ่านภาพจาก {info.name} ไม่ได้ ตรวจสายกล้อง ปิดโปรแกรมอื่นที่ใช้กล้องอยู่ หรือเลือกตัวอื่นในเมนู กล้อง")

    def close(self):
        if self.source is None:
            return
        if self.driver:  # ปิดกล้องขณะหน้าต่างของไดรเวอร์เปิดอยู่ OpenCV จะล้ม
            self.worker.camera_waiting.emit(True)
            while self.source.driver_window_open() and not self.worker._stop:
                time.sleep(0.1)
            self.worker.camera_waiting.emit(False)
        self.source.close()
        self.source, self.driver = None, False

    def _lost(self):
        if self.worked and self.info.id:
            self.worker.camera_lost.emit(self.info)
            self.close()
            self._retry_at = time.monotonic() + RETRY_SECONDS
        else:
            self._cannot_read(self.info)

    # ---------- หนึ่งรอบ ----------
    def step(self, commands):
        """ทำคำสั่งที่ค้าง แล้วคืนภาพใหม่ หรือ None"""
        if self.source is None:
            if time.monotonic() >= self._retry_at:
                self._connect()
                self._retry_at = time.monotonic() + RETRY_SECONDS
            if self.source is None:
                time.sleep(0.03)
                return None
        if self.driver and not self.source.driver_window_open():
            self.driver = False
            self._report()
        for number, name, key, value in commands:
            self.number = number
            if not self.driver:
                getattr(self, f"_do_{name}")(key, value)
                self._last = time.monotonic()  # กล้องเปิดใหม่ตอนเปลี่ยนความละเอียด
        frame = self.source.read()
        now = time.monotonic()
        if frame is None:
            if now - self._last > (FIRST_FRAME_SECONDS if self._first else NO_FRAME_SECONDS):
                self._lost()
            time.sleep(0.03)
            return None
        self._last = now
        if self._first:
            self._first, self.worked = False, True
            self.worker.camera_opened.emit(self.info)
            self._count, self._since = 0, now
        self._count += 1
        if now - self._since >= 1:
            self.worker.camera_rate.emit((frame.shape[1], frame.shape[0]), self._count / (now - self._since))
            self._count, self._since = 0, now
        return frame

    # ---------- คำสั่ง ----------
    def _report(self, refused=None):
        source = self.source
        self.worker.camera_report.emit(CameraReport(
            self.info, self.number, source.settings(), dict(self.saved), dict(self.start), refused, self.driver, source.has_driver_window,
        ))

    def _do_probe(self, _key, _value):
        self._report()

    def _do_set(self, key, value):
        actual = self.source.set(key, value)
        if key == "fps" and not value:
            self.saved.pop(key, None)
        elif actual is not None:
            self.saved[key] = actual
        if key in MANUAL:  # ค่าที่ตั้งเองมีผลเฉพาะตอนปิดโหมดอัตโนมัติ
            self.saved.pop(MANUAL[key], None)
            manual = None if actual else self.source.settings().get(MANUAL[key])
            if manual is not None:
                self.saved[MANUAL[key]] = manual
        self._report((key, value) if actual != value else None)

    def _do_reset(self, _key, _value):
        self.source.reset(self.start)
        self.saved = {}
        self._report()

    def _do_driver(self, _key, _value):
        self.driver = self.source.show_driver_window()
        self._report(None if self.driver else ("driver", None))


class CameraLister(QObject):
    """อ่านรายชื่อกล้องในเธรดแยก บางเครื่องใช้เวลาหลายวินาที"""

    listed = Signal(object)  # list[CameraInfo]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread = None

    def refresh(self):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._list, daemon=True)
            self._thread.start()

    def _list(self):
        found = cameras.list_cameras()
        try:
            self.listed.emit(found)
        except RuntimeError:
            pass  # ปิดโปรแกรมไปก่อนอ่านเสร็จ
