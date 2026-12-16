import cv2

from .base import COLOR, MASK, Block, Number, Output, Port, to_gray


class Contours(Block):
    id = "contours"
    name = "หาและวัดวัตถุ (Contour)"
    help = "หาขอบนอกของส่วนสีขาวทุกชิ้น แล้ววัดขนาดเป็นพิกเซล"
    order = 70
    makes_objects = True
    tool = "area"
    tool_hint = "คลิกชิ้นงานที่ต้องการนับ"
    tool_help = "คลิกชิ้นงาน 1 ชิ้น หรือลากคลุมหลายชิ้นบนภาพซ้าย แล้วนับเฉพาะชิ้นที่พื้นที่ใกล้เคียง (±20%)"
    ports = (Port("image", "ภาพขาวดำ"), Port("draw_on", "วาดผลบนภาพ", default="auto"))
    params = (
        Number("min_area", "พื้นที่เล็กสุดที่นับ (px²)", 200, 0, 1000000, 50, help="ใช้ตัดจุดรบกวนเล็กๆ ออก"),
        Number("max_area", "พื้นที่ใหญ่สุดที่นับ (0 = ไม่จำกัด)", 0, 0, 10000000, 1000),
    )

    def out_kind(self, kinds):
        return COLOR

    def warning(self, kinds):
        return "" if kinds["image"] == MASK else "ควรต่อหลัง Threshold หรือแยกสี เพราะขั้นนี้นับทุกพิกเซลที่ไม่ดำสนิทเป็นวัตถุ"

    def run(self, inputs, p):
        found, _ = cv2.findContours(to_gray(inputs["image"]), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        base = inputs["draw_on"]
        image = cv2.cvtColor(base, cv2.COLOR_GRAY2BGR) if base.ndim == 2 else base.copy()
        objects, small, large = [], 0, 0
        for c in found:
            area = cv2.contourArea(c)
            if area < p["min_area"]:
                small += 1
                continue
            if p["max_area"] and area > p["max_area"]:
                large += 1
                continue
            x, y, w, h = cv2.boundingRect(c)
            diameter = 2 * cv2.minEnclosingCircle(c)[1]
            objects.append({"x": x, "y": y, "w": w, "h": h, "area": area, "diameter": round(diameter, 1)})
            cv2.drawContours(image, [c], -1, (0, 200, 0), 2)
        objects.sort(key=lambda o: (o["y"], o["x"]))
        for i, o in enumerate(objects, 1):
            cv2.putText(image, str(i), (o["x"], max(14, o["y"] - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 0), 2)
        note = f"นับได้ {len(objects)} ชิ้น"
        if small or large:
            note += f"\nไม่นับเพราะเล็กไป {small} ชิ้น ใหญ่ไป {large} ชิ้น"
        if not found:
            note = "ไม่มีส่วนสีขาวในภาพเข้า ปรับขั้นแยกวัตถุก่อน"
        elif p["max_area"] and p["min_area"] > p["max_area"]:
            note = "พื้นที่เล็กสุดมากกว่าใหญ่สุด จึงไม่มีชิ้นใดถูกนับ"
        return Output(image, objects, note=note)

    def pick(self, image, x, y, p):
        found, _ = cv2.findContours(to_gray(image), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        return self._limits([cv2.contourArea(c) for c in found if cv2.pointPolygonTest(c, (x, y), False) >= 0])

    def pick_area(self, image, area, p):
        left, top, width, height = area
        found, _ = cv2.findContours(to_gray(image), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        areas = []
        for c in found:
            x, y, w, h = cv2.boundingRect(c)
            if left <= x + w / 2 <= left + width and top <= y + h / 2 <= top + height:
                areas.append(cv2.contourArea(c))
        return self._limits([a for a in areas if a >= max(areas) * 0.05])  # ไม่เอาจุดรบกวนที่ติดมาในกรอบ

    @staticmethod
    def _limits(areas):
        if not areas or not max(areas):
            return None
        return {"min_area": int(min(areas) * 0.8), "max_area": int(max(areas) * 1.2) + 1}

    def code(self, v, p):
        n, base, out = v.n, v.inputs["draw_on"], v.out
        skip = f"area < {p['min_area']}"
        if p["max_area"]:
            skip += f" or area > {p['max_area']}"
        copy = f"{base}.copy()" if v.kinds["draw_on"] == COLOR else f"cv2.cvtColor({base}, cv2.COLOR_GRAY2BGR)"
        return [
            f"contours, _ = cv2.findContours({v.gray()}, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)",
            f"{out} = {copy}",
            f"objects{n} = []",
            "for c in contours:",
            "    area = cv2.contourArea(c)",
            f"    if {skip}:",
            "        continue",
            "    x, y, w, h = cv2.boundingRect(c)",
            "    diameter = 2 * cv2.minEnclosingCircle(c)[1]",
            f'    objects{n}.append({{"x": x, "y": y, "w": w, "h": h, "area": area, "diameter": round(diameter, 1)}})',
            f"    cv2.drawContours({out}, [c], -1, (0, 200, 0), 2)",
            f'objects{n}.sort(key=lambda o: (o["y"], o["x"]))',
            f"for i, o in enumerate(objects{n}, 1):",
            f'    cv2.putText({out}, str(i), (o["x"], max(14, o["y"] - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 0), 2)',
        ]
