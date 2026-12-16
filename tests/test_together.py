"""งานจากหลายส่วนต้องใช้ด้วยกันได้: ผัง + เครื่องมือบนภาพ + กล้อง"""

import json

import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from test_window import FakeCamera, app, wait, win  # noqa: F401

from visionsteps import cameras
from visionsteps.engine import Pipeline


def drag(view, start, end):
    a, b = (view.mapFromScene(*p) for p in (start, end))
    port = view.viewport()
    QTest.mousePress(port, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, a)
    for k in range(1, 6):
        QTest.mouseMove(port, QPoint(a.x() + (b.x() - a.x()) * k // 5, a.y() + (b.y() - a.y()) * k // 5))
    QTest.mouseRelease(port, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b)


def test_draw_roi_while_canvas_is_shown(app, win):  # noqa: F811
    assert win.view_name == "canvas"
    win.load_example()
    win.steps.setCurrentRow(0)
    win.add_step("roi")
    step = win.pipe.steps[win.index]
    assert step.block_id == "roi"
    wait(app, lambda: step.id in win.results and win.before.image is not None)
    undo, before = len(win._undo), dict(step.params)
    places = [s.pos for s in win.pipe.steps]
    drag(win.before, (200, 150), (600, 450))
    assert win.pipe.steps[win.index].params != before and len(win._undo) == undo + 1
    wait(app, lambda: win.results[step.id].output.image.shape[:2] != (600, 800))
    h, w = win.results[step.id].output.image.shape[:2]
    assert abs(w - 400) < 12 and abs(h - 300) < 12
    assert [s.pos for s in win.pipe.steps] == places, "วาดกรอบต้องไม่ทำให้ขั้นในผังขยับ"
    again = Pipeline.from_dict(json.loads(json.dumps(win.pipe.to_dict())))
    np.testing.assert_array_equal(again.run(win.source)[step.id].output.image, win.results[step.id].output.image)
    win.undo_action.trigger()
    assert win.pipe.steps[win.index].params == before


def test_draw_roi_on_live_camera(app, win, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cameras.cv2, "VideoCapture", FakeCamera)
    monkeypatch.setattr(FakeCamera, "works", True)
    win.add_step("roi")
    sid = win.pipe.steps[0].id
    win.camera.setChecked(True)
    wait(app, lambda: win.source.shape == (90, 120, 3) and win.before.image is not None and win.before.image.shape == (90, 120, 3))
    drag(win.before, (20, 20), (80, 70))
    wait(app, lambda: abs(win.results[sid].output.image.shape[1] - 60) < 6)
    assert win.camera.isChecked()
