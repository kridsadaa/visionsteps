from .base import Block, Number, Output


class Roi(Block):
    id = "roi"
    name = "ตัดเฉพาะส่วน (ROI)"
    help = "เก็บเฉพาะบริเวณที่จะตรวจ ตัดพื้นหลังที่ไม่เกี่ยวออก ค่าทั้งหมดเป็น % ของภาพ"
    order = 10
    changes_size = True
    params = (
        Number("x", "ซ้าย (%)", 10, 0, 99),
        Number("y", "บน (%)", 10, 0, 99),
        Number("w", "กว้าง (%)", 80, 1, 100),
        Number("h", "สูง (%)", 80, 1, 100),
    )

    def run(self, inputs, p):
        img = inputs["image"]
        h, w = img.shape[:2]
        x1, y1 = w * p["x"] // 100, h * p["y"] // 100
        x2 = max(x1 + 1, min(w, x1 + w * p["w"] // 100))
        y2 = max(y1 + 1, min(h, y1 + h * p["h"] // 100))
        return Output(img[y1:y2, x1:x2].copy())

    def code(self, v, p):
        src = v.inputs["image"]
        return [
            f"h, w = {src}.shape[:2]",
            f"x1, y1 = w * {p['x']} // 100, h * {p['y']} // 100",
            f"x2 = max(x1 + 1, min(w, x1 + w * {p['w']} // 100))",
            f"y2 = max(y1 + 1, min(h, y1 + h * {p['h']} // 100))",
            f"{v.out} = {src}[y1:y2, x1:x2].copy()",
        ]
