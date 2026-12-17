"""โครงของ block: 1 block = 1 ไฟล์ในโฟลเดอร์นี้

แต่ละ block ต้องมี run() ที่ประมวลผลในโปรแกรม และ code() ที่คืนโค้ดซึ่งให้ผลเหมือนกัน
tests/test_parity.py จะรันทั้งสองทางแล้วเทียบผลทุกพิกเซล
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

# ชนิดของภาพ ใช้ตรวจการต่อขั้นตอนและเลือกโค้ดที่จะส่งออก
COLOR, GRAY, MASK = "color", "gray", "mask"
# หน่วยของผลวัดในช่อง objects: px = มีแต่พิกเซล, mm = มีค่ามิลลิเมตรด้วย
PX, MM = "px", "mm"


class StepError(Exception):
    """ข้อผิดพลาดที่แสดงให้ผู้ใช้อ่านได้ตรงๆ"""


@dataclass(frozen=True)
class Number:
    key: str
    label: str
    default: float
    low: float
    high: float
    step: float = 1
    odd: bool = False
    help: str = ""
    show_if: tuple[str, tuple] | None = None  # (key, ค่าที่ทำให้แสดง)
    fine: bool = False  # ทศนิยม 4 ตำแหน่ง โดยจำนวนเต็มยังคงเป็น int
    on_image: bool = False  # ปรับด้วยเครื่องมือบนภาพ แผงปรับค่าไม่สร้างช่องให้

    @property
    def is_int(self) -> bool:
        return all(isinstance(v, int) for v in (self.default, self.low, self.high, self.step))

    def clean(self, value: Any):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return self.default
        value = min(max(value, self.low), self.high)
        if self.fine:
            value = round(value, 4)
            return int(value) if value == int(value) else value
        if not self.is_int:
            return round(float(value), 4)
        value = int(round(value))
        if self.odd and value % 2 == 0:
            value = value + 1 if value < self.high else value - 1
        return value


@dataclass(frozen=True)
class Choice:
    key: str
    label: str
    default: str
    options: tuple[tuple[str, str], ...]  # (ค่า, ข้อความ)
    help: str = ""
    show_if: tuple[str, tuple] | None = None

    def clean(self, value: Any):
        return value if value in [o[0] for o in self.options] else self.default


@dataclass(frozen=True)
class Switch:
    key: str
    label: str
    default: bool
    help: str = ""
    show_if: tuple[str, tuple] | None = None

    def clean(self, value: Any):
        return value if isinstance(value, bool) else self.default


@dataclass(frozen=True)
class Port:
    """ช่องรับข้อมูล kind: image = ภาพ, objects = รายการวัตถุที่วัดได้"""

    key: str
    label: str
    kind: str = "image"
    default: str = "prev"


@dataclass(frozen=True)
class Histogram:
    """กราฟความสว่างในแผงปรับค่า เส้นค่าตัดลากได้เมื่อช่องของ key แสดงอยู่"""

    key: str
    invert: str


@dataclass(frozen=True)
class HueBar:
    """แถบสีในแผงปรับค่า แสดงช่วง h_low ถึง v_high ที่เลือก"""


@dataclass
class Output:
    image: np.ndarray
    objects: list[dict] | None = None
    result: str | None = None
    # ใช้แสดงในโปรแกรมเท่านั้น คำนวณใน run() เพราะอยู่นอกเธรดหน้าจอ
    note: str = ""  # ขั้นนี้ได้ผลอย่างไร และควรทำอะไรต่อ
    summary: str = ""  # ข้อความสั้นบนป้ายผล ใต้ OK หรือ NG
    histogram: np.ndarray | None = None  # จำนวนพิกเซลของความสว่าง 0-255
    cut: int | None = None  # ค่าตัดที่ใช้จริง


@dataclass
class Names:
    """ชื่อตัวแปรที่ใช้ตอนสร้างโค้ด"""

    n: int
    inputs: dict[str, str]
    kinds: dict[str, str]
    objects: str = ""

    @property
    def out(self) -> str:
        return f"img{self.n}"

    def gray(self, port: str = "image") -> str:
        """นิพจน์ที่ได้ภาพช่องเดียว แปลงให้เฉพาะเมื่อต้นทางเป็นภาพสี"""
        name = self.inputs[port]
        return f"cv2.cvtColor({name}, cv2.COLOR_BGR2GRAY)" if self.kinds[port] == COLOR else name


class Block:
    id: str = ""
    name: str = ""
    help: str = ""
    order: int = 100
    params: tuple = ()
    ports: tuple[Port, ...] = (Port("image", "ภาพเข้า"),)
    makes_objects = False
    makes_result = False  # ได้ผล OK/NG ไฟล์ที่ export จะคืนผลของขั้นนี้
    changes_size = False

    # เครื่องมือบนภาพก่อนขั้นนี้ หน้าจอเป็นคนวาดและรับเมาส์ block มีแต่การคำนวณ
    # "frame" = ปรับกรอบ ใช้ frame() และ set_frame()
    # "area" = คลิกหรือลากคลุมพื้นที่ ใช้ pick() และ pick_area()
    tool: str = ""
    tool_hint: str = ""  # ข้อความสั้นเหนือภาพ
    tool_help: str = ""  # วิธีใช้เต็มในแผงปรับค่า
    chart: Histogram | HueBar | None = None
    action_label: str = ""  # ปุ่มตั้งค่าให้อัตโนมัติ ใช้ action()

    def out_kind(self, kinds: dict[str, str]) -> str:
        return kinds["image"]

    def objects_kind(self, kinds: dict[str, str]) -> str:
        """หน่วยของผลวัดที่ขั้นนี้ส่งต่อ ใช้เมื่อ makes_objects ค่าเริ่มต้นคือหน่วยเดียวกับที่รับเข้า หรือ px"""
        return kinds.get("objects", PX)

    def warning(self, kinds: dict[str, str]) -> str:
        return ""

    def run(self, inputs: dict[str, Any], p: dict) -> Output:
        raise NotImplementedError

    def code(self, v: Names, p: dict) -> list[str]:
        raise NotImplementedError

    def pick(self, image: np.ndarray, x: int, y: int, p: dict) -> dict | None:
        """ผู้ใช้คลิกบนภาพเข้า คืนค่าที่อยากเปลี่ยน หรือ None ถ้าไม่ใช้"""
        return None

    def pick_area(self, image: np.ndarray, area: tuple[int, int, int, int], p: dict) -> dict | None:
        """ผู้ใช้ลากคลุม (x, y, กว้าง, สูง) บนภาพเข้า คืนค่าแบบเดียวกับ pick()"""
        return None

    def frame(self, size: tuple[int, int], p: dict) -> tuple[int, int, int, int]:
        """กรอบ (x, y, กว้าง, สูง) เป็นพิกเซล บนภาพขนาด (กว้าง, สูง)"""
        raise NotImplementedError

    def set_frame(self, size: tuple[int, int], frame: tuple[int, int, int, int]) -> dict:
        """ค่าที่ทำให้ frame() ได้กรอบนี้พอดี"""
        raise NotImplementedError

    def action(self, output: Output, p: dict) -> dict | None:
        """ค่าที่ปุ่ม action_label จะตั้งให้ None = ตอนนี้กดไม่ได้"""
        return None

    def clean(self, params: Any) -> dict:
        params = params if isinstance(params, dict) else {}
        return {q.key: q.clean(params.get(q.key, q.default)) for q in self.params}


def white_percent(mask: np.ndarray) -> float:
    return 100 * cv2.countNonZero(mask) / mask.size


def to_gray(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
