"""ลำดับขั้นตอน: จัดการ ประมวลผล และบันทึกเป็นไฟล์ ไม่ขึ้นกับหน้าจอ"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from .blocks import BLOCKS
from .blocks.base import COLOR, PX, Block, Output, StepError

FILE_VERSION = 1
SOURCE = "source"


@dataclass
class Step:
    id: int
    block_id: str
    params: dict
    # ชื่อช่อง -> "prev" | "auto" | "source" | id ของขั้นตอน
    # ขั้นที่ไม่มีช่องภาพ (ตัดสิน OK/NG) อาจมี "image" เพิ่ม คือภาพที่ส่งผ่านเมื่อขั้นนี้ถูกปิดหรือลบ
    inputs: dict
    enabled: bool = True
    pos: tuple[float, float] | None = None  # ตำแหน่งบนผัง None = จัดให้อัตโนมัติ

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
    objects_kind: str = PX  # หน่วยของผลวัดที่ขั้นนี้ส่งต่อ ใช้เมื่อขั้นนี้วัดวัตถุ


@dataclass
class StepResult:
    output: Output | None = None
    error: str = ""
    warning: str = ""
    ms: float = 0.0
    input_image: np.ndarray | None = None


def _pos(value) -> tuple[float, float] | None:
    """ตำแหน่งจากไฟล์ ค่าที่ไม่ใช่ตัวเลขปกติถือว่าไม่มีตำแหน่ง"""
    if isinstance(value, (list, tuple)) and len(value) == 2 and all(type(v) in (int, float) and abs(v) <= 1e6 for v in value):
        return float(value[0]), float(value[1])
    return None


@dataclass
class Pipeline:
    steps: list[Step] = field(default_factory=list)
    source_pos: tuple[float, float] | None = None

    # ---------- แก้ไขลำดับ ----------
    def add(self, block_id: str, params: dict | None = None, at: int | None = None) -> Step:
        block = BLOCKS[block_id]
        step = Step(
            max((s.id for s in self.steps), default=0) + 1,
            block_id,
            block.clean(params or {}),
            {port.key: port.default for port in block.ports},
        )
        at = len(self.steps) if at is None else at
        if at < len(self.steps):
            self._follow_order(at, SOURCE)
        self.steps.insert(at, step)
        return step

    def remove(self, index: int) -> None:
        """ลบขั้นตอน แล้วต่อขั้นที่เคยใช้ภาพของขั้นนี้เข้ากับต้นทางของขั้นนี้แทน"""
        gone, last = self.steps[index], index == len(self.steps) - 1
        before = self.wire(index, "image")
        parents = [r for r in (before, *self._parents(index)) if r != SOURCE]
        for i, step in enumerate(self.steps[index + 1:], index + 1):
            for key, ref in list(step.inputs.items()):
                port = next((p for p in step.block.ports if p.key == key), None)
                if (port and port.kind != "image") or self.wire(i, key) != gone.id:
                    continue
                if port and port.default == "auto":
                    step.inputs[key] = "auto"
                elif ref != "prev" or gone.inputs.get("image", "prev") != "prev":
                    step.inputs[key] = before
        del self.steps[index]
        self.repair()
        # ลบผลของงานแล้ว ขั้นที่อยู่ก่อนมันเป็นผลแทน ไม่ใช่กิ่งอื่นที่บังเอิญอยู่ท้ายรายการ
        if last and parents and not self.final_refusal(parents[0]):
            self.set_final(parents[0])

    def move(self, index: int, offset: int) -> int:
        new = index + offset
        if not 0 <= new < len(self.steps):
            return index
        for i in range(min(index, new), min(max(index, new) + 2, len(self.steps))):
            self._follow_order(i)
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
            if not self._has_image_port(step) and step.inputs.get("image", SOURCE) not in {SOURCE} | {s.id for s in self.steps[:i]}:
                del step.inputs["image"]

    # ---------- ต่อสาย ----------
    @staticmethod
    def _has_image_port(step: Step) -> bool:
        return any(p.key == "image" for p in step.block.ports)

    def wire(self, index: int, key: str):
        """ต้นทางที่ต่อไว้จริง นับขั้นที่ปิดด้วย คืน "source" | id | "auto" หรือ None เมื่อยังไม่มีการวัดให้ใช้"""
        step = self.steps[index]
        ref = step.inputs.get(key, "prev")
        if ref != "prev":
            return ref
        if any(p.key == key and p.kind == "objects" for p in step.block.ports):
            found = [s for s in self.steps[:index] if s.block.makes_objects]
            found = [s for s in found if s.enabled] or found
            return found[-1].id if found else None
        return self.steps[index - 1].id if index else SOURCE

    def _parents(self, index: int) -> list[int]:
        refs = (self.wire(index, p.key) for p in self.steps[index].block.ports)
        return [r for r in refs if type(r) is int]

    def _uses(self, step_id: int, target: int) -> bool:
        """step_id ใช้ผลของ target ไม่ว่าทางตรงหรือผ่านขั้นอื่น"""
        todo, seen = [step_id], set()
        while todo:
            at = todo.pop()
            if at == target:
                return True
            if at not in seen:
                seen.add(at)
                todo += self._parents(self._index(at))
        return False

    def _follow_order(self, index: int, *also) -> None:
        """สายภาพที่ต่อจากขั้นก่อนหน้าพอดี ให้ตามลำดับในรายการ การเพิ่มหรือเลื่อนจึงแทรกในสายงานเดิม"""
        step = self.steps[index]
        before = self.steps[index - 1].id if index else SOURCE
        if self._has_image_port(step) and step.inputs["image"] == before and (before != SOURCE or SOURCE in also):
            step.inputs["image"] = "prev"

    def _freeze(self) -> set:
        """แปลงสาย "prev" เป็นต้นทางจริงก่อนเปลี่ยนลำดับ

        "auto" ไม่ต้องแปลง เพราะหาภาพย้อนตามสายภาพเข้า ไม่ได้ขึ้นกับลำดับในรายการ
        """
        frozen = {}
        for i, step in enumerate(self.steps):
            keys = [p.key for p in step.block.ports]
            for key in keys:
                if step.inputs[key] == "prev" and self.wire(i, key) is not None:
                    frozen[step.id, key] = self.wire(i, key)
            if not self._has_image_port(step) and "image" not in step.inputs:
                ref = self.wire(i, keys[0]) if step.enabled else None
                frozen[step.id, "image"] = self.wire(i, "image") if ref is None else ref
        for (step_id, key), ref in frozen.items():
            self.steps[self._index(step_id)].inputs[key] = ref
        return set(frozen)

    def _thaw(self, frozen: set) -> None:
        """สายที่ยังได้ต้นทางเดิมเมื่อเขียนเป็น "prev" ให้กลับเป็น "prev" รายการจะได้เลื่อนขั้นตอนต่อได้ตามเดิม"""
        self.repair()
        for i, step in enumerate(self.steps):
            for key, ref in list(step.inputs.items()):
                if (step.id, key) in frozen:
                    del step.inputs[key]
                    if self.wire(i, key) != ref:
                        step.inputs[key] = ref
                    elif any(p.key == key for p in step.block.ports):
                        step.inputs[key] = "prev"

    def _sort(self) -> None:
        """เรียงให้ต้นทางมาก่อนเสมอ โดยคงลำดับเดิมให้มากที่สุด"""
        needs = {s.id: set(self._parents(i)) for i, s in enumerate(self.steps)}
        rest, done, ids = list(self.steps), [], {SOURCE}
        while rest:
            ready = [s for s in rest if needs[s.id] <= ids]
            # ภาพที่ส่งผ่านขั้นที่ปิดควรมาก่อนด้วย แต่ยอมได้ถ้าจะทำให้วน
            step = next((s for s in ready if s.inputs.get("image", "prev") in ids | {"prev"}), ready[0])
            rest.remove(step)
            done.append(step)
            ids.add(step.id)
        self.steps = done

    def refusal(self, step_id: int, key: str, ref) -> str:
        """เหตุผลที่ต่อสายนี้ไม่ได้ ว่าง = ต่อได้"""
        step = self.steps[self._index(step_id)]
        port = next((p for p in step.block.ports if p.key == key), None)
        if port is None:
            return "ขั้นนี้ไม่มีช่องนี้"
        if ref == "auto" and port.default == "auto":
            return ""
        origin = next((s for s in self.steps if s.id == ref), None)
        if ref != SOURCE and origin is None:
            return "ไม่พบขั้นต้นทาง"
        if port.kind == "objects" and not (origin and origin.block.makes_objects):
            return "ช่องนี้รับผลวัด ให้ต่อจากขั้น \"หาและวัดวัตถุ\" หรือขั้นที่ส่งผลวัดต่อ"
        if ref == step_id:
            return "ต่อเข้าตัวเองไม่ได้"
        if origin and self._uses(ref, step_id):
            return "ต่อไม่ได้ สายจะวนกลับมาที่ขั้นเดิม"
        return ""

    def connect(self, step_id: int, key: str, ref) -> None:
        """ต่อผลของ ref ("source" หรือ id) เข้าช่อง key และเรียงลำดับใหม่เมื่อจำเป็น"""
        reason = self.refusal(step_id, key, ref)
        if reason:
            raise StepError(reason)
        index = self._index(step_id)
        step = self.steps[index]
        late = type(ref) is int and self._index(ref) > index
        frozen = self._freeze() if late else set()
        step.inputs[key] = ref
        if not self._has_image_port(step):
            step.inputs["image"] = ref  # ปิดขั้นนี้แล้วได้ภาพจากต้นทางใหม่
        if late:
            self._sort()
            self._thaw(frozen - {(step_id, key), (step_id, "image")})

    def insert_refusal(self, block_id: str, step_id: int, key: str) -> str:
        index = self._index(step_id)
        ref = self.wire(index, key)
        block = BLOCKS[block_id]
        kind = block.ports[0].kind
        if next(p.kind for p in self.steps[index].block.ports if p.key == key) == "objects":
            if kind != "objects" or not block.makes_objects:
                return "แทรกบนสายผลวัดไม่ได้ ให้วางบนสายภาพ"
            if ref is None:
                return "ยังไม่มีขั้นหาและวัดวัตถุก่อนขั้นนี้"
            return ""  # ขั้นที่รับและส่งผลวัด เช่น แปลงหน่วย แทรกกลางสายผลวัดได้
        if ref == "auto":
            return "สายนี้ต่อให้อัตโนมัติ แทรกไม่ได้"
        if kind == "objects" and (ref == SOURCE or not self.steps[self._index(ref)].block.makes_objects):
            return "ขั้นนี้ต้องต่อจาก \"หาและวัดวัตถุ\""
        return ""

    def insert(self, block_id: str, step_id: int, key: str) -> Step:
        """แทรก block กลางสายภาพที่เข้าช่อง key ของ step_id"""
        reason = self.insert_refusal(block_id, step_id, key)
        if reason:
            raise StepError(reason)
        index = self._index(step_id)
        ref, target = self.wire(index, key), self.steps[index]
        frozen = self._freeze()
        step = self.add(block_id)
        self.steps.insert(index, self.steps.pop())
        first = step.block.ports[0].key
        step.inputs[first] = ref
        target.inputs[key] = step.id
        self._thaw(frozen | {(step.id, first), (step_id, key)})
        return step

    # ---------- คัดลอกและวาง ----------
    def pick(self, ids) -> Pipeline:
        """งานย่อยที่มีเฉพาะขั้นที่เลือก ขั้นที่ไม่ได้เลือกถูกข้ามเหมือนถูกลบ"""
        part = Pipeline.from_dict(self.to_dict())
        for step_id in [s.id for s in part.steps if s.id not in ids]:
            part.remove(part._index(step_id))
        part.source_pos = None
        for step in part.steps:
            step.pos = None
        return part

    def paste(self, part: Pipeline, at: int) -> list[int]:
        """แทรกขั้นทั้งหมดของ part ที่ลำดับ at ต้นสายต่อจากขั้นก่อนหน้า และขั้นถัดไปต่อจากขั้นสุดท้ายที่วาง คืน id ใหม่"""
        part = Pipeline.from_dict(part.to_dict())
        part._freeze()
        before = self.steps[at - 1].id if at else SOURCE
        first = max((s.id for s in self.steps), default=0) + 1
        ids = {SOURCE: before, **{s.id: first + i for i, s in enumerate(part.steps)}}
        if at < len(self.steps):
            self._follow_order(at, SOURCE)
        for i, step in enumerate(part.steps):
            step.id, step.pos = ids[step.id], None
            drawn = {p.key for p in step.block.ports if p.default == "auto"}
            # "วาดผลบนภาพต้นฉบับ" ยังหมายถึงภาพต้นฉบับ ไม่ใช่ขั้นก่อนหน้า
            step.inputs = {k: ref if k in drawn and ref == SOURCE else ids.get(ref, ref) for k, ref in step.inputs.items()}
            self.steps.insert(at + i, step)
        self._thaw({(s.id, k) for s in part.steps for k, ref in s.inputs.items() if ref not in ("auto", "prev", SOURCE) or k == "image"})
        return [s.id for s in part.steps]

    def final_refusal(self, step_id: int) -> str:
        if any(step_id in self._parents(i) for i in range(len(self.steps))):
            return "ขั้นนี้มีขั้นอื่นใช้ต่ออยู่ ผลของงานต้องเป็นปลายสาย"
        return ""

    def set_final(self, step_id: int) -> None:
        """ให้ขั้นปลายสายนี้เป็นผลของงาน คือย้ายไปท้ายรายการ"""
        reason = self.final_refusal(step_id)
        if reason:
            raise StepError(reason)
        frozen = self._freeze()
        self.steps.append(self.steps.pop(self._index(step_id)))
        self._thaw(frozen)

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
            at = self._index(ref)
            step = self.steps[at]
            if step.enabled:
                return ref
            # ขั้นที่ปิดซึ่งรับผลวัดเข้า (เช่น แปลงหน่วย) ส่งผลวัดเดิมผ่านไป เหมือนภาพที่ผ่านขั้นที่ปิด
            port = next((p for p in step.block.ports if p.kind == "objects"), None)
            return self._objects_ref(at, step.inputs[port.key]) if port else None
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
            for port in block.ports:
                if port.kind == "objects":
                    kinds[port.key] = PX if refs[port.key] is None else done[refs[port.key]].objects_kind
            objects_kind = block.objects_kind(kinds) if block.makes_objects else PX
            done[step.id] = Planned(i + 1, step, refs, kinds, block.out_kind(kinds), error, objects_kind)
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
        data = {
            "app": "VisionSteps",
            "version": FILE_VERSION,
            "steps": [
                {"id": s.id, "block": s.block_id, "enabled": s.enabled, "inputs": dict(s.inputs), "params": dict(s.params)}
                | ({"pos": list(s.pos)} if s.pos else {})
                for s in self.steps
            ],
        }
        if self.source_pos:
            data["source_pos"] = list(self.source_pos)
        return data

    @classmethod
    def from_dict(cls, data) -> Pipeline:
        if not isinstance(data, dict) or data.get("app") != "VisionSteps" or not isinstance(data.get("steps"), list):
            raise ValueError("ไฟล์นี้ไม่ใช่งานของ VisionSteps")
        version = data.get("version")
        if not isinstance(version, int) or version < 1:
            raise ValueError("ไฟล์งานไม่ระบุเวอร์ชัน")
        if version > FILE_VERSION:
            raise ValueError("ไฟล์งานนี้มาจากโปรแกรมรุ่นใหม่กว่า กรุณาอัปเดต VisionSteps")
        pipe, seen = cls(source_pos=_pos(data.get("source_pos"))), set()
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
            if "image" not in inputs and type(wires.get("image")) in (str, int):
                inputs["image"] = wires["image"]
            pipe.steps.append(Step(sid, block.id, block.clean(raw.get("params")), inputs, raw.get("enabled", True) is not False, _pos(raw.get("pos"))))
        pipe.repair()
        return pipe
