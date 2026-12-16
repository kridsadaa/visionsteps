import cv2

from .base import Block, Choice, Number, Output

OPS = {"open": "MORPH_OPEN", "close": "MORPH_CLOSE", "erode": "MORPH_ERODE", "dilate": "MORPH_DILATE"}


class Morphology(Block):
    id = "morphology"
    name = "เก็บกวาดภาพ (Morphology)"
    help = "ลบจุดขาวเล็กๆ หรืออุดรูดำในวัตถุ ใช้หลังแยกวัตถุแล้ว"
    order = 60
    params = (
        Choice("op", "วิธี", "open", (("open", "Open (ลบจุดขาวเล็ก)"), ("close", "Close (อุดรูดำ)"), ("erode", "Erode (หดส่วนขาว)"), ("dilate", "Dilate (ขยายส่วนขาว)"))),
        Number("size", "ขนาด (px, เลขคี่)", 5, 1, 51, 2, odd=True),
        Number("times", "จำนวนรอบ", 1, 1, 10),
    )

    def run(self, inputs, p):
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (p["size"], p["size"]))
        return Output(cv2.morphologyEx(inputs["image"], getattr(cv2, OPS[p["op"]]), kernel, iterations=p["times"]))

    def code(self, v, p):
        return [
            f"kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, ({p['size']}, {p['size']}))",
            f"{v.out} = cv2.morphologyEx({v.inputs['image']}, cv2.{OPS[p['op']]}, kernel, iterations={p['times']})",
        ]
