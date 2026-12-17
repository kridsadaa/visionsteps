import cv2
import numpy as np

from .base import COLOR, Block, Choice, Output, StepError

NO_QR = "OpenCV ที่ติดตั้งอยู่ไม่มีตัวอ่าน QR (cv2.QRCodeDetector) ให้อัปเดต opencv-python"
NO_BARCODE = "OpenCV ที่ติดตั้งอยู่ไม่มีตัวอ่านบาร์โค้ด (cv2.barcode.BarcodeDetector) ให้อัปเดต opencv-python เป็นรุ่น 4.8 ขึ้นไป หรือเลือกอ่านเฉพาะ QR"
MAX_LINE = 80


def _has_qr():
    return hasattr(cv2, "QRCodeDetector")


def _has_barcode():
    return hasattr(getattr(cv2, "barcode", None), "BarcodeDetector")


def _line(text):
    """ข้อความจากโค้ดเชื่อถือไม่ได้ ตัดอักขระควบคุมและจำกัดความยาวก่อนขึ้นหน้าจอ"""
    text = "".join(c if c.isprintable() else " " for c in text)
    return text if len(text) <= MAX_LINE else text[: MAX_LINE - 1] + "…"


class Codes(Block):
    id = "codes"
    name = "อ่าน QR / บาร์โค้ด"
    help = "หา QR และบาร์โค้ดในภาพ แล้วอ่านข้อความออกมา"
    order = 75
    makes_objects = True
    params = (
        Choice(
            "kind",
            "ชนิดที่จะอ่าน",
            "both",
            (("both", "QR และบาร์โค้ด"), ("qr", "QR อย่างเดียว"), ("barcode", "บาร์โค้ด 1 มิติ อย่างเดียว")),
            help="เลือกอย่างเดียวจะเร็วกว่าและไม่อ่านผิดชนิด",
        ),
    )

    def out_kind(self, kinds):
        return COLOR

    def run(self, inputs, p):
        image = inputs["image"]
        if p["kind"] != "barcode" and not _has_qr():
            raise StepError(NO_QR)
        if p["kind"] != "qr" and not _has_barcode():
            raise StepError(NO_BARCODE)
        found = []  # (ชนิด, ข้อความ, มุม 4 จุด)
        if p["kind"] != "barcode":
            res = cv2.QRCodeDetector().detectAndDecodeMulti(image)
            texts, points = res[-3], res[-2]
            for t, pts in zip(texts, points if points is not None else (), strict=False):
                found.append(("QR", t, pts))
        if p["kind"] != "qr":
            res = cv2.barcode.BarcodeDetector().detectAndDecodeWithType(image)
            texts, kinds, points = res[-3:]
            for t, k, pts in zip(texts, kinds, points if points is not None else (), strict=False):
                found.append((k.replace("_", "-") or "barcode", t, pts))
        unread = len([f for f in found if not f[1]])
        rows = []
        for kind, text, pts in found:
            if not text:
                continue
            quad = np.round(pts).astype(np.int32).reshape(-1, 1, 2)
            x, y, w, h = cv2.boundingRect(quad)
            diameter = 2 * cv2.minEnclosingCircle(quad)[1]
            obj = {"x": x, "y": y, "w": w, "h": h, "area": cv2.contourArea(quad), "diameter": round(diameter, 1)}
            rows.append(({**obj, "text": text, "kind": kind}, quad))
        rows.sort(key=lambda r: (r[0]["y"], r[0]["x"]))
        out = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR) if image.ndim == 2 else image.copy()
        for i, (o, quad) in enumerate(rows, 1):
            cv2.polylines(out, [quad], True, (0, 200, 0), 2)
            cv2.putText(out, str(i), (o["x"], max(14, o["y"] - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 0), 2)
        objects = [r[0] for r in rows]
        if objects:
            note = f"อ่านได้ {len(objects)} รหัส\n" + "\n".join(
                f"{i}. {o['kind']}: {_line(o['text'])}" for i, o in enumerate(objects, 1)
            )
        else:
            note = "ไม่พบรหัสในภาพ ลองถ่ายให้ใกล้ขึ้น โฟกัสให้คมชัด เพิ่มแสง และให้รหัสเรียบ ไม่โค้งงอ และอยู่ครบทั้งรหัส"
        if unread:
            note += f"\nเจอรูปรหัสอีก {unread} จุดแต่อ่านข้อความไม่ได้ ลองถ่ายให้คมขึ้นหรือใกล้ขึ้น"
        return Output(out, objects, note=note)

    def code(self, v, p):
        n, src, out = v.n, v.inputs["image"], v.out
        copy = f"{src}.copy()" if v.kinds["image"] == COLOR else f"cv2.cvtColor({src}, cv2.COLOR_GRAY2BGR)"
        lines = []
        if p["kind"] != "barcode":
            lines += [
                'if not hasattr(cv2, "QRCodeDetector"):',
                '    raise RuntimeError("OpenCV ที่ติดตั้งอยู่ไม่มีตัวอ่าน QR ให้อัปเดต opencv-python")',
            ]
        if p["kind"] != "qr":
            lines += [
                'if not hasattr(getattr(cv2, "barcode", None), "BarcodeDetector"):',
                '    raise RuntimeError("OpenCV ที่ติดตั้งอยู่ไม่มีตัวอ่านบาร์โค้ด ให้อัปเดต opencv-python เป็นรุ่น 4.8 ขึ้นไป")',
            ]
        lines.append("found = []")
        if p["kind"] != "barcode":
            lines += [
                f"res = cv2.QRCodeDetector().detectAndDecodeMulti({src})",
                "for text, pts in zip(res[-3], res[-2] if res[-2] is not None else (), strict=False):",
                '    found.append(("QR", text, pts))',
            ]
        if p["kind"] != "qr":
            lines += [
                f"res = cv2.barcode.BarcodeDetector().detectAndDecodeWithType({src})",
                "for text, kind, pts in zip(res[-3], res[-2], res[-1] if res[-1] is not None else (), strict=False):",
                '    found.append((kind.replace("_", "-") or "barcode", text, pts))',
            ]
        lines += [
            "rows = []",
            "for kind, text, pts in found:",
            "    if not text:",
            "        continue",
            "    quad = np.round(pts).astype(np.int32).reshape(-1, 1, 2)",
            "    x, y, w, h = cv2.boundingRect(quad)",
            "    diameter = 2 * cv2.minEnclosingCircle(quad)[1]",
            '    obj = {"x": x, "y": y, "w": w, "h": h, "area": cv2.contourArea(quad), "diameter": round(diameter, 1)}',
            '    rows.append(({**obj, "text": text, "kind": kind}, quad))',
            'rows.sort(key=lambda r: (r[0]["y"], r[0]["x"]))',
            f"{out} = {copy}",
            f"objects{n} = [r[0] for r in rows]",
            "for i, (o, quad) in enumerate(rows, 1):",
            f"    cv2.polylines({out}, [quad], True, (0, 200, 0), 2)",
            f'    cv2.putText({out}, str(i), (o["x"], max(14, o["y"] - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 0), 2)',
        ]
        return lines
