"""ภาพตัวอย่างที่วาดขึ้นเอง ใช้ซ้ำได้โดยไม่มีปัญหาลิขสิทธิ์"""

import cv2
import numpy as np

from .engine import Pipeline


def _noise(image, sigma, seed):
    rng = np.random.default_rng(seed)
    return np.clip(image + rng.normal(0, sigma, image.shape), 0, 255).astype(np.uint8)


def washers():
    """แหวนมืดบนพื้นสว่าง 8 วง มี 1 วงเล็กกว่าเพื่อน"""
    img = np.full((600, 800, 3), 205, np.uint8)
    for i in range(8):
        center = (130 + 180 * (i % 4), 190 + 220 * (i // 4))
        r = 44 if i == 6 else 60
        cv2.circle(img, center, r, (80, 78, 75), -1, cv2.LINE_AA)
        cv2.circle(img, center, r // 2, (205, 205, 205), -1, cv2.LINE_AA)
    return _noise(img, 9, 1)


def caps():
    """ฝาขวดหลายสี"""
    img = np.full((600, 800, 3), (170, 172, 168), np.uint8)
    blue, red, yellow, green = (190, 90, 30), (40, 40, 200), (40, 200, 230), (70, 150, 50)
    for i, color in enumerate([blue, red, yellow, blue, green, blue, red, yellow, red, blue, green, yellow]):
        center = (115 + 190 * (i % 4), 115 + 185 * (i // 4))
        cv2.circle(img, center, 62, color, -1, cv2.LINE_AA)
        cv2.circle(img, center, 46, tuple(min(255, c + 25) for c in color), 3, cv2.LINE_AA)
    return _noise(img, 5, 2)


def uneven():
    """แสงไม่เท่ากัน: ค่า Threshold เดียวใช้ทั้งภาพไม่ได้"""
    light = np.tile(np.linspace(70, 240, 800), (600, 1))
    mask = np.zeros((600, 800), np.uint8)
    for i in range(15):
        x, y = 80 + 160 * (i % 5), 110 + 190 * (i // 5)
        cv2.rectangle(mask, (x - 38, y - 38), (x + 38, y + 38), 255, -1)
    img = np.where(mask > 0, light * 0.6, light)
    return _noise(cv2.merge([img] * 3), 4, 3)


SAMPLES = (("แหวน 8 วง (นับและวัดขนาด)", washers), ("ฝาขวดหลายสี (แยกสี)", caps), ("แสงไม่เท่ากัน (Adaptive)", uneven))


def example() -> Pipeline:
    """งานสำเร็จรูปสำหรับภาพแหวน: นับครบ 8 แต่มี 1 วงเล็กกว่าเกณฑ์ จึงได้ NG"""
    pipe = Pipeline()
    pipe.add("grayscale")
    pipe.add("blur")
    pipe.add("threshold", {"value": 140, "invert": True})
    pipe.add("morphology")
    pipe.add("contours")
    pipe.add("judge", {"count_min": 8, "count_max": 8, "measure": "diameter", "low": 110.0, "high": 130.0})
    return pipe
