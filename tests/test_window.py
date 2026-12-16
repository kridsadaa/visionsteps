import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import time

import cv2
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from visionsteps import cameras, samples
from visionsteps.imagefile import read_image
from visionsteps.window import MainWindow


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


def wait(app, condition, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError("หมดเวลารอ")


@pytest.fixture
def win(app, monkeypatch):
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: errors.append(a[-1]))
    w = MainWindow()
    w.errors = errors
    w.resize(1360, 820)  # จอจำลองเล็กกว่านี้
    w.show()
    wait(app, w.isActiveWindow)
    yield w
    w._saved = w._snapshot()
    w.close()
    assert w.worker.isFinished()


def test_edit_undo_redo(app, win):
    win.add_step("grayscale")
    win.add_step("threshold")
    assert [s.block_id for s in win.pipe.steps] == ["grayscale", "threshold"] and win.index == 1
    for v in range(130, 140):
        win._param("value", v)
    assert win.pipe.steps[1].params["value"] == 139
    win.undo_action.trigger()
    assert win.pipe.steps[1].params["value"] == 127, "ลากต่อเนื่องต้องเลิกทำได้ในครั้งเดียว"
    win.redo_action.trigger()
    assert win.pipe.steps[1].params["value"] == 139
    win.move_step(-1)
    assert win.pipe.steps[0].block_id == "threshold"
    win.delete_step()
    assert [s.block_id for s in win.pipe.steps] == ["grayscale"]


def test_every_block_panel_opens(app, win):
    from visionsteps.blocks import BLOCKS

    for block in BLOCKS:
        win.add_step(block)
    for i in range(len(BLOCKS)):
        win.steps.setCurrentRow(i)
        app.processEvents()
    win.steps.setCurrentRow(0)
    while win.pipe.steps:
        win.delete_step()


def test_example_and_export(app, win, tmp_path):
    win.load_example()
    wait(app, lambda: win.verdict.text().startswith("NG"))
    path = tmp_path / "งานตรวจ.py"
    image = win.export_to(path)
    np.testing.assert_array_equal(read_image(image), samples.washers())
    assert repr(image.name) in path.read_text(encoding="utf-8")


def test_script_error_is_reported(app, win, tmp_path):
    path, got = tmp_path / "พัง.py", []
    path.write_text("print('เริ่ม')\nraise ValueError('ตั้งใจ')\n", encoding="utf-8")
    win.start_script(path, lambda code, text: got.append((code, text)))
    wait(app, lambda: got, 60)
    assert got[0][0] == 1 and "เริ่ม" in got[0][1] and "ตั้งใจ" in got[0][1]
    assert win._process is None


def test_pick_colour(app, win):
    win.load_image(samples.caps())
    win.add_step("hsv_range")
    wait(app, lambda: win.before.image is not None and win.results)
    win._picked(305, 115)
    p = win.pipe.steps[0].params
    assert p["h_low"] > p["h_high"]


class FakeCamera:
    works, released = True, 0

    def __init__(self, *_):
        self.n = 0

    def set(self, *_):
        return False

    def get(self, _prop):
        return -1

    def isOpened(self):
        return self.works

    def read(self):
        time.sleep(0.005)
        self.n += 1
        return self.works, np.full((90, 120, 3), self.n % 255, np.uint8)

    def release(self):
        FakeCamera.released += 1


def test_camera_live_then_freeze(app, win, monkeypatch):
    monkeypatch.setattr(cameras.cv2, "VideoCapture", FakeCamera)
    monkeypatch.setattr(FakeCamera, "works", True)
    before = FakeCamera.released
    win.add_step("blur")
    win.camera.setChecked(True)
    wait(app, lambda: win.source.shape == (90, 120, 3) and win.source[0, 0, 0] > 5)
    win.camera.setChecked(False)
    wait(app, lambda: FakeCamera.released == before + 1)
    app.processEvents()
    frozen = win.source.copy()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.005)
    np.testing.assert_array_equal(win.source, frozen)


def test_missing_camera_shows_message(app, win, monkeypatch):
    monkeypatch.setattr(cameras.cv2, "VideoCapture", FakeCamera)
    monkeypatch.setattr(FakeCamera, "works", False)
    win.camera.setChecked(True)
    wait(app, lambda: win.errors)
    assert "กล้อง" in win.errors[0] and not win.camera.isChecked()
    assert win.source.shape == (600, 800, 3)


def test_thai_path_round_trip(tmp_path):
    path = tmp_path / "ภาพไทย.png"
    cv2.imencode(".png", samples.caps())[1].tofile(path)
    np.testing.assert_array_equal(read_image(path), samples.caps())
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"")
    with pytest.raises(ValueError):
        read_image(bad)
