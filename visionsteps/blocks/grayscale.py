from .base import COLOR, GRAY, Block, Output, to_gray


class Grayscale(Block):
    id = "grayscale"
    name = "ภาพระดับเทา (Grayscale)"
    help = "เหลือค่าความสว่างค่าเดียวต่อพิกเซล 0 = ดำ 255 = ขาว ขั้นนี้ไม่มีค่าให้ปรับ"
    order = 20

    def out_kind(self, kinds):
        return GRAY if kinds["image"] == COLOR else kinds["image"]

    def run(self, inputs, p):
        img = inputs["image"]
        return Output(to_gray(img), note="" if img.ndim == 3 else "ภาพเข้าไม่มีสีอยู่แล้ว ขั้นนี้จึงไม่เปลี่ยนอะไร ลบออกได้")

    def code(self, v, p):
        return [f"{v.out} = {v.gray()}"]
