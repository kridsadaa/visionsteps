"""แปลงขนาดที่วัดเป็นพิกเซลให้เป็นมิลลิเมตร ด้วยมาตราส่วนเดียวทั้งภาพ"""

from .base import COLOR, MM, Block, Choice, Number, Output, Port

# ชื่อค่าที่เพิ่มให้แต่ละชิ้น: (ค่าใหม่, ค่าพิกเซลที่ใช้, ยกกำลังของมาตราส่วน)
CONVERTED = (("w_mm", "w", 1), ("h_mm", "h", 1), ("diameter_mm", "diameter", 1), ("area_mm2", "area", 2))
DIGITS = 2  # ปัดค่ามิลลิเมตรเป็นทศนิยม 2 ตำแหน่ง ทั้งในโปรแกรมและโค้ดที่ export
REFERENCE = (("diameter", "เส้นผ่านศูนย์กลาง (ชิ้นกลม)"), ("w", "ความกว้าง"), ("h", "ความสูง"))
KEEP = "ใช้ได้เมื่อระยะกล้อง ซูม และความละเอียดภาพเท่าเดิม และชิ้นงานวางราบกับพื้น ถ้าเปลี่ยนต้องตั้งค่าใหม่"


def convert(o: dict, scale) -> dict:
    """ชิ้นใหม่ที่มีค่ามิลลิเมตรเพิ่ม ไม่แก้ชิ้นเดิม เพราะขั้นก่อนหน้ายังใช้อยู่"""
    return {**o, **{key: round(o[px] * scale**power, DIGITS) for key, px, power in CONVERTED}}


def reference(objects: list[dict]) -> int:
    """ลำดับของชิ้นอ้างอิง คือชิ้นที่พื้นที่มากที่สุด ถ้าเท่ากันใช้ชิ้นที่มาก่อน"""
    return max(range(len(objects)), key=lambda i: objects[i]["area"])


class Units(Block):
    id = "units"
    name = "แปลงหน่วยเป็นมิลลิเมตร"
    help = (
        "เปลี่ยนขนาดที่วัดเป็นพิกเซลให้เป็นมิลลิเมตร วางชิ้นที่รู้ขนาดจริงในภาพ ใส่ขนาดจริง "
        "แล้วกดปุ่มตั้งค่าจากชิ้นอ้างอิง โปรแกรมใช้ชิ้นที่ใหญ่ที่สุดเป็นชิ้นอ้างอิง"
    )
    order = 75
    makes_objects = True
    action_label = "ตั้งค่าจากชิ้นอ้างอิง (ชิ้นใหญ่สุด)"
    ports = (Port("objects", "ใช้ผลวัดจาก", kind="objects"),)
    params = (
        Number("mm_per_px", "1 พิกเซลยาวกี่ มม.", 0.1, 0.0001, 1000, 0.001, fine=True,
               help="ตั้งให้เองด้วยปุ่มตั้งค่าจากชิ้นอ้างอิง หรือพิมพ์เองถ้ารู้ค่า"),
        Number("ref_mm", "ขนาดจริงของชิ้นอ้างอิง (มม.)", 10.0, 0.01, 100000.0, 0.1,
               help="วัดด้วยไม้บรรทัดหรือเวอร์เนียร์ ใช้ตอนกดปุ่มเท่านั้น"),
        Choice("ref_by", "ขนาดจริงนี้คือ", "diameter", REFERENCE),
    )

    def out_kind(self, kinds):
        return COLOR

    def objects_kind(self, kinds):
        return MM

    def run(self, inputs, p):
        scale, objects = p["mm_per_px"], inputs["objects"]
        converted = [convert(o, scale) for o in objects]
        return Output(inputs["image"].copy(), converted, note=self._note(converted, p))

    @staticmethod
    def _note(objects, p):
        scale = p["mm_per_px"]
        text = [f"1 px = {scale:.4f} มม."]
        if scale == Units.params[0].default:
            text[0] += " (ค่าเริ่มต้น ยังไม่ได้ตั้งจากชิ้นอ้างอิง)"
        if not objects:
            text.append("ยังไม่มีชิ้นให้แปลง ดูขั้นหาและวัดวัตถุว่านับได้กี่ชิ้น")
        else:
            i = reference(objects)
            o, by = objects[i], p["ref_by"]
            label = dict(REFERENCE)[by].split(" (")[0]
            text.append(f"ชิ้นที่ {i + 1} (ใหญ่สุด) กว้าง {o['w_mm']:g} มม. สูง {o['h_mm']:g} มม. เส้นผ่านศูนย์กลาง {o['diameter_mm']:g} มม.")
            text.append(f"ปุ่มจะใช้{label}ของชิ้นนี้ {o[by]:g} px ให้เท่ากับ {p['ref_mm']:g} มม.")
        text.append(KEEP)
        return "\n".join(text)

    def action(self, output, p):
        objects = output.objects
        if not objects:
            return None
        size = objects[reference(objects)][p["ref_by"]]
        if size <= 0:
            return None
        return {"mm_per_px": self.params[0].clean(p["ref_mm"] / size)}

    def code(self, v, p):
        scale = p["mm_per_px"]
        values = ", ".join(f'"{key}": round(o["{px}"] * {scale!r}' + (f" ** {power}" if power > 1 else "") + f", {DIGITS})"
                           for key, px, power in CONVERTED)
        return [
            f"{v.out} = {v.inputs['image']}.copy()",
            f"objects{v.n} = [{{**o, {values}}} for o in {v.objects}]  # 1 px = {scale} มม.",
        ]
