"""ลำดับขั้นตอน: จัดการ ประมวลผล และบันทึกเป็นไฟล์ ไม่ขึ้นกับหน้าจอ"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from .blocks import BLOCKS
from .blocks.base import COLOR, Block, Output, StepError

FILE_VERSION = 1
SOURCE = "source"


@dataclass
class Step:
    id: int
    block_id: str
    params: dict
    inputs: dict  # ชื่อช่อง -> "prev" | "auto" | "source" | id ของขั้นตอน
    enabled: bool = True

    @property
    def block(self) -> Block:
        return BLOCKS[self.block_id]


@dataclass
class Planned:
    """ขั้นตอนที่หาต้นทางครบแล้ว"""

    number: int  # ลำดับที่เห็นบนจอ เริ่มจาก 1
    step: Step
    refs: dict  # ชื่อช่อง -> "source" | id
    kinds: dict
    out_kind: str = COLOR
    error: str = ""


@dataclass
class StepResult:
    output: Output | None = None
    error: str = ""
    warning: str = ""
    ms: float = 0.0
    input_image: np.ndarray | None = None


@dataclass
class Pipeline:
    steps: list[Step] = field(default_factory=list)

    # ---------- แก้ไขลำดับ ----------
    def add(self, block_id: str, params: dict | None = None, at: int | None = None) -> Step:
        block = BLOCKS[block_id]
        step = Step(
            max((s.id for s in self.steps), default=0) + 1,
            block_id,
            block.clean(params or {}),
            {port.key: port.default for port in block.ports},
        )
        self.steps.insert(len(self.steps) if at is None else at, step)
        return step

    def remove(self, index: int) -> None:
        del self.steps[index]
        self.repair()

    def move(self, index: int, offset: int) -> int:
        new = index + offset
        if not 0 <= new < len(self.steps):
            return index
        self.steps.insert(new, self.steps.pop(index))
        self.repair()
        return new

    def choices(self, index: int, port) -> list[Step]:
        """ขั้นตอนก่อนหน้าที่ต่อเข้าช่องนี้ได้"""
        return [s for s in self.steps[:index] if port.kind == "image" or s.block.makes_objects]

    def repair(self) -> None:
        """ต้นทางที่ถูกลบหรือย้ายไปอยู่ข้างหลัง กลับไปใช้ค่าเริ่มต้น"""
        for i, step in enumerate(self.steps):
            for port in step.block.ports:
                allowed = {"prev", port.default} | {s.id for s in self.choices(i, port)}
                if port.kind == "image":
                    allowed.add(SOURCE)
                if step.inputs.get(port.key) not in allowed:
                    step.inputs[port.key] = port.default

    # ---------- หาต้นทาง ----------
    def _index(self, step_id: int) -> int:
        return next(i for i, s in enumerate(self.steps) if s.id == step_id)

    def _image_ref(self, index: int, ref):
        """ข้ามขั้นตอนที่ปิดไว้ โดยใช้ภาพก่อนขั้นตอนนั้นแทน"""
        while ref != SOURCE:
            if ref == "prev":
                index -= 1
                if index < 0:
                    return SOURCE
            else:
                index = self._index(ref)
            step = self.steps[index]
            if step.enabled:
                return step.id
            ref = step.inputs.get("image", "prev")
        return SOURCE

    def _objects_ref(self, index: int, ref):
        if ref != "prev":
            return ref if self.steps[self._index(ref)].enabled else None
        for step in reversed(self.steps[:index]):
            if step.enabled and step.block.makes_objects:
                return step.id
        return None

    def plan(self) -> list[Planned]:
        done: dict[int, Planned] = {}
        for i, step in enumerate(self.steps):
            if not step.enabled:
                continue
            block, refs, error = step.block, {}, ""
            for port in block.ports:
                ref = step.inputs[port.key]
                if port.kind == "objects":
                    refs[port.key] = refs["image"] = self._objects_ref(i, ref)
                    if refs[port.key] is None:
                        error = "ต้องมีขั้น \"หาและวัดวัตถุ\" ที่เปิดใช้อยู่ก่อนขั้นนี้"
                elif ref == "auto":
                    # ย้อนหาภาพสีล่าสุดที่ขนาดยังเท่ากับภาพเข้า
                    at = refs["image"]
                    while at != SOURCE and done[at].out_kind != COLOR and not done[at].step.block.changes_size:
                        at = done[at].refs["image"]
                    refs[port.key] = at
                else:
                    refs[port.key] = self._image_ref(i, ref)
            kinds = {k: COLOR if r in (SOURCE, None) else done[r].out_kind for k, r in refs.items()}
            done[step.id] = Planned(i + 1, step, refs, kinds, block.out_kind(kinds), error)
        return list(done.values())

    # ---------- ประมวลผล ----------
    def run(self, source: np.ndarray) -> dict[int, StepResult]:
        results: dict[int, StepResult] = {}
        for item in self.plan():
            block, result = item.step.block, StepResult()
            results[item.step.id] = result
            if item.error:
                result.error = item.error
                continue
            result.warning = block.warning(item.kinds)
            inputs = {}
            for key, ref in item.refs.items():
                out = Output(source) if ref == SOURCE else results[ref].output
                if out is None:
                    result.error = "ขั้นตอนก่อนหน้ายังมีปัญหา"
                    break
                inputs[key] = out.objects if key == "objects" else out.image
            if result.error:
                continue
            result.input_image = inputs["image"]
            if "draw_on" in inputs and inputs["draw_on"].shape[:2] != inputs["image"].shape[:2]:
                result.error = "ภาพที่เลือกใน \"วาดผลบนภาพ\" ขนาดไม่เท่ากับภาพขาวดำ"
                continue
            start = time.perf_counter()
            try:
                result.output = block.run(inputs, item.step.params)
            except StepError as e:
                result.error = str(e)
            except Exception as e:  # ไม่ให้ขั้นตอนเดียวทำโปรแกรมปิด
                result.error = f"ประมวลผลไม่ได้: {e}"
            result.ms = (time.perf_counter() - start) * 1000
        return results

    # ---------- ไฟล์งาน ----------
    def to_dict(self) -> dict:
        return {
            "app": "VisionSteps",
            "version": FILE_VERSION,
            "steps": [
                {"id": s.id, "block": s.block_id, "enabled": s.enabled, "inputs": dict(s.inputs), "params": dict(s.params)}
                for s in self.steps
            ],
        }

    @classmethod
    def from_dict(cls, data) -> Pipeline:
        if not isinstance(data, dict) or data.get("app") != "VisionSteps" or not isinstance(data.get("steps"), list):
            raise ValueError("ไฟล์นี้ไม่ใช่งานของ VisionSteps")
        version = data.get("version")
        if not isinstance(version, int) or version < 1:
            raise ValueError("ไฟล์งานไม่ระบุเวอร์ชัน")
        if version > FILE_VERSION:
            raise ValueError("ไฟล์งานนี้มาจากโปรแกรมรุ่นใหม่กว่า กรุณาอัปเดต VisionSteps")
        pipe, seen = cls(), set()
        for raw in data["steps"]:
            if not isinstance(raw, dict):
                raise ValueError("ไฟล์งานเสียหาย")
            block = BLOCKS.get(str(raw.get("block")))
            if block is None:
                raise ValueError(f"โปรแกรมรุ่นนี้ไม่มี block ชื่อ {raw.get('block')}")
            sid = raw.get("id")
            if type(sid) is not int or sid < 1 or sid in seen:
                raise ValueError("ไฟล์งานเสียหาย: เลขขั้นตอนไม่ถูกต้อง")
            seen.add(sid)
            wires = raw.get("inputs") if isinstance(raw.get("inputs"), dict) else {}
            inputs = {}
            for port in block.ports:
                ref = wires.get(port.key, port.default)
                inputs[port.key] = ref if type(ref) in (str, int) else port.default
            pipe.steps.append(Step(sid, block.id, block.clean(raw.get("params")), inputs, raw.get("enabled", True) is not False))
        pipe.repair()
        return pipe
