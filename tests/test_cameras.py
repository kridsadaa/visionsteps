"""กล้องจำลองเลียนแบบ DirectShow ของ OpenCV ไม่มีการเปิดกล้องจริง"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json
import threading
import time

import cv2
import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from visionsteps import cameras, samples, worker
from visionsteps.cameras import CameraInfo, OpenCVCamera, find_camera, list_cameras
from visionsteps.engine import Pipeline
from visionsteps.export import to_python
from visionsteps.window import MainWindow

AUTO = {cv2.CAP_PROP_AUTO_EXPOSURE: cv2.CAP_PROP_EXPOSURE, cv2.CAP_PROP_AUTO_WB: cv2.CAP_PROP_WB_TEMPERATURE, cv2.CAP_PROP_AUTOFOCUS: cv2.CAP_PROP_FOCUS}
FULL = {  # prop: (ต่ำสุด, สูงสุด, ค่าโรงงาน)
    cv2.CAP_PROP_EXPOSURE: (-11, -2, -6), cv2.CAP_PROP_GAIN: (0, 100, 10), cv2.CAP_PROP_WB_TEMPERATURE: (2800, 6500, 4600),
    cv2.CAP_PROP_FOCUS: (0, 250, 0), cv2.CAP_PROP_BRIGHTNESS: (0, 255, 128), cv2.CAP_PROP_CONTRAST: (0, 255, 128),
}


class Device:
    """ตัวกล้อง จำค่าไว้แม้โปรแกรมปิดกล้องไปแล้ว"""

    def __init__(self, path, name, shade, ranges=FULL, autos=tuple(AUTO), sizes=((640, 480), (1280, 720), (1920, 1080))):
        self.path, self.name, self.shade, self.ranges, self.autos, self.sizes = path, name, shade, ranges, autos, sizes
        self.values = {p: r[2] for p, r in ranges.items()}
        self.auto = dict.fromkeys(autos, True)
        self.plugged, self.window, self.ignores, self.broken_size = True, 0, (), None


class Rig:
    """ช่อง USB ของเครื่อง ลำดับในรายการคือหมายเลขของ OpenCV"""

    def __init__(self):
        self.devices, self.log, self.threads, self.open_now, self.delay = [], [], set(), 0, 0

    def enumerate(self):
        time.sleep(self.delay)
        return [(i, d.name, d.path) for i, d in enumerate(d for d in self.devices if d.plugged)]

    def capture(self, index, backend=None):
        self.threads.add(threading.get_ident())
        assert backend == cameras.BACKEND
        found = [d for d in self.devices if d.plugged]
        return Capture(self, found[index] if index < len(found) else None)


class Capture:
    def __init__(self, rig, device):
        self.rig, self.device, self.size, self.want, self.fps = rig, device, (640, 480), {}, 0
        rig.open_now += device is not None

    def isOpened(self):
        return self.device is not None

    def release(self):
        assert not (self.device and self.device.window), "ห้ามปิดกล้องขณะหน้าต่างไดรเวอร์เปิดอยู่"
        self.rig.open_now -= self.device is not None
        self.device = None

    def read(self):
        self.rig.threads.add(threading.get_ident())
        time.sleep(0.003)
        if not self.device or not self.device.plugged or self.size is None:
            return False, None
        return True, np.full((self.size[1], self.size[0], 3), self.device.shade, np.uint8)

    def get(self, prop):
        d = self.device
        if prop in (cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT):
            return (self.size or (0, 0))[prop == cv2.CAP_PROP_FRAME_HEIGHT] if d else 0
        if prop == cv2.CAP_PROP_FPS:
            return self.fps
        if prop == cv2.CAP_PROP_SETTINGS:
            return d.window if d else 0
        if d is None or prop == cv2.CAP_PROP_AUTO_EXPOSURE:  # DirectShow อ่านกลับไม่ได้
            return -1
        if prop in AUTO:
            return -1 if prop not in d.autos else 1 if d.auto[prop] else 2 if prop == cv2.CAP_PROP_AUTOFOCUS else 0
        return d.values.get(prop, -1)

    def set(self, prop, value):
        d = self.device
        self.rig.threads.add(threading.get_ident())
        self.rig.log.append((prop, value))
        if d is None or not d.plugged:
            return False
        if prop in (cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT):  # มีผลเมื่อได้ครบทั้งคู่
            self.want[prop] = value
            if len(self.want) == 2:
                wanted = (self.want[cv2.CAP_PROP_FRAME_WIDTH], self.want[cv2.CAP_PROP_FRAME_HEIGHT])
                self.want = {}
                self.size = None if wanted == d.broken_size else min(d.sizes, key=lambda s: abs(s[0] - wanted[0]) + abs(s[1] - wanted[1]))
                return self.size is not None
            return True
        if prop == cv2.CAP_PROP_FPS:
            self.fps = value
            return True
        if prop == cv2.CAP_PROP_SETTINGS:
            d.window = 1
            return True
        if prop in AUTO:
            if prop not in d.autos:
                return False
            d.auto[prop] = value == 1
            if value == 1 or prop == cv2.CAP_PROP_AUTO_WB:
                d.values[AUTO[prop]] = d.ranges[AUTO[prop]][2]
            return True
        if prop in d.ignores:
            return True
        if prop not in d.ranges or not d.ranges[prop][0] <= value <= d.ranges[prop][1]:
            return False
        d.values[prop] = value
        for auto, manual in AUTO.items():
            if manual == prop and auto in d.autos:
                d.auto[auto] = False
        return True


@pytest.fixture
def rig(no_real_camera, monkeypatch):
    rig = Rig()
    monkeypatch.setattr(cameras, "WINDOWS", True)
    monkeypatch.setattr(cameras, "_enumerate", rig.enumerate)
    monkeypatch.setattr(cameras.cv2, "VideoCapture", rig.capture)
    monkeypatch.setattr(worker, "NO_FRAME_SECONDS", 0.1)
    monkeypatch.setattr(worker, "FIRST_FRAME_SECONDS", 0.3)
    monkeypatch.setattr(worker, "RETRY_SECONDS", 0.05)
    return rig


def two(rig):
    rig.devices = [Device("usb#a", "Webcam A", 10), Device("usb#b", "Webcam B", 200)]
    return rig.devices


def opened(rig, device):
    rig.devices = [device]
    source = OpenCVCamera(0)
    assert source.open()
    return source


# ---------- รายชื่อ ----------
def test_listing(rig):
    two(rig)
    assert list_cameras() == [CameraInfo("usb#a", "Webcam A", 0), CameraInfo("usb#b", "Webcam B", 1)]
    rig.devices = []
    assert list_cameras() == [] and find_camera(None) is None


def test_duplicate_names_keep_their_number(rig):
    rig.devices = [Device("usb#2", "HD  Webcam", 1), Device("usb#1", "HD Webcam", 2), Device("", "OBS", 3), Device("", "OBS", 4), Device("usb#9", "", 5)]
    names = {c.id: c.name for c in list_cameras()}
    assert names == {"usb#1": "HD Webcam (1)", "usb#2": "HD Webcam (2)", "name:OBS": "OBS (1)", "name:OBS#2": "OBS (2)", "usb#9": "กล้องหมายเลข 4"}
    rig.devices.reverse()
    again = {c.id: c.name for c in list_cameras()}
    assert (again["usb#1"], again["usb#2"]) == ("HD Webcam (1)", "HD Webcam (2)")


def test_falls_back_to_numbers(no_real_camera):
    found = list_cameras()
    assert [(c.id, c.index) for c in found] == [("", 0), ("", 1), ("", 2), ("", 3)]
    known = CameraInfo("usb#a", "Webcam A", 2)
    assert find_camera(known) == known, "อ่านรายชื่อไม่ได้ ต้องยังลองหมายเลขเดิม"


def test_missing_package_is_not_fatal(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setitem(__import__("sys").modules, "cv2_enumerate_cameras", None)
    assert list_cameras()[0].name == "กล้องหมายเลข 0"


# ---------- ค่าที่ปรับได้ ----------
def test_only_supported_settings_and_nothing_changes(rig):
    device = Device("x", "x", 1)
    device.auto[cv2.CAP_PROP_AUTO_WB] = False
    device.values.update({cv2.CAP_PROP_WB_TEMPERATURE: 3000, cv2.CAP_PROP_GAIN: 100})
    before = dict(device.values), dict(device.auto)
    source = opened(rig, device)
    assert source.snapshot()["white_balance"] == 3000
    assert list(source.settings()) == list(cameras.BY_KEY)
    assert (device.values, device.auto) == before
    assert source.get("auto_wb") is False and source.get("auto_exposure") is True

    simple = Device("y", "y", 1, {cv2.CAP_PROP_BRIGHTNESS: (0, 10, 5), cv2.CAP_PROP_EXPOSURE: (-9, 0, -1)}, ())
    assert list(opened(rig, simple).settings()) == ["size", "fps", "exposure", "brightness"], "ค่า -1 ของ exposure ใช้ได้จริง ไม่ใช่อ่านไม่ได้"


def test_driver_that_only_says_yes(rig):
    device = Device("x", "x", 1)
    device.ignores = (cv2.CAP_PROP_GAIN,)
    assert "gain" not in opened(rig, device).settings()


def test_actual_value_is_returned(rig):
    device = Device("x", "x", 1)
    source = opened(rig, device)
    assert source.set("brightness", 200) == 200
    assert source.set("brightness", 999) == 200
    assert source.set("size", (3840, 2160)) == (1920, 1080)
    assert source.set("auto_exposure", False) is False and source.set("exposure", -8) == -8
    device.values[cv2.CAP_PROP_EXPOSURE], device.auto[cv2.CAP_PROP_AUTO_EXPOSURE] = -6, True  # กล้องลืมค่าตอนเปิดใหม่
    source.set("size", (640, 480))
    assert (device.values[cv2.CAP_PROP_EXPOSURE], device.auto[cv2.CAP_PROP_AUTO_EXPOSURE]) == (-8, False)


def test_size_that_breaks_the_camera_is_undone(rig):
    device = Device("x", "x", 1)
    device.broken_size = (1920, 1080)
    source = opened(rig, device)
    source.set("fps", 15)
    assert source.set("size", (1920, 1080)) == (1280, 720)
    assert source.read() is not None and source.get("fps") == 15 and rig.open_now == 1


def test_stored_values_are_checked():
    good = {"size": (640, 480), "auto_wb": False, "gain": 5}
    bad = {"nope": 1, "fps": "30", "focus": True, "autofocus": 1, "brightness": float("nan"), "contrast": [1, 2], "exposure": None}
    assert cameras.clean_settings(json.loads(json.dumps({**good, **bad}))) == good
    assert cameras.clean_settings(["x"]) == cameras.clean_settings({"size": [0, 5]}) == {}


# ---------- ในโปรแกรม ----------
def wait(condition, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError("หมดเวลารอ")


@pytest.fixture
def make(rig, monkeypatch):
    app = QApplication.instance() or QApplication([])
    errors, windows = [], []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: errors.append(a[-1]))

    def build():
        w = MainWindow()
        w.errors = errors
        w.show()
        windows.append(w)
        return w

    yield build
    for d in rig.devices:
        d.window = 0
    for w in windows:
        w.camera_driver_window = False
        w._saved = w._snapshot()
        w.close()
        assert w.worker.isFinished()
    app.processEvents()
    assert rig.open_now == 0 and threading.get_ident() not in rig.threads, "ต้องใช้กล้องนอกเธรดหน้าจอเท่านั้น"


def menu(w):
    w.camera_menu.aboutToShow.emit()
    wait(lambda: w.cameras is not None and not w.lister._thread.is_alive())
    QApplication.processEvents()
    return {a.text(): a for a in w.camera_group.actions()}


def shade(w):
    return w.source[0, 0, 0]


def live(w, name=None):
    menu(w)[name].trigger() if name else w.camera.setChecked(True)
    wait(lambda: w.camera_panel._live and w.source.shape[:2] != (600, 800))


def panel(w, *keys):
    w._show_camera_panel()
    wait(lambda: set(keys) <= set(w.camera_panel._editors) and w.camera_panel._editors)
    return w.camera_panel


def test_choose_and_switch_by_name(rig, make):
    two(rig)
    w = make()
    live(w, "Webcam B")
    assert shade(w) == 200 and "Webcam B" in w.camera.text() and w.source.shape == (720, 1280, 3)
    actions = menu(w)
    assert actions["Webcam B"].isChecked() and not actions["Webcam A"].isChecked()
    actions["Webcam A"].trigger()
    wait(lambda: shade(w) == 10 and w.camera_panel._live)
    assert "Webcam A" in w.camera.text() and rig.open_now == 1
    assert not w.errors


def test_first_camera_is_used_when_none_chosen(rig, make):
    two(rig)
    w = make()
    live(w)
    assert shade(w) == 10 and w.camera_info.id == "usb#a"


def test_no_camera(rig, make):
    w = make()
    (text, action), = menu(w).items()
    assert "ไม่พบกล้อง" in text and not action.isEnabled()
    w.camera.setChecked(True)
    wait(lambda: w.errors)
    assert "ไม่พบกล้อง" in w.errors[0] and not w.camera.isChecked()
    np.testing.assert_array_equal(w.source, samples.washers())


def test_slow_listing_does_not_freeze(rig, make):
    two(rig)
    rig.delay = 0.5
    w = make()
    start = time.monotonic()
    w.camera_menu.aboutToShow.emit()
    w.camera_menu.aboutToShow.emit()
    assert time.monotonic() - start < 0.25
    assert "กำลังค้นหา" in w.camera_group.actions()[0].text()
    wait(lambda: len(w.camera_group.actions()) == 2)


def test_unplug_and_reconnect_by_id(rig, make):
    a, b = two(rig)
    w = make()
    live(w, "Webcam B")
    panel(w, "brightness")._editors["brightness"].setValue(222)
    wait(lambda: w.camera_saved.get("brightness") == 222)
    b.plugged = False
    wait(lambda: "หลุด" in w.camera.text())
    assert w.camera.isChecked() and not w.errors and shade(w) == 200, "ภาพสุดท้ายต้องยังอยู่"
    assert rig.open_now == 0
    w.add_step("grayscale")
    wait(lambda: w.after.image is not None and w.after.image.ndim == 2)
    b.values[cv2.CAP_PROP_BRIGHTNESS] = 128  # ไฟดับ กล้องลืมค่า
    b.shade, b.plugged = 201, True
    rig.devices.insert(0, rig.devices.pop())  # ได้หมายเลขใหม่
    wait(lambda: shade(w) == 201 and w.camera_panel._live)
    assert w.camera_info.index == 0 and b.values[cv2.CAP_PROP_BRIGHTNESS] == 222 and "หลุด" not in w.camera.text()
    b.plugged = False
    wait(lambda: "หลุด" in w.camera.text())
    w.camera.setChecked(False)
    wait(lambda: w.worker._camera is None)
    assert a.plugged and not w.errors


def test_camera_used_by_another_program(rig, make):
    a, _ = two(rig)
    a.broken_size = cameras.DEFAULT_SIZE  # เปิดได้แต่ไม่มีภาพ
    w = make()
    w.camera.setChecked(True)
    wait(lambda: w.errors)
    assert "Webcam A" in w.errors[0] and not w.camera.isChecked()


def test_panel_shows_what_the_camera_accepts(rig, make):
    ranges = {cv2.CAP_PROP_BRIGHTNESS: (0, 100, 50), cv2.CAP_PROP_EXPOSURE: (-9, -1, -5)}
    rig.devices = [Device("x", "เล็ก", 7, ranges, (cv2.CAP_PROP_AUTO_EXPOSURE,))]
    w = make()
    p = w.camera_panel
    w._show_camera_panel()
    assert p.open_button.isVisible() and not p._editors
    p.open_button.click()
    wait(lambda: p._editors)
    assert list(p._editors) == ["size", "fps", "auto_exposure", "exposure", "brightness"]
    assert "Focus" in p.missing.text() and not p._editors["exposure"].isEnabled()
    p._editors["auto_exposure"].setChecked(False)
    wait(lambda: p._editors["exposure"].isEnabled())
    p._editors["exposure"].setValue(-3)
    wait(lambda: w.camera_saved == {"auto_exposure": False, "exposure": -3})
    p._editors["brightness"].setValue(300)
    wait(lambda: "ไม่รับ 300" in p.note.text())
    assert p._editors["brightness"].value() == 50 and p.note.isVisible()
    p._editors["size"].setCurrentIndex(8)
    p._editors["size"].activated.emit(8)
    wait(lambda: w.source.shape == (1080, 1920, 3) and "3840 × 2160" in p.note.text())
    assert p._editors["size"].currentText() == "1920 × 1080"
    p._editors["auto_exposure"].setChecked(True)
    wait(lambda: w.camera_saved.get("auto_exposure") is True)
    assert "exposure" not in w.camera_saved
    p.reset_button.click()
    wait(lambda: w.camera_saved == {} and w.source.shape == (720, 1280, 3))
    assert rig.devices[0].values[cv2.CAP_PROP_BRIGHTNESS] == 50


def test_settings_and_camera_are_remembered(rig, make):
    a, b = two(rig)
    b.values[cv2.CAP_PROP_GAIN] = 33
    w = make()
    live(w, "Webcam B")
    panel(w, "gain")._editors["gain"].setValue(77)
    wait(lambda: w.camera_saved.get("gain") == 77)
    w._saved = w._snapshot()
    w.close()

    again = make()
    assert "Webcam B" in again.camera.text()
    b.values[cv2.CAP_PROP_GAIN] = 5
    live(again)
    assert b.values[cv2.CAP_PROP_GAIN] == 77 and a.values[cv2.CAP_PROP_GAIN] == 10
    panel(again, "gain").reset_button.click()
    wait(lambda: again.camera_saved == {})
    assert b.values[cv2.CAP_PROP_GAIN] == 33, "ต้องกลับไปค่าก่อนที่โปรแกรมแก้ครั้งแรก ไม่ใช่ค่าที่ตั้งไว้รอบก่อน"


def test_fast_edits_keep_only_the_last(rig, make):
    two(rig)
    w = make()
    live(w)
    editor = panel(w, "brightness")._editors["brightness"]
    for v in range(130, 180):
        editor.setValue(v)
    wait(lambda: w.camera_saved.get("brightness") == 179)
    QApplication.processEvents()
    assert editor.value() == 179


def test_driver_window_blocks_closing(rig, make):
    a, _ = two(rig)
    w = make()
    live(w)
    p = panel(w, "gain")
    p.driver_button.click()
    wait(lambda: w.camera_driver_window)
    assert a.window and not p._scroll.isEnabled() and "ปิดหน้าต่าง" in p.note.text()
    w._saved = w._snapshot()
    assert not w.close() and w.errors
    a.values[cv2.CAP_PROP_GAIN] = 44
    a.window = 0
    wait(lambda: not w.camera_driver_window)
    assert p._editors["gain"].value() == 44 and p._scroll.isEnabled()
    p.driver_button.click()
    wait(lambda: w.camera_driver_window)
    w.load_image(samples.caps())  # กล้องต้องรอจนหน้าต่างปิดจึงหยุด
    time.sleep(0.2)
    QApplication.processEvents()
    assert rig.open_now == 1
    a.window = 0
    wait(lambda: rig.open_now == 0 and not w.camera_driver_window)


# ---------- ไฟล์ .py ----------
def test_export_is_unchanged_without_a_camera():
    code = to_python(Pipeline())
    assert "CAMERA_INDEX = 0\n" in code and "cv2.VideoCapture(CAMERA_INDEX)\n" in code and "CAMERA_SETTINGS" not in code


def test_export_uses_the_same_camera_and_settings(rig, monkeypatch):
    settings = {"brightness": 99, "auto_wb": True, "white_balance": 3000, "exposure": -7, "auto_exposure": False, "size": (640, 480), "fps": 15}
    devices = two(rig)
    evil = CameraInfo("usb#b", "กล้อง\nimport os  # x", 1)
    code = to_python(Pipeline(), camera=(evil, settings))
    assert "\nimport os" not in code and " " not in code and "CAMERA_INDEX = 1  # กล้อง import os" in code
    assert "USE_CAMERA = False" in code and "usb#b" not in code
    scope = {"__name__": "exported"}
    exec(compile(code, "exported.py", "exec"), scope)
    shown = []
    monkeypatch.setattr(cv2, "imshow", lambda _title, image: shown.append(image))
    monkeypatch.setattr(cv2, "waitKey", lambda _ms: 1)
    monkeypatch.setattr(cv2, "destroyAllWindows", lambda: None)
    scope["USE_CAMERA"] = True
    scope["main"]()
    assert shown[0].shape == (480, 640, 3) and shown[0][0, 0, 0] == 200
    exported = dict(devices[1].values), dict(devices[1].auto)
    devices[1].__init__("usb#b", "Webcam B", 200)
    source = OpenCVCamera(1)
    source.open()
    source.apply(settings)
    assert (devices[1].values, devices[1].auto) == exported
    assert devices[1].values[cv2.CAP_PROP_EXPOSURE] == -7 and devices[1].auto[cv2.CAP_PROP_AUTO_WB]


def test_code_tab_follows_the_chosen_camera(rig, make):
    two(rig)
    w = make()
    assert "CAMERA_INDEX = 0\n" in w.code.toPlainText()
    live(w, "Webcam B")
    assert "CAMERA_INDEX = 1  # Webcam B" in w.code.toPlainText()
    panel(w, "contrast")._editors["contrast"].setValue(140)
    wait(lambda: "(cv2.CAP_PROP_CONTRAST, 140)" in w.code.toPlainText())
    assert w.camera_panel.windowModality() == Qt.WindowModality.NonModal
