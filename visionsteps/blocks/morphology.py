import cv2

from .base import MASK, Block, Choice, Number, Output

OPS = {"open": "MORPH_OPEN", "close": "MORPH_CLOSE", "erode": "MORPH_ERODE", "dilate": "MORPH_DILATE"}


class Morphology(Block):
    id = "morphology"
    name = "เก็บกวาดภาพ (Morphology)"
    help = "ลบจุดขาวเล็กๆ หรืออุดรูดำในวัตถุ ใช้หลังแยกวัตถุแล้ว ตั้งขนาดให้ใหญ่กว่าจุดหรือรูที่จะเก็บ แต่เล็กกว่าวัตถุ"
    order = 60
    params = (
        Choice("op", "วิธี", "open", (("open", "Open (ลบจุดขาวเล็ก)"), ("close", "Close (อุดรูดำ)"), ("erode", "Erode (หดส่วนขาว)"), ("dilate", "Dilate (ขยายส่วนขาว)"))),
        Number("size", "ขนาด (px, เลขคี่)", 5, 1, 51, 2, odd=True),
        Number("times", "จำนวนรอบ", 1, 1, 10),
    )

    def warning(self, kinds):
        return "" if kinds["image"] == MASK else "ควรต่อหลัง Threshold หรือแยกสี เพราะขั้นนี้ทำงานกับส่วนสีขาวและดำ"

    def run(self, inputs, p):
        img = inputs["image"]
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (p["size"], p["size"]))
        out = cv2.morphologyEx(img, getattr(cv2, OPS[p["op"]]), kernel, iterations=p["times"])
        note = ""
        if p["size"] == 1:
            note = "ขนาด 1 ไม่เปลี่ยนภาพ เพิ่มเป็น 3 ขึ้นไป"
        elif img.ndim == 2:
            before, after = cv2.countNonZero(img), cv2.countNonZero(out)
            if before and not after:
                note = "ส่วนสีขาวหายหมด ลดขนาดหรือจำนวนรอบ"
            else:
                note = f"ส่วนสีขาว {before:,} → {after:,} px"
        return Output(out, note=note)

    def code(self, v, p):
        return [
            f"kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, ({p['size']}, {p['size']}))",
            f"{v.out} = cv2.morphologyEx({v.inputs['image']}, cv2.{OPS[p['op']]}, kernel, iterations={p['times']})",
        ]
