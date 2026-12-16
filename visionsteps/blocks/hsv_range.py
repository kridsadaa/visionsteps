import cv2
import numpy as np

from .base import COLOR, MASK, Block, HueBar, Number, Output, StepError, white_percent

NEED_COLOR = "ขั้นนี้ต้องใช้ภาพสี เลือก \"ภาพเข้า\" เป็นภาพต้นฉบับ"


class HsvRange(Block):
    id = "hsv_range"
    name = "แยกสี (HSV)"
    help = "สีที่อยู่ในช่วงเป็นขาว นอกช่วงเป็นดำ สีแดงอยู่ปลายสองข้างของแถบสี จึงใช้ H ต่ำสุดมากกว่า H สูงสุด เช่น 170 ถึง 10"
    order = 50
    tool = "area"
    tool_hint = "คลิกหรือลากคลุมสีที่ต้องการ"
    tool_help = "ลากคลุมเฉพาะเนื้อสีที่ต้องการบนภาพซ้าย โปรแกรมจะตั้งช่วงทั้ง 6 ค่าให้ แล้วค่อยปรับละเอียดด้านล่าง"
    chart = HueBar()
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
            mask = cv2.inRange(hsv, low, high)
        else:
            mask = cv2.inRange(hsv, low, (179, high[1], high[2])) | cv2.inRange(hsv, (0, low[1], low[2]), high)
        crossed = [n.upper() for n in "sv" if p[f"{n}_low"] > p[f"{n}_high"]]
        if crossed:
            note = f"{crossed[0]} ต่ำสุดมากกว่าสูงสุด จึงไม่มีสีใดผ่าน"
        elif not cv2.countNonZero(mask):
            note = "ไม่มีสีในภาพที่อยู่ในช่วงนี้ คลิกสีที่ต้องการบนภาพซ้าย"
        else:
            note = f"ส่วนที่อยู่ในช่วงสี {white_percent(mask):.1f}% ของภาพ"
        return Output(mask, note=note)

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
        patch = image[max(0, y - 2) : y + 3, max(0, x - 2) : x + 3].reshape(-1, 3)
        return color_range(np.median(patch, axis=0, keepdims=True), 70)  # จุดเดียวไม่รู้ว่าสีกระจายแค่ไหน จึงเผื่อกว้าง

    def pick_area(self, image, area, p):
        if image.ndim != 3:
            return None
        x, y, w, h = area
        skip = max(1, int((w * h / 50_000) ** 0.5))  # พื้นที่ใหญ่ใช้พิกเซลบางส่วนก็พอ
        return color_range(image[y : y + h : skip, x : x + w : skip].reshape(-1, 3), 30)


def color_range(pixels: np.ndarray, margin: int) -> dict:
    """ช่วง HSV ที่คลุมพิกเซล BGR ส่วนใหญ่ ตัดปลายข้างละ 2% ที่มักเป็นขอบหรือแสงสะท้อน"""
    h, s, v = cv2.cvtColor(np.uint8([pixels]), cv2.COLOR_BGR2HSV)[0].astype(int).T

    def spread(values):
        low, high = np.percentile(values, (2, 98))
        return max(0, int(low) - margin), min(255, int(np.ceil(high)) + margin)

    v_low, v_high = spread(v)
    if np.median(v) < 40:  # ดำ: เนื้อสีและความสดเชื่อไม่ได้
        return {"h_low": 0, "h_high": 179, "s_low": 0, "s_high": 255, "v_low": 0, "v_high": v_high}
    if np.median(s) < 35:  # ขาวหรือเทา: ไม่มีเนื้อสี
        return {"h_low": 0, "h_high": 179, "s_low": 0, "s_high": spread(s)[1], "v_low": v_low, "v_high": v_high}
    # H เป็นวงกลม (179 ติดกับ 0) จึงวัดระยะจากสีกลาง สีจางมีน้ำหนักน้อย
    angle = np.deg2rad(h * 2.0)
    middle = np.rad2deg(np.arctan2((np.sin(angle) * s).sum(), (np.cos(angle) * s).sum())) / 2
    low, high = np.percentile((h - middle + 90) % 180 - 90, (2, 98))
    h_low, h_high = round(middle + min(low - 5, -10)), round(middle + max(high + 5, 10))
    if h_high - h_low >= 179:
        h_low, h_high = 0, 179
    return {
        "h_low": h_low % 180, "h_high": h_high % 180,
        "s_low": spread(s)[0], "s_high": 255, "v_low": v_low, "v_high": 255,
    }
