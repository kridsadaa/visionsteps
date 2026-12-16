import cv2
import numpy as np

from .base import COLOR, MASK, Block, Number, Output, StepError

NEED_COLOR = "ขั้นนี้ต้องใช้ภาพสี เลือก \"ภาพเข้า\" เป็นภาพต้นฉบับ"


class HsvRange(Block):
    id = "hsv_range"
    name = "แยกสี (HSV)"
    help = "สีที่อยู่ในช่วงเป็นขาว นอกช่วงเป็นดำ คลิกสีบนภาพก่อนขั้นนี้เพื่อตั้งช่วงให้ได้ สีแดงใช้ H ต่ำสุดมากกว่า H สูงสุด เช่น 170 ถึง 10"
    order = 50
    params = (
        Number("h_low", "H ต่ำสุด (เนื้อสี)", 100, 0, 179),
        Number("h_high", "H สูงสุด", 130, 0, 179),
        Number("s_low", "S ต่ำสุด (ความสด)", 80, 0, 255),
        Number("s_high", "S สูงสุด", 255, 0, 255),
        Number("v_low", "V ต่ำสุด (ความสว่าง)", 60, 0, 255),
        Number("v_high", "V สูงสุด", 255, 0, 255),
    )

    def out_kind(self, kinds):
        return MASK

    def warning(self, kinds):
        return "" if kinds["image"] == COLOR else NEED_COLOR

    def run(self, inputs, p):
        img = inputs["image"]
        if img.ndim != 3:
            raise StepError(NEED_COLOR)
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        low, high = (p["h_low"], p["s_low"], p["v_low"]), (p["h_high"], p["s_high"], p["v_high"])
        if p["h_low"] <= p["h_high"]:
            return Output(cv2.inRange(hsv, low, high))
        return Output(cv2.inRange(hsv, low, (179, high[1], high[2])) | cv2.inRange(hsv, (0, low[1], low[2]), high))

    def code(self, v, p):
        if v.kinds["image"] != COLOR:
            raise StepError(f"ขั้นที่ {v.n}: {NEED_COLOR}")
        hsv = f"hsv{v.n}"
        low, high = (p["h_low"], p["s_low"], p["v_low"]), (p["h_high"], p["s_high"], p["v_high"])
        lines = [f"{hsv} = cv2.cvtColor({v.inputs['image']}, cv2.COLOR_BGR2HSV)"]
        if p["h_low"] <= p["h_high"]:
            return lines + [f"{v.out} = cv2.inRange({hsv}, {low}, {high})"]
        return lines + [
            "# ช่วงสีคร่อม 0 (สีแดง) จึงรวมสองช่วงเข้าด้วยกัน",
            f"{v.out} = cv2.inRange({hsv}, {low}, {(179, high[1], high[2])}) | cv2.inRange({hsv}, {(0, low[1], low[2])}, {high})",
        ]

    def pick(self, image, x, y, p):
        if image.ndim != 3:
            return None
        patch = image[max(0, y - 2) : y + 3, max(0, x - 2) : x + 3]
        color = np.uint8([[np.median(patch.reshape(-1, 3), axis=0)]])
        h, s, v = (int(c) for c in cv2.cvtColor(color, cv2.COLOR_BGR2HSV)[0, 0])
        return {
            "h_low": (h - 10) % 180, "h_high": (h + 10) % 180,
            "s_low": max(0, s - 70), "s_high": 255,
            "v_low": max(0, v - 70), "v_high": 255,
        }
