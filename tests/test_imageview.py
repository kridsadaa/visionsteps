"""เครื่องมือบนภาพ ทดสอบด้วยเหตุการณ์เมาส์และแป้นพิมพ์จริง"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json
import random
import time

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from visionsteps import samples
from visionsteps.blocks import BLOCKS
from visionsteps.blocks.base import Output
from visionsteps.engine import Pipeline
from visionsteps.export import to_python
from visionsteps.imageview import GRAB
from visionsteps.window import MainWindow

LEFT, MIDDLE = Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton
NONE, SHIFT = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier
ROI = BLOCKS["roi"]
FRAME = (200, 150, 400, 300)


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
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: None)
    w = MainWindow()
    w.resize(1360, 820)  # จอจำลองเล็กกว่านี้
    w.show()
    QTest.qWaitForWindowExposed(w)
    yield w
    w._saved = w._snapshot()
    w.close()


def settle(app, win):
    """รอจนผลล่าสุดของขั้นที่เลือกขึ้นจอ"""
    step = win.pipe.steps[win.index]
    win.results = {}
    win._changed()
    wait(app, lambda: step.id in win.results and win._tool_step == step.id)


def add(app, win, block, params=None, image=None):
    if image is not None:
        win.load_image(image)
    win.add_step(block)
    if params:
        win.pipe.steps[win.index].params = win.pipe.steps[win.index].block.clean(params)
    settle(app, win)
    win._undo.clear()
    return win.before


@pytest.fixture
def roi(app, win):
    """ภาพ 800 × 600 มีกรอบ FRAME"""
    return add(app, win, "roi", ROI.set_frame((800, 600), FRAME))


def at(view, x, y) -> QPoint:
    return view.viewportTransform().map(QPointF(x, y)).toPoint()


def press(view, point, button=LEFT, modifiers=NONE):
    QTest.mousePress(view.viewport(), button, modifiers, point)


def move(view, point):
    QTest.mouseMove(view.viewport(), point)


def release(view, point, button=LEFT, modifiers=NONE):
    QTest.mouseRelease(view.viewport(), button, modifiers, point)


def drag(view, start, end, button=LEFT, modifiers=NONE):
    a, b = at(view, *start), at(view, *end)
    press(view, a, button, modifiers)
    move(view, (a + b) / 2)
    move(view, b)
    release(view, b, button, modifiers)


def frame(win):
    return ROI.frame((win.source.shape[1], win.source.shape[0]), win.pipe.steps[win.index].params)


def near(actual, expected, view):
    """เมาส์ละเอียดเท่าพิกเซลจอ ย่อภาพอยู่จึงคลาดได้ไม่เกิน 1 px จอ"""
    slack = 1 / view.transform().m11() + 1
    assert all(abs(a - b) <= slack for a, b in zip(actual, expected, strict=True)), (actual, expected)


def zoom(view, x, y, notches):
    """หมุนล้อเมาส์ที่พิกัดภาพ"""
    for _ in range(notches):
        p = QPointF(at(view, x, y))
        view.wheelEvent(QWheelEvent(p, view.viewport().mapToGlobal(p), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                                    NONE, Qt.ScrollPhase.NoScrollPhase, False))


# ---------- ความละเอียดและงานเก่า ----------
def test_every_pixel_frame_is_exact():
    rng = random.Random(1)
    for size in ((800, 600), (1920, 1080), (4096, 3000), (333, 777), (7, 1)):
        for _ in range(2000):
            x, y = rng.randrange(size[0]), rng.randrange(size[1])
            rect = x, y, rng.randint(1, size[0] - x), rng.randint(1, size[1] - y)
            params = ROI.set_frame(size, rect)
            assert ROI.clean(json.loads(json.dumps(params))) == params
            assert ROI.frame(size, params) == rect


def test_old_integer_job_is_unchanged():
    """สูตรและโค้ดของรุ่น 0.1.1 เขียนซ้ำไว้ตรงนี้เพื่อเทียบ"""
    img = np.random.default_rng(0).integers(0, 256, (97, 131, 3), np.uint8)
    rng = random.Random(2)
    cases = [(10, 10, 80, 80), (0, 0, 100, 100), (99, 99, 1, 1), (50, 50, 100, 100)]
    cases += [(rng.randint(0, 99), rng.randint(0, 99), rng.randint(1, 100), rng.randint(1, 100)) for _ in range(200)]
    for x, y, w, h in cases:
        saved = {"x": x, "y": y, "w": w, "h": h}
        data = {"app": "VisionSteps", "version": 1, "steps": [{"id": 1, "block": "roi", "enabled": True, "inputs": {"image": "prev"}, "params": saved}]}
        pipe = Pipeline.from_dict(data)
        assert json.dumps(pipe.to_dict()) == json.dumps(data), "เปิดแล้วบันทึกต้องได้ไฟล์เดิม"
        ih, iw = img.shape[:2]
        x1, y1 = iw * x // 100, ih * y // 100
        x2 = max(x1 + 1, min(iw, x1 + iw * w // 100))
        y2 = max(y1 + 1, min(ih, y1 + ih * h // 100))
        np.testing.assert_array_equal(pipe.run(img)[1].output.image, img[y1:y2, x1:x2])
        assert f"    x1, y1 = w * {x} // 100, h * {y} // 100\n    x2 = max(x1 + 1, min(w, x1 + w * {w} // 100))\n" in to_python(pipe)


def test_old_out_of_range_values_clamp_as_before():
    assert ROI.clean({"x": 100, "y": -5, "w": 0, "h": 500}) == {"x": 99, "y": 0, "w": 1, "h": 100}


def test_drawn_frame_exports_the_same_pixels():
    img = samples.caps()
    rng = random.Random(3)
    for _ in range(40):
        x, y = rng.randrange(800), rng.randrange(600)
        rect = x, y, rng.randint(1, 800 - x), rng.randint(1, 600 - y)
        pipe = Pipeline()
        pipe.add("roi", ROI.set_frame((800, 600), rect))
        scope = {"__name__": "exported"}
        exec(to_python(pipe), scope)
        result = pipe.run(img)[1].output.image
        np.testing.assert_array_equal(result, img[y : y + rect[3], x : x + rect[2]])
        np.testing.assert_array_equal(scope["process"](img)[0], result)


# ---------- ROI ----------
def test_first_drag_draws_then_undo(app, win):
    view = add(app, win, "roi")
    assert frame(win) == (0, 0, 800, 600) and not view.handles()
    drag(view, (100, 100), (500, 400))
    near(frame(win), (100, 100, 400, 300), view)
    assert len(win._undo) == 1
    drawn = frame(win)
    wait(app, lambda: win.after.image is not None and win.after.image.shape[:2] == drawn[3:1:-1])
    win.undo_action.trigger()
    assert frame(win) == (0, 0, 800, 600)
    wait(app, lambda: view.frame_rect == (0, 0, 800, 600))
    win.redo_action.trigger()
    assert frame(win) == drawn


def test_draw_on_empty_area_and_backwards(win, roi):
    drag(roi, (170, 120), (20, 30))  # พ้นระยะจับขอบ
    near(frame(win), (20, 30, 150, 90), roi)
    assert len(win._undo) == 1


def test_draw_past_the_image_stops_at_its_edge(win, roi):
    a, b = at(roi, 650, 500), at(roi, 799, 599) + QPoint(300, 300)
    press(roi, a)
    move(roi, b)
    release(roi, b)
    x, y, w, h = frame(win)
    assert (x + w, y + h) == (800, 600)


def test_shift_draws_inside_the_frame(win, roi):
    drag(roi, (300, 250), (350, 280), modifiers=SHIFT)
    near(frame(win), (300, 250, 50, 30), roi)


@pytest.mark.parametrize("start, expected", [
    ((200, 150), (220, 170, 380, 280)), ((400, 150), (200, 170, 400, 280)), ((600, 150), (200, 170, 420, 280)),
    ((200, 300), (220, 150, 380, 300)), ((600, 300), (200, 150, 420, 300)),
    ((200, 450), (220, 150, 380, 320)), ((400, 450), (200, 150, 400, 320)), ((600, 450), (200, 150, 420, 320)),
])
def test_each_handle_resizes(win, roi, start, expected):
    assert min((p - QPointF(at(roi, *start))).manhattanLength() for p in roi.handles()) < 2
    drag(roi, start, (start[0] + 20, start[1] + 20))
    near(frame(win), expected, roi)
    assert len(win._undo) == 1


def test_resize_past_the_other_side_flips(win, roi):
    drag(roi, (200, 300), (700, 300))
    near(frame(win), (600, 150, 100, 300), roi)


def test_drag_inside_moves_and_stays_in_the_image(win, roi):
    drag(roi, (400, 300), (450, 280))
    near(frame(win), (250, 130, 400, 300), roi)
    assert frame(win)[2:] == (400, 300)
    drag(roi, (400, 250), (10, 10))
    assert frame(win) == (0, 0, 400, 300) and len(win._undo) == 2


def test_escape_cancels_the_drag(win, roi):
    for start, end in (((400, 300), (500, 350)), ((200, 150), (100, 100)), ((50, 50), (150, 120))):
        press(roi, at(roi, *start))
        move(roi, at(roi, *end))
        assert roi._drag["now"]
        QTest.keyClick(roi, Qt.Key.Key_Escape)
        move(roi, at(roi, 300, 300))
        release(roi, at(roi, *end))
        assert frame(win) == roi.frame_rect == FRAME and not win._undo


def test_undo_during_a_drag_cancels_it(app, win, roi):
    drag(roi, (400, 300), (450, 300))
    press(roi, at(roi, 400, 300))
    move(roi, at(roi, 300, 300))
    win.undo_action.trigger()
    wait(app, lambda: roi.frame_rect == FRAME)
    release(roi, at(roi, 300, 300))
    assert frame(win) == FRAME


def test_a_click_changes_nothing(win, roi):
    for point in ((50, 50), (400, 300), (200, 150)):
        QTest.mouseClick(roi.viewport(), LEFT, NONE, at(roi, *point))
    assert frame(win) == FRAME and not win._undo


def test_grabbing_an_edge_twice_quickly_does_not_fit(win, roi):
    zoom(roi, 200, 150, 3)
    scale = roi.transform().m11()
    QTest.mouseDClick(roi.viewport(), LEFT, NONE, at(roi, 200, 150))
    assert roi.transform().m11() == scale
    QTest.mouseDClick(roi.viewport(), LEFT, NONE, at(roi, 180, 130))
    assert roi.transform().m11() < scale


def test_arrow_keys_nudge_one_pixel(win, roi):
    QTest.mouseClick(roi.viewport(), LEFT, NONE, at(roi, 400, 300))
    for key in (Qt.Key.Key_Right, Qt.Key.Key_Right, Qt.Key.Key_Down):
        QTest.keyClick(roi, key)
    assert frame(win) == (202, 151, 400, 300)
    QTest.keyClick(roi, Qt.Key.Key_Left, SHIFT)
    assert frame(win) == (192, 151, 400, 300)
    assert len(win._undo) == 1, "กดรัวนับเป็นการแก้ครั้งเดียว"
    assert win.index == 0


def test_panel_and_image_stay_in_sync(app, win, roi):
    spins = win.panel.frame.spins
    assert tuple(s.value() for s in spins) == FRAME
    drag(roi, (400, 300), (450, 280))
    assert tuple(s.value() for s in spins) == frame(win) == roi.frame_rect
    spins[0].setValue(123)
    assert frame(win)[0] == 123 and roi.frame_rect == frame(win)
    spins[0].setValue(799)
    assert frame(win)[0] == 799 and frame(win)[2] == 1, "กรอบต้องไม่ล้นภาพ"
    win.panel.action.click()
    assert frame(win) == (0, 0, 800, 600)
    app.processEvents()


def test_zoomed_handles_keep_their_screen_size(win, roi):
    zoom(roi, 200, 150, 12)
    assert roi.transform().m11() > 5
    corner = roi.viewportTransform().map(QPointF(200, 150))
    assert any((p - corner).manhattanLength() < 0.01 for p in roi.handles())
    inside = corner + QPointF(GRAB + 4, GRAB + 4)
    assert roi._hit(corner + QPointF(GRAB - 1, GRAB - 1), NONE) == (-1, -1)
    assert roi._hit(inside, NONE) == "move"
    assert roi._hit(corner - QPointF(GRAB + 2, 0), NONE) == "draw"
    # ซูมแล้วลากได้ตรงพิกเซลพอดี แม้จุดกลางขอบจะอยู่นอกจอ
    drag(roi, (200, 150), (203, 148))
    assert frame(win) == (203, 148, 397, 302)
    drag(roi, (203, 155), (206, 155))
    assert frame(win) == (206, 148, 394, 302)
    drag(roi, (210, 152), (213, 155))
    assert frame(win) == (209, 151, 394, 302)


@pytest.mark.parametrize("how", ["middle", "space"])
def test_panning_still_works(win, roi, how):
    zoom(roi, 400, 300, 8)
    before, a = roi.to_image(QPointF(100, 100)), QPoint(100, 100)
    if how == "space":
        roi.setFocus()
        QTest.keyPress(roi, Qt.Key.Key_Space)
    button = MIDDLE if how == "middle" else LEFT
    press(roi, a, button)
    move(roi, a + QPoint(40, 25))
    release(roi, a + QPoint(40, 25), button)
    if how == "space":
        QTest.keyRelease(roi, Qt.Key.Key_Space)
    moved = before - roi.to_image(QPointF(100, 100))
    assert moved.x() * roi.transform().m11() == pytest.approx(40, abs=1)
    assert moved.y() * roi.transform().m11() == pytest.approx(25, abs=1)
    assert frame(win) == FRAME and not win._undo and win.pipe.steps[0].enabled
    press(roi, at(roi, 400, 300))
    assert roi._drag["mode"] == "move", "ปล่อย Space แล้วต้องกลับมาใช้เครื่องมือ"
    release(roi, at(roi, 400, 300))


def test_camera_frames_do_not_interrupt_a_drag(win, roi):
    press(roi, at(roi, 400, 300))
    move(roi, at(roi, 450, 300))
    win._show_images()
    move(roi, at(roi, 500, 300))
    release(roi, at(roi, 500, 300))
    near(frame(win), (300, 150, 400, 300), roi)


def test_tool_is_off_when_the_step_is_off_or_another_is_selected(app, win, roi):
    win.add_step("grayscale")
    settle(app, win)
    assert roi.tool == ""
    win.pipe.steps[0].enabled = False
    win.steps.setCurrentRow(0)
    assert roi.tool == ""


# ---------- block อื่น ----------
def test_histogram_drag_is_one_undo(app, win):
    add(app, win, "threshold")
    chart = win.panel.histogram
    assert chart.counts.sum() == 800 * 600
    row = chart.height() // 2
    QTest.mousePress(chart, LEFT, NONE, QPoint(round(chart.x_of(127)), row))
    for i, value in enumerate((140, 150, 160)):
        QTest.mouseMove(chart, QPoint(round(chart.x_of(value)), row))
        if i == 1:
            win._last_edit = (win._last_edit[0], time.monotonic() - 5)  # หยุดค้างนานระหว่างลาก
    QTest.mouseRelease(chart, LEFT, NONE, QPoint(round(chart.x_of(160)), row))
    value = win.pipe.steps[0].params["value"]
    assert abs(value - 160) <= 1 and win.panel.editors["value"].spin.value() == value
    assert len(win._undo) == 1
    QTest.mouseClick(chart, LEFT, NONE, QPoint(round(chart.x_of(60)), row))
    assert len(win._undo) == 2, "ลากครั้งใหม่ต้องเลิกทำแยกกัน"
    win.undo_action.trigger()
    assert win.pipe.steps[0].params["value"] == value


def test_otsu_shows_its_cut_but_cannot_be_dragged(app, win):
    add(app, win, "threshold", {"method": "otsu"})
    win.panel.show_step(win.pipe, 0)
    win._show_tool()
    wait(app, lambda: "Otsu" in win.panel.info.note.text())
    chart = win.panel.histogram
    assert not chart.editable and 80 < chart.cut < 205 and str(chart.cut) in win.panel.info.note.text()
    QTest.mouseClick(chart, LEFT, NONE, QPoint(20, 50))
    assert not win._undo


def test_drag_over_a_colour_selects_it(app, win):
    view = add(app, win, "hsv_range", image=samples.caps())
    drag(view, (290, 100), (320, 130))  # ฝาแดง
    p = win.pipe.steps[0].params
    assert p["h_low"] > p["h_high"] and len(win._undo) == 1
    assert win.panel.editors["h_low"].spin.value() == p["h_low"] and win.panel.hue.params == p
    pipe = Pipeline()
    pipe.add("hsv_range", p)
    pipe.add("contours")
    assert len(pipe.run(samples.caps())[2].output.objects) == 3


@pytest.mark.parametrize("bgr", [(200, 200, 200), (12, 10, 14)])
def test_gray_and_black_do_not_depend_on_hue(bgr):
    img = np.random.default_rng(4).integers(-4, 5, (60, 60, 3)) + np.array(bgr)
    img = np.clip(img, 0, 255).astype(np.uint8)
    img[:, 30:] = (40, 40, 220)
    block = BLOCKS["hsv_range"]
    for values in (block.pick_area(img, (2, 2, 20, 20), {}), block.pick(img, 10, 10, {})):
        mask = block.run({"image": img}, block.clean(values)).image
        assert mask[:, :30].mean() > 250 and mask[:, 30:].max() == 0


def blobs():
    """แผ่นสี่เหลี่ยม 3 แผ่น ใหญ่ 1 แผ่น และจุดรบกวน"""
    img = np.zeros((600, 800, 3), np.uint8)
    for x in (100, 250, 400):
        img[100:140, x : x + 40] = 255
    img[300:450, 100:300] = 255
    img[160:163, 200:203] = 255
    return img


def test_changing_notes_do_not_move_the_fields(app, win):
    add(app, win, "contours", image=blobs())
    step, size = win.pipe.steps[win.index], (800, 600)
    places = set()
    for note in ("นับได้ 1 ชิ้น", "", "นับได้ 1 ชิ้น\nไม่นับเพราะเล็กไป 12 ชิ้น ใหญ่ไป 3 ชิ้น", "ยาว " * 200):
        win.panel.show_live(step, Output(None, note=note), size)
        for _ in range(5):
            app.processEvents()
        assert win.panel.info.note.text() == note
        places.add((win.panel.info.height(), *((f.mapTo(win, f.rect().topLeft()).y(), f.width()) for f in win.panel.fields.values())))
    assert len(places) == 1, places


@pytest.mark.parametrize("count, low, expected", [
    ((4, 4), 0, "4 ชิ้น"),
    ((4, 4), 100, "เสีย 3 จาก 4 ชิ้น"),
    ((5, 5), 0, "พบ 4 ชิ้น\nต้องการ 5"),
    ((5, 9), 100, "พบ 4 ชิ้น\nต้องการ 5 ถึง 9\nเสีย 3 จาก 4 ชิ้น"),
    ((9, 5), 0, "ตั้งช่วงจำนวนผิด"),
])
def test_verdict_says_how_many_are_bad(count, low, expected):
    objects = [{"x": 0, "y": 0, "w": w, "h": 40, "area": 40 * w, "diameter": w} for w in (40, 40, 40, 200)]
    block = BLOCKS["judge"]
    p = block.clean({"count_min": count[0], "count_max": count[1], "measure": "w", "low": low, "high": 300})
    out = block.run({"image": blobs(), "objects": objects}, p)
    assert out.summary == expected and out.result == ("OK" if expected == "4 ชิ้น" else "NG")


def test_click_an_object_keeps_its_size_only(app, win):
    view = add(app, win, "contours", image=blobs())
    QTest.mouseClick(view.viewport(), LEFT, NONE, at(view, 120, 120))
    wait(app, lambda: len(win.results[1].output.objects) == 3)
    assert len(win._undo) == 1
    assert "เล็กไป 1" in win.panel.info.note.text() and "ใหญ่ไป 1" in win.panel.info.note.text()
    drag(view, (50, 50), (500, 500))
    wait(app, lambda: len(win.results[1].output.objects) == 4)
    edits = len(win._undo)
    QTest.mouseClick(view.viewport(), LEFT, NONE, at(view, 700, 500))
    assert len(win._undo) == edits and win.statusBar().currentMessage()


def test_judge_limits_from_measured_objects(app, win):
    win.load_image(blobs())
    win.add_step("contours")
    add(app, win, "judge", {"measure": "w", "count_max": 2})
    assert win.results[2].output.result == "NG" and "NG: จำนวน" in win.panel.info.note.text()
    win.panel.action.click()
    assert len(win._undo) == 1
    wait(app, lambda: win.results[2].output.result == "OK")
    p = win.pipe.steps[1].params
    assert p["count_min"] == p["count_max"] == 4 and p["low"] < 40 and p["high"] > 200
