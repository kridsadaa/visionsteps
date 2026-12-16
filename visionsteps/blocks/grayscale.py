from .base import COLOR, GRAY, Block, Output, to_gray


class Grayscale(Block):
    id = "grayscale"
    name = "ภาพระดับเทา (Grayscale)"
    help = "เหลือค่าความสว่างค่าเดียวต่อพิกเซล 0 = ดำ 255 = ขาว"
    order = 20

    def out_kind(self, kinds):
        return GRAY if kinds["image"] == COLOR else kinds["image"]

    def run(self, inputs, p):
        return Output(to_gray(inputs["image"]))

    def code(self, v, p):
        return [f"{v.out} = {v.gray()}"]
