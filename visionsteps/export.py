"""สร้างไฟล์ .py ที่ทำงานได้เองโดยไม่ต้องมี VisionSteps"""

from __future__ import annotations

from .blocks.base import Choice, Names, StepError, Switch
from .cameras import DEFAULT_SIZE, WINDOWS, CameraInfo, opencv_calls
from .engine import SOURCE, Pipeline

HEADER = '''"""สร้างจาก VisionSteps
ต้องติดตั้งก่อน: pip install opencv-python numpy
"""
import sys
from pathlib import Path

import cv2
import numpy as np

IMAGE_FILE = @IMAGE@  # ภาพที่จะตรวจ (วางไว้โฟลเดอร์เดียวกับไฟล์นี้)
USE_CAMERA = False  # True = ใช้กล้องแทนภาพ
CAMERA_INDEX = 0
SHOW_WINDOW = "google.colab" not in sys.modules  # Colab เปิดหน้าต่างไม่ได้

TITLE = "VisionSteps - press any key to close"
FOLDER = Path(__file__).parent if "__file__" in globals() else Path(".")


def process(source):
'''

FOOTER = '''

def main():
    if USE_CAMERA:
        camera = cv2.VideoCapture(CAMERA_INDEX)
        while True:
            ok, frame = camera.read()
            if not ok:
                print("อ่านภาพจากกล้องไม่ได้")
                break
            image, objects, result = process(frame)
            cv2.imshow(TITLE, image)
            if cv2.waitKey(1) >= 0 or cv2.getWindowProperty(TITLE, cv2.WND_PROP_VISIBLE) < 1:
                break
        camera.release()
        cv2.destroyAllWindows()
        return

    # ใช้ imdecode แทน imread เพราะ imread บน Windows เปิดชื่อไฟล์ภาษาไทยไม่ได้
    source = cv2.imdecode(np.fromfile(FOLDER / IMAGE_FILE, dtype=np.uint8), cv2.IMREAD_COLOR)
    image, objects, result = process(source)
    for i, o in enumerate(objects, 1):
        print(i, o)
    print("จำนวนวัตถุ:", len(objects), "| ผลตัดสิน:", result or "-")

    output = FOLDER / (Path(IMAGE_FILE).stem + "_result.png")
    cv2.imencode(".png", image)[1].tofile(output)
    print("บันทึกภาพผลที่", output)
    if SHOW_WINDOW:
        cv2.imshow(TITLE, image)
        while cv2.waitKey(50) < 0 and cv2.getWindowProperty(TITLE, cv2.WND_PROP_VISIBLE) >= 1:
            pass  # รอจนกดปุ่มใดก็ได้ หรือปิดหน้าต่าง
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
'''


def _settings(block, params) -> str:
    parts = []
    for q in block.params:
        if q.show_if and params[q.show_if[0]] not in q.show_if[1]:
            continue
        value = params[q.key]
        if isinstance(q, Choice):
            value = dict(q.options)[value]
        elif isinstance(q, Switch):
            value = "ใช่" if value else "ไม่"
        parts.append(f"{q.label} = {value}")
    return ", ".join(parts)


def _with_camera(info: CameraInfo, settings: dict) -> tuple[str, str]:
    """HEADER และ FOOTER ที่ใช้กล้องและค่าที่เลือกไว้ ภาพและส่วนอื่นเหมือนเดิม"""
    name = "".join(c if c.isprintable() else " " for c in info.name)  # ชื่อมาจากอุปกรณ์ ห้ามขึ้นบรรทัดใหม่ในโค้ด
    calls = opencv_calls({"size": DEFAULT_SIZE, **settings})
    top = [f"CAMERA_INDEX = {int(info.index)}  # {name} (หมายเลขอาจเปลี่ยนเมื่อเสียบกล้องเพิ่มหรือย้ายช่อง)", "CAMERA_SETTINGS = ["]
    top += [f"    (cv2.{prop}, {value!r})," for prop, value in calls] + ["]"]
    backend = ", cv2.CAP_DSHOW" if WINDOWS else ""
    opening = f"""        camera = cv2.VideoCapture(CAMERA_INDEX{backend})
        for setting, value in CAMERA_SETTINGS:
            camera.set(setting, value)
"""
    return (
        HEADER.replace("CAMERA_INDEX = 0\n", "\n".join(top) + "\n"),
        FOOTER.replace("        camera = cv2.VideoCapture(CAMERA_INDEX)\n", opening),
    )


def to_python(pipe: Pipeline, image: str = "input.png", camera: tuple[CameraInfo, dict] | None = None) -> str:
    header, footer = _with_camera(*camera) if camera else (HEADER, FOOTER)
    body, image_var, objects_var, result_var = [], "source.copy()", "[]", '""'
    plan = pipe.plan()
    number = {item.step.id: item.number for item in plan}

    def name(ref):
        return SOURCE if ref == SOURCE else f"img{number[ref]}"

    for item in plan:
        if item.error:
            raise StepError(f"ขั้นที่ {item.number}: {item.error}")
        block, n = item.step.block, item.number
        names = Names(n, {k: name(r) for k, r in item.refs.items()}, item.kinds)
        if "objects" in item.refs:
            names.objects = objects_var = f"objects{number[item.refs['objects']]}"
        if block.makes_result:
            result_var = f"result{n}"
        if block.makes_objects:
            objects_var = f"objects{n}"
        body.append(f"# ขั้นที่ {n} {block.name}")
        settings = _settings(block, item.step.params)
        if settings:
            body.append(f"# ค่าที่ตั้ง: {settings}")
        body += block.code(names, item.step.params) + [""]
        image_var = names.out
    body.append(f"return {image_var}, {objects_var}, {result_var}")
    return header.replace("@IMAGE@", repr(image)) + "\n".join("    " + s if s else "" for s in body) + "\n" + footer
