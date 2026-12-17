import math

import cv2

from .base import COLOR, MM, Block, Choice, Number, Output, Port, StepError

MEASURES = (
    ("none", "ไม่ตรวจขนาด"), ("diameter", "เส้นผ่านศูนย์กลาง (px)"), ("w", "ความกว้าง (px)"), ("h", "ความสูง (px)"), ("area", "พื้นที่ (px²)"),
    ("diameter_mm", "เส้นผ่านศูนย์กลาง (มม.)"), ("w_mm", "ความกว้าง (มม.)"), ("h_mm", "ความสูง (มม.)"), ("area_mm2", "พื้นที่ (มม.²)"),
)
UNITS = {"diameter": "px", "w": "px", "h": "px", "area": "px²", "diameter_mm": "มม.", "w_mm": "มม.", "h_mm": "มม.", "area_mm2": "มม.²"}
IN_MM = tuple(k for k, unit in UNITS.items() if unit.startswith("มม"))
SIZED = ("measure", tuple(UNITS))
NEED_MM = "ผลวัดยังไม่มีขนาดเป็นมิลลิเมตร เพิ่มขั้น \"แปลงหน่วยเป็นมิลลิเมตร\" ต่อจากขั้นหาและวัดวัตถุ แล้วให้ขั้นนี้ใช้ผลวัดจากขั้นนั้น"


class Judge(Block):
    id = "judge"
    name = "ตัดสิน OK / NG"
    help = "OK เมื่อจำนวนอยู่ในช่วง และทุกชิ้นมีขนาดอยู่ในช่วงที่ตั้งไว้ เริ่มเร็วที่สุดโดยเปิดภาพชิ้นงานดี แล้วกดปุ่มตั้งเกณฑ์"
    order = 80
    makes_result = True
    action_label = "ตั้งเกณฑ์จากชิ้นที่วัดได้ตอนนี้"
    ports = (Port("objects", "ใช้ผลวัดจาก", kind="objects"),)
    params = (
        Number("count_min", "จำนวนน้อยสุด", 1, 0, 10000),
        Number("count_max", "จำนวนมากสุด", 10, 0, 10000),
        Choice("measure", "ตรวจขนาดด้วย", "none", MEASURES),
        Number("low", "ขนาดเล็กสุด", 0.0, 0.0, 10000000.0, 1.0, show_if=SIZED),
        Number("high", "ขนาดใหญ่สุด", 100.0, 0.0, 10000000.0, 1.0, show_if=SIZED),
    )

    def out_kind(self, kinds):
        return COLOR

    def run(self, inputs, p):
        base, objects = inputs["image"], inputs["objects"]
        if p["measure"] in IN_MM and any(p["measure"] not in o for o in objects):
            raise StepError(NEED_MM)
        bad = [] if p["measure"] == "none" else [o for o in objects if not p["low"] <= o[p["measure"]] <= p["high"]]
        result = "OK" if p["count_min"] <= len(objects) <= p["count_max"] and not bad else "NG"
        image = base.copy()
        for o in bad:
            cv2.rectangle(image, (o["x"], o["y"]), (o["x"] + o["w"], o["y"] + o["h"]), (0, 0, 255), 3)
        color = (0, 160, 0) if result == "OK" else (0, 0, 255)
        cv2.putText(image, f"{result}  count={len(objects)}", (12, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.1, color, 3)
        return Output(image, objects, result, note=self._why(objects, bad, p), summary=self._summary(len(objects), len(bad), p))

    @staticmethod
    def _summary(found, bad, p):
        """แยกจำนวนที่เสียออกจากจำนวนที่พบ ไม่ให้อ่าน NG 8 ชิ้น เป็นเสีย 8 ชิ้น"""
        low, high = p["count_min"], p["count_max"]
        lines = []
        if low > high:
            lines.append("ตั้งช่วงจำนวนผิด")
        elif not low <= found <= high:
            lines.append(f"พบ {found} ชิ้น\nต้องการ {low}" + (f" ถึง {high}" if high > low else ""))
        if bad:
            lines.append(f"เสีย {bad} จาก {found} ชิ้น")
        return "\n".join(lines) or f"{found} ชิ้น"

    @staticmethod
    def _why(objects, bad, p):
        """ตอนนี้วัดได้เท่าไร และทำไมจึงไม่ผ่าน"""
        text = [f"วัดได้ {len(objects)} ชิ้น"]
        if p["measure"] != "none" and objects:
            sizes = [o[p["measure"]] for o in objects]
            text[0] += f" ขนาด {min(sizes):g} ถึง {max(sizes):g} {UNITS[p['measure']]}"
        if p["count_min"] > p["count_max"]:
            text.append("จำนวนน้อยสุดมากกว่ามากสุด จึงเป็น NG เสมอ")
        elif not p["count_min"] <= len(objects) <= p["count_max"]:
            text.append(f"NG: จำนวนต้องอยู่ระหว่าง {p['count_min']} ถึง {p['count_max']}")
        if p["measure"] != "none" and p["low"] > p["high"]:
            text.append("ขนาดเล็กสุดมากกว่าใหญ่สุด จึงไม่มีชิ้นใดผ่าน")
        elif bad:
            text.append(f"NG: ขนาดอยู่นอกช่วง {p['low']:g} ถึง {p['high']:g} {UNITS[p['measure']]} {len(bad)} ชิ้น (กรอบแดงในภาพขวา)")
        return "\n".join(text)

    def action(self, output, p):
        objects = output.objects
        if not objects:
            return None
        values = {"count_min": len(objects), "count_max": len(objects)}
        if p["measure"] != "none":
            sizes = [o[p["measure"]] for o in objects]
            values["low"] = math.floor(min(sizes) * 9.5) / 10  # เผื่อข้างละ 5%
            values["high"] = math.ceil(max(sizes) * 10.5) / 10
        return values

    def code(self, v, p):
        if p["measure"] in IN_MM and v.kinds["objects"] != MM:
            raise StepError(f"ขั้นที่ {v.n}: {NEED_MM}")
        n, objs, out = v.n, v.objects, v.out
        bad = "[]" if p["measure"] == "none" else f'[o for o in {objs} if not {p["low"]} <= o["{p["measure"]}"] <= {p["high"]}]'
        return [
            f"bad = {bad}",
            f'result{n} = "OK" if {p["count_min"]} <= len({objs}) <= {p["count_max"]} and not bad else "NG"',
            f"{out} = {v.inputs['image']}.copy()",
            "for o in bad:",
            f'    cv2.rectangle({out}, (o["x"], o["y"]), (o["x"] + o["w"], o["y"] + o["h"]), (0, 0, 255), 3)',
            f'color = (0, 160, 0) if result{n} == "OK" else (0, 0, 255)',
            f'cv2.putText({out}, f"{{result{n}}}  count={{len({objs})}}", (12, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.1, color, 3)',
        ]
