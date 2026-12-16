"""รายชื่อกล้อง การเปิดกล้อง และค่าที่ปรับได้

กล้องแต่ละชนิดอยู่หลัง CameraSource ตอนนี้มีแบบเดียวคือ OpenCVCamera
ถ้าจะเพิ่มกล้องอุตสาหกรรมให้เขียน CameraSource ตัวใหม่ แล้วเลือกใช้ใน open_source()
"""

from __future__ import annotations

import json
import sys
from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass, replace

import cv2
from PySide6.QtCore import QSettings

WINDOWS = sys.platform == "win32"
BACKEND = cv2.CAP_DSHOW if WINDOWS else cv2.CAP_ANY
DEFAULT_SIZE = (1280, 720)


# ---------- รายชื่อกล้อง ----------
@dataclass(frozen=True)
class CameraInfo:
    id: str  # คงเดิมแม้หมายเลขเปลี่ยน ว่าง = ไม่รู้
    name: str
    index: int  # หมายเลขของ OpenCV ใช้กับ BACKEND เท่านั้น

    def same(self, other: CameraInfo | None) -> bool:
        return other is not None and self.id == other.id and (bool(self.id) or self.index == other.index)


def _enumerate() -> list[tuple[int, str, str]]:
    """(หมายเลข, ชื่อ, ที่อยู่อุปกรณ์) ลำดับเดียวกับที่ OpenCV ใช้กับ CAP_DSHOW"""
    if not WINDOWS:
        raise NotImplementedError
    from cv2_enumerate_cameras import enumerate_cameras

    return [(c.index, c.name, c.path) for c in enumerate_cameras(BACKEND)]


def list_cameras() -> list[CameraInfo]:
    """ว่าง = ไม่มีกล้องต่ออยู่ ถ้าอ่านรายชื่อไม่ได้จะคืนกล้องหมายเลข 0-3 ซึ่งไม่มี id"""
    try:
        found = _enumerate()
    except Exception:  # ไม่มีแพ็กเกจ หรือไดรเวอร์กล้องบางตัวทำให้อ่านรายชื่อไม่ได้
        return [CameraInfo("", f"กล้องหมายเลข {i}", i) for i in range(4)]
    cameras, used = [], Counter()
    for index, name, path in found:
        name = " ".join((name or "").split()) or f"กล้องหมายเลข {index}"
        key = path or f"name:{name}"  # กล้องเสมือน เช่น OBS ไม่มีที่อยู่อุปกรณ์
        used[key] += 1
        cameras.append(CameraInfo(key if used[key] == 1 else f"{key}#{used[key]}", name, index))
    # ชื่อซ้ำเติมเลขตามลำดับ id กล้องตัวเดิมจึงได้เลขเดิมแม้หมายเลขของ OpenCV สลับกัน
    same = Counter(c.name for c in cameras)
    number, label = Counter(), {}
    for c in sorted(cameras, key=lambda c: c.id):
        number[c.name] += 1
        label[c.id] = f"{c.name} ({number[c.name]})" if same[c.name] > 1 else c.name
    return [replace(c, name=label[c.id]) for c in cameras]


def find_camera(wanted: CameraInfo | None) -> CameraInfo | None:
    """หากล้องตัวเดิมจาก id เพราะหมายเลขเปลี่ยนได้ทุกครั้งที่เสียบใหม่ ไม่ระบุ = กล้องตัวแรก"""
    if wanted is not None and not wanted.id:
        return wanted
    cameras = list_cameras()
    if wanted is None:
        return cameras[0] if cameras else None
    if cameras and not cameras[0].id:
        return wanted  # อ่านรายชื่อไม่ได้ ลองหมายเลขล่าสุดที่รู้
    return next((c for c in cameras if c.id == wanted.id), None)


# ---------- ค่าที่ปรับได้ ----------
@dataclass(frozen=True)
class Setting:
    key: str
    label: str
    prop: str = ""
    step: int = 1
    auto: str = ""  # key ของสวิตช์อัตโนมัติที่คุมค่านี้
    switch: bool = False
    help: str = ""


SETTINGS = (
    Setting("size", "ความละเอียด"),
    Setting("fps", "ภาพต่อวินาที", "CAP_PROP_FPS"),
    Setting("auto_exposure", "ปรับแสงอัตโนมัติ", "CAP_PROP_AUTO_EXPOSURE", switch=True),
    Setting("exposure", "เวลาเปิดรับแสง (Exposure)", "CAP_PROP_EXPOSURE", auto="auto_exposure", help="ค่ามากขึ้น ภาพสว่างขึ้น แต่ของที่เคลื่อนที่จะเบลอ"),
    Setting("gain", "ขยายสัญญาณ (Gain)", "CAP_PROP_GAIN", help="ค่ามากขึ้น ภาพสว่างขึ้น แต่มีจุดรบกวนมากขึ้น"),
    Setting("auto_wb", "สมดุลสีขาวอัตโนมัติ", "CAP_PROP_AUTO_WB", switch=True),
    Setting("white_balance", "อุณหภูมิสี (White balance)", "CAP_PROP_WB_TEMPERATURE", step=100, auto="auto_wb", help="ปรับจนกระดาษขาวดูเป็นสีขาว"),
    Setting("autofocus", "โฟกัสอัตโนมัติ", "CAP_PROP_AUTOFOCUS", switch=True),
    Setting("focus", "ระยะโฟกัส (Focus)", "CAP_PROP_FOCUS", step=5, auto="autofocus", help="ปรับจนขอบชิ้นงานคมที่สุด"),
    Setting("brightness", "ความสว่าง (Brightness)", "CAP_PROP_BRIGHTNESS"),
    Setting("contrast", "ความต่างของแสง (Contrast)", "CAP_PROP_CONTRAST"),
)
BY_KEY = {s.key: s for s in SETTINGS}
MANUAL = {s.auto: s.key for s in SETTINGS if s.auto}  # สวิตช์อัตโนมัติ -> ค่าที่ตั้งเอง


def clean_settings(data) -> dict:
    """อ่านค่าที่เก็บไว้ ทิ้งส่วนที่ไม่รู้จักหรือผิดชนิด"""
    clean = {}
    for key, value in data.items() if isinstance(data, dict) else ():
        spec = BY_KEY.get(key)
        numbers = value if isinstance(value, (list, tuple)) else [value]
        if spec is None or not all(isinstance(n, (int, float)) and abs(n) < 1e6 for n in numbers):
            continue
        if key == "size":
            if len(numbers) == 2 and min(numbers) > 0:
                clean[key] = (int(numbers[0]), int(numbers[1]))
        elif len(numbers) == 1 and isinstance(value, bool) == spec.switch:
            clean[key] = value if spec.switch else round(value)
    return clean


def _raw(spec: Setting, value) -> float:
    """ค่าที่ส่งให้ OpenCV"""
    if spec.switch:
        if spec.key == "auto_exposure" and not WINDOWS:
            return 3 if value else 1  # V4L2
        return int(value)
    return value


def opencv_calls(settings: dict) -> list[tuple[str, float]]:
    """ลำดับคำสั่ง VideoCapture.set ใช้ร่วมกันทั้งในโปรแกรมและไฟล์ .py ที่ส่งออก"""
    calls = []
    for spec in SETTINGS:
        if spec.key not in settings or (spec.auto and settings.get(spec.auto)):
            continue  # กล้องปรับให้เองอยู่ ถ้าตั้งค่าซ้ำจะไปปิดโหมดอัตโนมัติ
        value = settings[spec.key]
        if spec.key == "size":
            calls += [("CAP_PROP_FRAME_WIDTH", value[0]), ("CAP_PROP_FRAME_HEIGHT", value[1])]
        else:
            calls.append((spec.prop, _raw(spec, value)))
    return calls


# ---------- กล้อง ----------
class CameraSource(ABC):
    """เรียกทุกคำสั่งจากเธรดเดียวกัน (Worker)"""

    has_driver_window = False

    @abstractmethod
    def open(self) -> bool: ...

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def read(self):
        """ภาพถัดไป หรือ None ถ้ายังไม่ได้ภาพ"""

    @abstractmethod
    def settings(self) -> dict:
        """ค่าปัจจุบันของทุกรายการที่กล้องตัวนี้ปรับได้จริง"""

    @abstractmethod
    def get(self, key: str):
        """ค่าปัจจุบัน หรือ None ถ้าอ่านไม่ได้"""

    @abstractmethod
    def set(self, key: str, value):
        """ตั้งค่า แล้วคืนค่าที่กล้องใช้จริง"""

    @abstractmethod
    def reset(self, start: dict) -> None:
        """กลับไปใช้ค่าจาก snapshot()"""

    def snapshot(self) -> dict:
        """ค่าก่อนที่โปรแกรมจะแก้ อ่านอย่างเดียว"""
        return {k: v for k in BY_KEY if (v := self.get(k)) is not None}

    def apply(self, settings: dict) -> None:
        for spec in SETTINGS:
            if spec.key in settings and not (spec.auto and settings.get(spec.auto)):
                self.set(spec.key, settings[spec.key])

    def show_driver_window(self) -> bool:
        return False

    def driver_window_open(self) -> bool:
        """ห้าม close() ระหว่างที่หน้าต่างนี้เปิดอยู่"""
        return False


class OpenCVCamera(CameraSource):
    has_driver_window = WINDOWS

    def __init__(self, index: int):
        self.index = index
        self._cap = None
        self._supported: list[str] | None = None
        self._written: dict = {}  # ค่าที่ตั้งไปแล้ว ตั้งซ้ำหลังเปลี่ยนความละเอียด
        self._auto_exposure: bool | None = None  # DirectShow อ่านโหมดนี้กลับไม่ได้ ต้องจำเอง

    def open(self) -> bool:
        self._cap = cv2.VideoCapture(self.index, BACKEND)
        if not self._cap.isOpened():
            return False
        self._write("size", DEFAULT_SIZE)
        return True

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def read(self):
        ok, frame = self._cap.read()
        return frame if ok else None

    # ---------- อ่านและตั้งค่า ----------
    def _write(self, key, value) -> bool:
        return all([self._cap.set(getattr(cv2, prop), v) for prop, v in opencv_calls({key: value})])

    def _read(self, key) -> float:
        return self._cap.get(getattr(cv2, BY_KEY[key].prop))

    def get(self, key):
        if key == "size":
            size = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            return size if min(size) > 0 else None
        value = self._read(key)
        if key == "fps":  # 0 = ให้กล้องเลือกเอง
            return max(0, round(value))
        if not BY_KEY[key].switch:
            return round(value)
        if value < 0:
            return self._auto_exposure if key == "auto_exposure" else None
        return value != 1 if key == "auto_exposure" and not WINDOWS else value == 1

    def set(self, key, value):
        if key in ("size", "fps"):
            return self._restart(key, value)
        if BY_KEY[key].switch:
            manual = MANUAL[key]
            if self._switch(key, value, self._read(manual)):
                self._written[key] = value
                self._written.pop(manual, None)
                if not value:
                    self._written[manual] = self.get(manual)
        elif self._write(key, value):
            self._written[key] = value
        return self.get(key)

    def _restart(self, key, value):
        """DirectShow ปิดแล้วเปิดกล้องใหม่เมื่อเปลี่ยนความละเอียดหรืออัตราภาพ บางครั้งเปิดกลับไม่ได้"""
        before = self.get("size") or DEFAULT_SIZE
        self._write(key, value)
        self._written[key] = value
        if self.get("size") is None:
            del self._written[key]
            self.close()
            if not self.open():
                return None
            self._write("size", before)
            if "fps" in self._written:
                self._write("fps", self._written["fps"])
        for prop, v in opencv_calls({k: v for k, v in self._written.items() if k not in ("size", "fps")}):
            self._cap.set(getattr(cv2, prop), v)
        return self.get(key)

    def reset(self, start):
        supported = self.settings()
        self.close()
        self._written = {}
        if not self.open():
            return
        if start.get("size"):
            self._write("size", start["size"])
        if start.get("fps"):
            self._write("fps", start["fps"])
        values = {k: start.get(k, BY_KEY[k].switch) for k in supported if k in start or BY_KEY[k].switch}
        self.apply({k: v for k, v in values.items() if k not in ("size", "fps")})
        self._written = {}

    # ---------- ตรวจว่ากล้องรับค่าใดจริง ----------
    def settings(self):
        if self._supported is None:
            self._supported = self._probe()
        return {k: v for k in self._supported if (v := self.get(k)) is not None}

    def _probe(self) -> list[str]:
        found = {"size"} if self.get("size") else set()
        if self._read("fps") >= 0:
            found.add("fps")
        for spec in SETTINGS[2:]:
            if spec.switch:
                # ไม่รู้ว่าเดิมเป็นแบบใด (ปรับแสงบน DirectShow) ให้ถือว่าอัตโนมัติ ซึ่งเป็นค่าตั้งต้นของกล้องทั่วไป
                before = self.get(spec.key) is not False
                manual = BY_KEY[MANUAL[spec.key]]
                value = self._read(manual.key)
                if self._switch(spec.key, True, value) and self.get(spec.key) is not False:
                    found.add(spec.key)
                    self._switch(spec.key, False, value)
                if self._changes(manual):
                    found.add(manual.key)
                if spec.key in found:
                    self._switch(spec.key, before, value)
            elif not spec.auto and self._changes(spec):
                found.add(spec.key)
        return [k for k in BY_KEY if k in found]

    def _switch(self, key, on, value) -> bool:
        """สลับโหมดอัตโนมัติ ตอนปิดให้ใช้ value ต่อ เพราะ OpenCV ใส่ค่าโรงงานของสมดุลสีขาวทับให้"""
        if not self._write(key, on):
            return False
        if key == "auto_exposure":
            self._auto_exposure = on
        if not on:
            self._write(MANUAL[key], value)
        return True

    def _changes(self, spec) -> bool:
        """ขยับค่าแล้วอ่านกลับ ไดรเวอร์บางตัวตอบว่าสำเร็จทั้งที่ไม่เปลี่ยน"""
        prop = getattr(cv2, spec.prop)
        value = self._cap.get(prop)
        for offset in (spec.step, -spec.step, 10 * spec.step, -10 * spec.step):
            if self._cap.set(prop, value + offset) and self._cap.get(prop) != value:
                self._cap.set(prop, value)
                return True
        return False

    # ---------- หน้าต่างของไดรเวอร์ ----------
    def show_driver_window(self):
        return WINDOWS and bool(self._cap.set(cv2.CAP_PROP_SETTINGS, 1))

    def driver_window_open(self):
        return WINDOWS and self._cap is not None and self._cap.get(cv2.CAP_PROP_SETTINGS) > 0


def open_source(info: CameraInfo) -> CameraSource:
    return OpenCVCamera(info.index)


# ---------- ค่าที่จำไว้ในเครื่องนี้ ----------
class CameraMemory:
    """กล้องล่าสุด และค่าที่ตั้งไว้ของแต่ละตัว เก็บในโปรไฟล์ของผู้ใช้ ไม่อยู่ในไฟล์งาน"""

    def __init__(self):
        self._store = QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "VisionSteps", "VisionSteps")

    def _load(self, key) -> dict:
        try:
            data = json.loads(self._store.value(key, "{}"))
        except (TypeError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def last(self) -> CameraInfo | None:
        data = self._load("camera/last")
        try:
            return CameraInfo(str(data["id"]), str(data["name"]), int(data["index"]))
        except (KeyError, TypeError, ValueError):
            return None

    def remember(self, info: CameraInfo) -> None:
        self._store.setValue("camera/last", json.dumps({"id": info.id, "name": info.name, "index": info.index}))

    def settings(self, info: CameraInfo) -> dict:
        return self._device(info, "set")

    def start(self, info: CameraInfo) -> dict:
        return self._device(info, "start")

    def _device(self, info, part) -> dict:
        data = self._load("camera/devices").get(info.id) if info.id else None
        return clean_settings(data.get(part)) if isinstance(data, dict) else {}

    def save(self, info: CameraInfo, settings: dict, start: dict) -> None:
        if info.id:
            devices = self._load("camera/devices")
            devices[info.id] = {"set": settings, "start": start}
            self._store.setValue("camera/devices", json.dumps(devices))
