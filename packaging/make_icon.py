"""วาดไอคอนใหม่: python packaging/make_icon.py (ไฟล์ที่ได้เก็บไว้ใน repo)"""

import struct
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SIZE = 1024


def draw() -> np.ndarray:
    """กรอบภาพสีน้ำเงิน ข้างในเป็นขั้นบันไดสามขั้นและวัตถุที่ตรวจพบ"""
    img = np.zeros((SIZE, SIZE, 4), np.uint8)
    blue, white, green = (165, 99, 20, 255), (255, 255, 255, 255), (96, 200, 120, 255)
    r, lo, hi = 190, 40, SIZE - 40
    cv2.rectangle(img, (lo + r, lo), (hi - r, hi), blue, -1)
    cv2.rectangle(img, (lo, lo + r), (hi, hi - r), blue, -1)
    for x in (lo + r, hi - r):
        for y in (lo + r, hi - r):
            cv2.circle(img, (x, y), r, blue, -1)
    for i, top in enumerate((640, 500, 360)):
        cv2.rectangle(img, (190 + 220 * i, top), (370 + 220 * i, 830), white, -1)
    cv2.circle(img, (280, 400), 100, green, -1)
    return img


def main() -> None:
    img = draw()
    images = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        small = cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)
        images.append((size, cv2.imencode(".png", small)[1].tobytes()))
    offset, entries = 6 + 16 * len(images), b""
    for size, data in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    (ROOT / "packaging/icon.ico").write_bytes(struct.pack("<HHH", 0, 1, len(images)) + entries + b"".join(d for _, d in images))
    (ROOT / "visionsteps/icon.png").write_bytes(images[-1][1])


if __name__ == "__main__":
    main()
