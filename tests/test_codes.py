"""block อ่าน QR / บาร์โค้ด ภาพทดสอบสร้างในไฟล์นี้ ไม่ใช้ภาพจริงหรือรหัสจริง"""

import cv2
import numpy as np
import pytest
from test_parity import check

from visionsteps.blocks import codes
from visionsteps.blocks.base import StepError
from visionsteps.engine import Pipeline

LEFT = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"]
G_CODE = ["0100111", "0110011", "0011011", "0100001", "0011101", "0111001", "0000101", "0010001", "0001001", "0010111"]
RIGHT = ["1110010", "1100110", "1101100", "1000010", "1011100", "1001110", "1010000", "1000100", "1001000", "1110100"]
FIRST = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"]


def ean13(digits12: str) -> tuple[np.ndarray, str]:
    """ภาพ EAN-13 สีขาวดำ ช่องบาร์กว้าง 2 พิกเซล และเลขเต็ม 13 หลัก"""
    d = [int(c) for c in digits12]
    d.append((10 - sum(v * (3 if i % 2 else 1) for i, v in enumerate(d)) % 10) % 10)
    bits = "101"
    bits += "".join((LEFT if t == "L" else G_CODE)[v] for v, t in zip(d[1:7], FIRST[d[0]], strict=True))
    bits += "01010" + "".join(RIGHT[v] for v in d[7:]) + "101"
    row = np.repeat(np.array([255 * (1 - int(b)) for b in bits], np.uint8), 2)
    row = np.pad(row, (24, 24), constant_values=255)
    image = cv2.copyMakeBorder(np.tile(row, (150, 1)), 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255)
    return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR), "".join(map(str, d))


def qr(text: str, scale: int = 4) -> np.ndarray:
    small = cv2.QRCodeEncoder.create().encode(text)
    big = cv2.resize(small, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    return cv2.cvtColor(cv2.copyMakeBorder(big, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255), cv2.COLOR_GRAY2BGR)


def two_qr(a: str, b: str) -> np.ndarray:
    left, right = qr(a), qr(b)
    return np.hstack([left, right])


def read(image, kind="both"):
    pipe = Pipeline()
    pipe.add("codes", {"kind": kind})
    return check(pipe, image)


def test_one_qr():
    last = read(qr("VS-0001"))
    assert [(o["kind"], o["text"]) for o in last.objects] == [("QR", "VS-0001")]
    o = last.objects[0]
    assert {"x", "y", "w", "h", "area", "diameter"} <= set(o)
    assert 40 <= o["x"] <= 60 and o["w"] > 50 and o["area"] > 0
    assert "1. QR: VS-0001" in last.note


def test_two_qr_sorted_left_to_right():
    last = read(two_qr("VS-0001", "VS-0002"))
    assert [o["text"] for o in last.objects] == ["VS-0001", "VS-0002"]
    assert last.objects[0]["x"] < last.objects[1]["x"]
    assert "2. QR: VS-0002" in last.note


def test_ean13():
    image, digits = ean13("590123412345")
    last = read(image, "barcode")
    assert [(o["kind"], o["text"]) for o in last.objects] == [("EAN-13", digits)]


def test_both_finds_qr_and_barcode_together():
    image, digits = ean13("400638133393")
    qr_image = qr("VS-0003")
    height = max(image.shape[0], qr_image.shape[0])
    pad = lambda im: cv2.copyMakeBorder(im, 0, height - im.shape[0], 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))  # noqa: E731
    last = read(np.hstack([pad(qr_image), pad(image)]))
    assert {o["text"] for o in last.objects} == {"VS-0003", digits}


def test_qr_only_ignores_barcode():
    image, _ = ean13("590123412345")
    assert read(image, "qr").objects == []


def test_nothing_found_says_what_to_try():
    last = read(np.full((200, 200, 3), 255, np.uint8))
    assert last.objects == []
    assert "ใกล้" in last.note and "แสง" in last.note


def test_gray_input_gives_colour_output():
    pipe = Pipeline()
    pipe.add("grayscale")
    pipe.add("codes")
    last = check(pipe, qr("VS-0004"))
    assert [o["text"] for o in last.objects] == ["VS-0004"]
    assert last.image.ndim == 3


def test_non_ascii_text_goes_to_note_not_image():
    text = "สวัสดี-ชิ้นงาน 001"
    last = read(qr(text, 6))
    assert last.objects[0]["text"] == text
    assert f"1. QR: {text}" in last.note


def test_very_long_text_is_cut_in_note_only():
    # ยาวเกิน 80 ตัวอักษรก็พอทดสอบการตัดบรรทัด QR ที่แน่นกว่านี้ OpenCV 4.10 อ่านไม่ออก
    text = "VS-" + "0123456789" * 10
    last = read(qr(text, 5))
    assert last.objects[0]["text"] == text
    line = last.note.splitlines()[1]
    assert len(line) < 120 and line.endswith("…")


def test_control_characters_cannot_break_the_note():
    assert codes._line("a\x00b\x1b[31m\nc\td") == "a b [31m c d"


def test_exported_code_never_embeds_decoded_text():
    pipe = Pipeline()
    pipe.add("codes")
    from visionsteps.export import to_python

    assert "VS-0001" not in to_python(pipe)


@pytest.mark.parametrize("kind,missing", [("qr", "_has_qr"), ("barcode", "_has_barcode"), ("both", "_has_barcode")])
def test_missing_reader_is_a_clear_error(monkeypatch, kind, missing):
    monkeypatch.setattr(codes, missing, lambda: False)
    with pytest.raises(StepError, match="OpenCV"):
        codes.Codes().run({"image": np.zeros((50, 50, 3), np.uint8)}, {"kind": kind})


def test_text_from_a_code_is_never_shown_as_html(qapp_window=None):
    """ข้อความใน QR มาจากคนอื่น ต้องแสดงเป็นตัวอักษรตรงๆ ทั้งในแผงและในตาราง"""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from visionsteps.widgets import StepInfo
    from visionsteps.window import table_columns

    QApplication.instance() or QApplication([])
    info = StepInfo()
    assert info.note.textFormat() == Qt.TextFormat.PlainText
    columns = table_columns([{"x": 1, "text": "<img src=x>", "kind": "QR"}])
    assert [c[1] for c in columns] == ["x", "ข้อความ", "ชนิด"]


def test_text_column_gets_the_free_width():
    from PySide6.QtWidgets import QApplication, QHeaderView

    from visionsteps.window import MainWindow, table_columns

    QApplication.instance() or QApplication([])
    window = MainWindow()
    try:
        window._set_columns(table_columns([{"x": 1, "y": 2, "w": 3, "h": 4, "area": 5, "diameter": 6, "text": "VS-0001", "kind": "QR"}]))
        header = window.table.horizontalHeader()
        modes = [header.sectionResizeMode(c) for c in range(header.count())]
        assert modes[6] == QHeaderView.ResizeMode.Stretch
        assert all(m == QHeaderView.ResizeMode.ResizeToContents for i, m in enumerate(modes) if i != 6)
    finally:
        window.worker.stop()
        window.deleteLater()
