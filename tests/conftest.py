"""การทดสอบต้องไม่แตะกล้องจริง และไม่เขียนทับค่าที่ผู้ใช้ตั้งไว้ในเครื่อง"""

import pytest
from PySide6.QtCore import QSettings

from visionsteps import cameras


@pytest.fixture(autouse=True)
def no_real_camera(tmp_path, monkeypatch):
    def unavailable():
        raise OSError("ปิดไว้ตอนทดสอบ")

    class Refuse:
        def __init__(self, *_):
            raise AssertionError("การทดสอบพยายามเปิดกล้องจริง")

    monkeypatch.setattr(cameras, "_enumerate", unavailable)
    monkeypatch.setattr(cameras.cv2, "VideoCapture", Refuse)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "settings"))
