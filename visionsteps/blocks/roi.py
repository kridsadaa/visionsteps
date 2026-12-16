from .base import Block, Number, Output


def to_percent(px: int, size: int) -> float:
    """ค่า % ทศนิยม 4 ตำแหน่ง ที่ size * ค่า // 100 ได้ px พอดี"""
    value = -(-px * 1_000_000 // size) / 10_000
    while size * value // 100 < px:  # เศษทศนิยมของ float
        value = round(value + 0.0001, 4)
    return int(value) if value == int(value) else value


def scaled(name: str, percent: float) -> str:
    text = f"{name} * {percent} // 100"
    return text if isinstance(percent, int) else f"int({text})"


class Roi(Block):
    id = "roi"
    name = "ตัดเฉพาะส่วน (ROI)"
    help = "เก็บเฉพาะบริเวณที่จะตรวจ ตัดพื้นหลังที่ไม่เกี่ยวออก โปรแกรมเก็บกรอบเป็น % ของภาพ จึงใช้กับภาพขนาดอื่นได้"
    order = 10
    changes_size = True
    tool = "frame"
    tool_hint = "ลากบนภาพเพื่อวาดกรอบ"
    tool_help = (
        "ลากนอกกรอบ: วาดใหม่\nลากขอบหรือมุม: ปรับขนาด\nลากในกรอบ: ย้าย\n"
        "ลูกศร: ขยับ 1 px (กด Shift ด้วย: 10 px)\nShift+ลาก: วาดใหม่ทับกรอบเดิม\nEsc: ยกเลิกการลาก\n"
        "Space+ลาก หรือลากปุ่มกลาง: เลื่อนภาพ"
    )
    action_label = "ใช้ทั้งภาพ"
    # งานรุ่น 0.1 มีแต่จำนวนเต็ม การลากบนภาพให้ค่าทศนิยม ทั้งสองแบบใช้สูตรเดียวกัน
    params = (
        Number("x", "ซ้าย (%)", 0, 0, 99.9999, fine=True, on_image=True),
        Number("y", "บน (%)", 0, 0, 99.9999, fine=True, on_image=True),
        Number("w", "กว้าง (%)", 100, 0.0001, 100, fine=True, on_image=True),
        Number("h", "สูง (%)", 100, 0.0001, 100, fine=True, on_image=True),
    )

    def clean(self, params):
        # จำนวนเต็มนอกช่วงในไฟล์งานเก่า ปัดเข้าช่วงเดิม
        params = dict(params) if isinstance(params, dict) else {}
        for key, low, high in (("x", 0, 99), ("y", 0, 99), ("w", 1, 100), ("h", 1, 100)):
            if type(params.get(key)) is int:
                params[key] = min(max(params[key], low), high)
        return super().clean(params)

    def frame(self, size, p):
        w, h = size
        x1, y1 = int(w * p["x"] // 100), int(h * p["y"] // 100)
        x2 = max(x1 + 1, min(w, x1 + int(w * p["w"] // 100)))
        y2 = max(y1 + 1, min(h, y1 + int(h * p["h"] // 100)))
        return x1, y1, x2 - x1, y2 - y1

    def set_frame(self, size, frame):
        (w, h), (x, y, fw, fh) = size, frame
        return {"x": to_percent(x, w), "y": to_percent(y, h), "w": to_percent(fw, w), "h": to_percent(fh, h)}

    def action(self, output, p):
        whole = {"x": 0, "y": 0, "w": 100, "h": 100}
        return None if p == whole else whole

    def run(self, inputs, p):
        img = inputs["image"]
        x, y, w, h = self.frame((img.shape[1], img.shape[0]), p)
        return Output(img[y : y + h, x : x + w].copy())

    def code(self, v, p):
        src = v.inputs["image"]
        return [
            f"h, w = {src}.shape[:2]",
            f"x1, y1 = {scaled('w', p['x'])}, {scaled('h', p['y'])}",
            f"x2 = max(x1 + 1, min(w, x1 + {scaled('w', p['w'])}))",
            f"y2 = max(y1 + 1, min(h, y1 + {scaled('h', p['h'])}))",
            f"{v.out} = {src}[y1:y2, x1:x2].copy()",
        ]
