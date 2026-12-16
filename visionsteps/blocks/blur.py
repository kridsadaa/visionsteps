import cv2

from .base import GRAY, MASK, Block, Choice, Number, Output


class Blur(Block):
    id = "blur"
    name = "ลดจุดรบกวน (Blur)"
    help = "ทำภาพให้นุ่มลงก่อนแยกวัตถุ ขนาดยิ่งใหญ่ยิ่งเบลอ และขอบยิ่งไม่คม"
    order = 30
    params = (
        Choice("method", "วิธี", "gaussian", (("gaussian", "Gaussian (จุดรบกวนทั่วไป)"), ("median", "Median (จุดขาวดำกระจาย)"))),
        Number("size", "ขนาด (px, เลขคี่)", 5, 1, 51, 2, odd=True),
    )

    def out_kind(self, kinds):
        return GRAY if kinds["image"] == MASK else kinds["image"]

    def run(self, inputs, p):
        k = p["size"]
        if p["method"] == "median":
            return Output(cv2.medianBlur(inputs["image"], k))
        return Output(cv2.GaussianBlur(inputs["image"], (k, k), 0))

    def code(self, v, p):
        src, k = v.inputs["image"], p["size"]
        if p["method"] == "median":
            return [f"{v.out} = cv2.medianBlur({src}, {k})"]
        return [f"{v.out} = cv2.GaussianBlur({src}, ({k}, {k}), 0)"]
