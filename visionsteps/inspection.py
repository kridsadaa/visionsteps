"""โหมดตรวจงาน: ตัดสินผลหนึ่งครั้ง นับ และเขียนบันทึก ไม่ใช้ Qt จึงทดสอบได้ตรงๆ

การเขียนไฟล์ทำในเธรดของ InspectionLog เอง หน้าจอและเธรดประมวลผลจึงไม่ต้องรอดิสก์
"""

from __future__ import annotations

import csv
import io
import json
import queue
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

JUDGE_BLOCKS = ("judge",)  # block ที่ให้ผล OK/NG
OBJECTS_IN_ROW = 200  # ค่าที่วัดในหนึ่งแถว CSV ไม่เกินเท่านี้ชิ้น เซลล์ของ Excel ยาวได้ไม่เกิน 32767 ตัวอักษร
IMAGES_WAITING = 8  # ภาพที่รอเขียนเกินเท่านี้ ภาพใหม่จะไม่ถูกเก็บ หน่วยความจำจึงไม่บวม
MIN_FREE_BYTES = 200 * 1024 * 1024  # พื้นที่ว่างน้อยกว่านี้ หยุดเก็บภาพ
HEADER = ("ลำดับ", "เวลา", "ผล", "จำนวนชิ้น", "สรุป", "ค่าที่วัด (JSON)", "ไฟล์ภาพ")
SAVE_IMAGES = (("ng", "เฉพาะ NG"), ("all", "ทุกภาพ"), ("none", "ไม่เก็บภาพ"))


def has_judge(pipe) -> bool:
    """งานที่มีขั้นตัดสิน OK/NG เปิดใช้อยู่ โหมดตรวจงานต้องมีขั้นนี้"""
    return any(s.enabled and s.block_id in JUDGE_BLOCKS for s in pipe.steps)


@dataclass
class Inspection:
    number: int  # ครั้งที่ นับจากเริ่มนับใหม่
    time: datetime
    result: str  # OK หรือ NG
    summary: str
    objects: list[dict] = field(default_factory=list)
    measured: bool = False  # มีขั้นวัดวัตถุที่ให้ผล

    @property
    def count(self) -> int | None:
        return len(self.objects) if self.measured else None


def judge(results: dict, number: int, when: datetime | None = None) -> Inspection:
    """ผลหนึ่งครั้งจากผลทุกขั้นของภาพเดียว ตรวจไม่ได้ (ขั้นใดผิดพลาดจนไม่มีผลตัดสิน) นับเป็น NG"""
    objects, measured, verdict, summary, error = [], False, None, "", ""
    for result in results.values():  # เรียงตามลำดับที่ประมวลผล ใช้ผลของขั้นท้ายสุด เหมือนป้ายผลบนหน้าจอ
        out = result.output
        if result.error and not error:
            error = result.error
        if out and out.objects is not None:
            objects, measured = list(out.objects), True
        if out and out.result:
            verdict, summary = out.result, out.summary
    if verdict not in ("OK", "NG"):
        verdict, summary = "NG", f"ตรวจไม่ได้: {error or 'ไม่มีผลตัดสิน'}"
    return Inspection(number, when or datetime.now(), verdict, summary.replace("\n", " "), objects, measured)


class Counter:
    def __init__(self):
        self.reset()

    def reset(self):
        self.total = self.ok = self.ng = 0

    def add(self, result: str) -> int:
        """นับหนึ่งครั้ง คืนลำดับของครั้งนี้"""
        self.total += 1
        if result == "OK":
            self.ok += 1
        else:
            self.ng += 1
        return self.total

    def percent_ok(self) -> str:
        return f"{self.ok * 100 / self.total:.1f}" if self.total else "-"


def _plain(value):
    """ค่าจาก NumPy เป็นค่าของ Python ค่าชนิดอื่นเป็นข้อความ"""
    if isinstance(value, np.generic):
        return value.item()
    return str(value)


def measures_json(objects: list[dict]) -> str:
    """ค่าที่วัดทุกชิ้นเป็น JSON บรรทัดเดียว อ่านทุก key ที่มี เพราะแต่ละ block ให้ค่าไม่เหมือนกัน"""
    shown = [{str(k): v for k, v in o.items()} for o in objects[:OBJECTS_IN_ROW]]
    return json.dumps(shown, ensure_ascii=False, separators=(",", ":"), default=_plain)


def _cell(text: str) -> str:
    """ข้อความที่ขึ้นต้นด้วย = + - @ Excel จะถือเป็นสูตร ใส่ ' นำหน้า"""
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def _exclusive(path: Path) -> Path:
    """ชื่อที่ยังไม่มีไฟล์ เติม _2 _3 ต่อท้าย ไม่เขียนทับไฟล์เดิม"""
    candidate, n = path, 1
    while candidate.exists():
        n += 1
        candidate = path.with_name(f"{path.stem}_{n}{path.suffix}")
    return candidate


class InspectionLog:
    """CSV หนึ่งไฟล์ต่อการนับหนึ่งรอบ และโฟลเดอร์ภาพข้างกัน เขียนในเธรดแยก

    on_event(kind, text) ถูกเรียกจากเธรดของ log: kind เป็น error (หยุดบันทึกแล้ว) หรือ images (หยุดเก็บภาพ แต่ยังเขียน CSV)
    """

    def __init__(self, folder, on_event: Callable[[str, str], None] | None = None, max_images: int = 1000, min_free: int = MIN_FREE_BYTES):
        self.folder = Path(folder)
        self.on_event = on_event or (lambda kind, text: None)
        self.max_images, self.min_free = max_images, min_free
        self.path: Path | None = None
        self.images_dir: Path | None = None
        self.rows = self.images = 0
        self.failed = ""  # ข้อความเมื่อหยุดบันทึกเพราะเขียนไม่ได้
        self.images_stopped = ""
        self._file = None
        self._queue: queue.Queue = queue.Queue()
        self._waiting_images = 0
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def open(self, when: datetime | None = None) -> Path:
        """สร้างไฟล์ CSV ใหม่ทันที เพื่อบอกได้เลยถ้าโฟลเดอร์เขียนไม่ได้ (OSError)"""
        if not self.folder.is_dir():
            raise OSError(f"ไม่พบโฟลเดอร์ {self.folder}")
        stamp = (when or datetime.now()).strftime("%Y%m%d_%H%M%S")
        path = _exclusive(self.folder / f"inspect_{stamp}.csv")
        self._file = open(path, "x", encoding="utf-8-sig", newline="")  # Excel ภาษาไทยอ่าน UTF-8 ถูกเมื่อมี BOM
        try:
            self._file.write(self._line(HEADER))
            self._file.flush()
        except OSError:
            self._file.close()
            raise
        self.path = path
        self.images_dir = path.with_name(path.stem + "_images")
        self._thread = threading.Thread(target=self._run, name="inspection-log", daemon=True)
        self._thread.start()
        return path

    def add(self, inspection: Inspection, image: np.ndarray | None = None) -> None:
        """ใส่คิวแล้วกลับทันที image = None คือไม่เก็บภาพครั้งนี้"""
        if self._thread is None or self.failed:
            return
        with self._lock:
            if image is not None and self._waiting_images >= IMAGES_WAITING:
                image = None  # ดิสก์ช้ากว่าการตรวจ เก็บเฉพาะแถว CSV
            if image is not None:
                self._waiting_images += 1
        self._queue.put((inspection, image))

    def close(self, timeout: float = 5.0) -> None:
        """เขียนที่ค้างให้เสร็จ แล้วปิดไฟล์ ดิสก์ค้างนานเกิน timeout จะปล่อยให้เธรดเขียนต่อเอง"""
        if self._thread is None:
            return
        self._queue.put(None)
        self._thread.join(timeout)
        self._thread = None

    # ---------- ในเธรดของ log ----------
    @staticmethod
    def _line(values) -> str:
        out = io.StringIO()
        csv.writer(out).writerow(values)
        return out.getvalue()

    def _run(self):
        try:
            while (item := self._queue.get()) is not None:
                if not self.failed:
                    self._write(*item)
        finally:
            try:
                self._file.close()
            except OSError:
                pass

    def _write(self, inspection: Inspection, image):
        name = ""
        if image is not None:
            with self._lock:
                self._waiting_images -= 1
            name = self._save_image(inspection, image)
        count = "" if inspection.count is None else inspection.count
        row = (
            inspection.number, inspection.time.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3], inspection.result, count,
            _cell(inspection.summary), measures_json(inspection.objects), name,
        )
        try:
            self._file.write(self._line(row))
            self._file.flush()
        except OSError as e:
            self.failed = f"บันทึกผลไม่ได้ หยุดบันทึกแล้ว: {e.strerror or e}"
            self.on_event("error", self.failed)
            return
        self.rows += 1

    def _stop_images(self, text):
        if not self.images_stopped:
            self.images_stopped = text
            self.on_event("images", text)

    def _save_image(self, inspection: Inspection, image) -> str:
        if self.images_stopped:
            return ""
        if self.images >= self.max_images:
            self._stop_images(f"เก็บภาพครบ {self.max_images} ภาพแล้ว หยุดเก็บภาพ ผลยังบันทึกใน CSV")
            return ""
        try:
            if shutil.disk_usage(self.folder).free < self.min_free:
                self._stop_images("พื้นที่ดิสก์เหลือน้อย หยุดเก็บภาพ ผลยังบันทึกใน CSV")
                return ""
            ok, data = cv2.imencode(".png", image)
            if not ok:
                return ""
            self.images_dir.mkdir(exist_ok=True)
            path = _exclusive(self.images_dir / f"{inspection.number:05d}_{inspection.result}.png")
            with open(path, "xb") as f:
                try:
                    f.write(data.tobytes())
                except OSError:
                    f.close()
                    path.unlink(missing_ok=True)  # ไม่ทิ้งไฟล์ภาพครึ่งเดียวไว้
                    raise
        except OSError as e:
            self._stop_images(f"เก็บภาพไม่ได้ หยุดเก็บภาพ: {e.strerror or e}")
            return ""
        self.images += 1
        return f"{self.images_dir.name}/{path.name}"
