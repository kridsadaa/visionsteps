import cv2

from .base import MASK, Block, Choice, Histogram, Number, Output, Switch, to_gray, white_percent


class Threshold(Block):
    id = "threshold"
    name = "แยกวัตถุ (Threshold)"
    help = "ตัดภาพเป็นขาวกับดำ ขั้นต่อไปจะถือว่าส่วนสีขาวคือวัตถุ"
    order = 40
    chart = Histogram("value", "invert")
    params = (
        Choice("method", "วิธี", "fixed", (("fixed", "ตั้งค่าเอง"), ("otsu", "Otsu (หาค่าให้เอง)"), ("adaptive", "Adaptive (แสงไม่เท่ากัน)"))),
        Number("value", "ค่าตัด", 127, 0, 255, show_if=("method", ("fixed",))),
        Number("block", "ขนาดพื้นที่รอบจุด (px, เลขคี่)", 51, 3, 301, 2, odd=True, show_if=("method", ("adaptive",))),
        Number("c", "ค่าชดเชย", 5, -50, 50, show_if=("method", ("adaptive",))),
        Switch("invert", "กลับขาวดำ (วัตถุมืดกว่าพื้น)", False),
    )

    def out_kind(self, kinds):
        return MASK

    def run(self, inputs, p):
        gray = to_gray(inputs["image"])
        mode = cv2.THRESH_BINARY_INV if p["invert"] else cv2.THRESH_BINARY
        if p["method"] == "adaptive":
            return self._output(cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, mode, p["block"], p["c"]))
        if p["method"] == "otsu":
            cut, image = cv2.threshold(gray, 0, 255, mode + cv2.THRESH_OTSU)
            return self._output(image, gray, int(cut), f"Otsu เลือกค่าตัด {int(cut)}\n")
        return self._output(cv2.threshold(gray, p["value"], 255, mode)[1], gray, p["value"])

    @staticmethod
    def _output(image, gray=None, cut=None, text=""):
        white = white_percent(image)
        text += f"ส่วนสีขาว {white:.1f}% ของภาพ"
        if white in (0, 100):
            text += " ยังแยกไม่ได้ เพราะทั้งภาพเป็นสีเดียว"
        elif white > 50:
            text += " ถ้าวัตถุเป็นสีดำ ให้ติ๊ก \"กลับขาวดำ\""
        histogram = None if gray is None else cv2.calcHist([gray], [0], None, [256], [0, 256]).ravel()
        return Output(image, note=text, histogram=histogram, cut=cut)

    def code(self, v, p):
        mode = "cv2.THRESH_BINARY_INV" if p["invert"] else "cv2.THRESH_BINARY"
        if p["method"] == "adaptive":
            return [f"{v.out} = cv2.adaptiveThreshold({v.gray()}, 255, cv2.ADAPTIVE_THRESH_MEAN_C, {mode}, {p['block']}, {p['c']})"]
        if p["method"] == "otsu":
            return [f"_, {v.out} = cv2.threshold({v.gray()}, 0, 255, {mode} + cv2.THRESH_OTSU)"]
        return [f"_, {v.out} = cv2.threshold({v.gray()}, {p['value']}, 255, {mode})"]
