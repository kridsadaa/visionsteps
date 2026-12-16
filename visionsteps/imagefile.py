"""เปิดและบันทึกภาพ รองรับชื่อไฟล์และโฟลเดอร์ภาษาไทย"""

import cv2
import numpy as np

SUFFIXES = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")
PATTERN = f"ภาพ ({' '.join('*' + s for s in SUFFIXES)})"


def read_image(path) -> np.ndarray:
    try:
        image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    except (OSError, cv2.error) as e:
        raise ValueError(f"เปิดภาพไม่ได้: {e}") from e
    if image is None:
        raise ValueError("เปิดภาพไม่ได้ ไฟล์เสียหรือไม่ใช่ภาพที่รองรับ")
    return image


def write_png(path, image) -> None:
    cv2.imencode(".png", image)[1].tofile(path)
