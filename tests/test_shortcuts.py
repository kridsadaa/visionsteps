"""คีย์ลัด ทดสอบด้วยการกดปุ่มจริงในแต่ละส่วนของหน้าจอ"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QAction, QEnterEvent, QKeyEvent, QKeySequence, QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QSlider
from test_window import FakeCamera, app, wait, win  # noqa: F401

from visionsteps import cameras, samples, shortcuts
from visionsteps.engine import SOURCE, Pipeline
from visionsteps.shortcuts import BY_ID, TABLE, tip
from visionsteps.window import MainWindow

K, M = Qt.Key, Qt.KeyboardModifier
CTRL, SHIFT, ALT, NONE = M.ControlModifier, M.ShiftModifier, M.AltModifier, M.NoModifier
# ตัวอักษรที่แป้นเดียวกันพิมพ์ออกมาเมื่อใช้ผังแป้นไทยเกษมณี
THAI = {"Z": "ผ", "X": "ป", "C": "แ", "V": "อ", "D": "ก", "A": "ฟ", "K": "า", "T": "ะ"}


def blocks(win):  # noqa: F811
    return [s.block_id for s in win.pipe.steps]


def build(win, *names):  # noqa: F811
    for name in names:
        win.add_step(name)
    return [s.id for s in win.pipe.steps]


def focus(app, widget):  # noqa: F811
    widget.setFocus()
    app.processEvents()
    assert QApplication.focusWidget() is widget


def press(key, modifiers=NONE):
    """กดปุ่มที่ส่วนที่ถือโฟกัสอยู่ ผ่านคีย์ลัดของหน้าต่างเหมือนผู้ใช้กด"""
    QTest.keyClick(QApplication.focusWidget(), key, modifiers)


def thai_press(letter, modifiers):
    """เหตุการณ์แบบที่ Qt บน Windows ส่งมาเมื่อใช้ผังแป้นไทย: key เป็นตัวละติน แต่ text อาจเป็นตัวไทย"""
    QTest.sendKeyEvent(QTest.KeyAction.Click, QApplication.focusWidget(), Qt.Key(ord(letter)), THAI[letter], modifiers)


class Watch(QObject):
    """รับเหตุการณ์คีย์ลัดแทนคำสั่ง จึงรู้ทั้งปลายทางและความกำกวม โดยคำสั่งไม่ทำงานจริง"""

    def __init__(self):
        super().__init__()
        self.hits = []

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Shortcut:
            self.hits.append((watched.objectName(), event.isAmbiguous()))
            return True
        return False


@pytest.fixture(params=["canvas", "list"])
def area(request, app, win):  # noqa: F811
    """ทดสอบทั้งผังและรายการ"""
    win.show_view(request.param)
    win._steps_view().setFocus()
    return request.param


# ---------- ตาราง ----------
def test_no_shortcut_is_used_twice(win):  # noqa: F811
    used = {}
    for s in TABLE:
        if s.native:
            continue
        assert s.sequences(), s.id
        for key in s.sequences():
            assert key.toString() and key.toString() not in used, f"{key.toString()} ใช้ทั้ง {used.get(key.toString())} และ {s.id}"
            used[key.toString()] = s.id
    # ปุ่มที่แต่ละส่วนจัดการเอง ต้องไม่ซ้ำกันในส่วนเดียวกัน
    native = [(s.where, k) for s in TABLE if s.native for k in s.keys]
    assert len(native) == len(set(native)) and len(BY_ID) == len(TABLE)
    # คีย์ลัดในหน้าต่างจริงมาจากตารางเท่านั้น
    real = sorted((k.toString(), a.objectName()) for a in win.findChildren(QAction) for k in a.shortcuts())
    assert real == sorted(used.items())
    assert not win.findChildren(QShortcut)


def test_every_shortcut_reaches_its_command(app, win):  # noqa: F811
    build(win, "grayscale", "blur")
    focus(app, win.canvas.view)
    watch, tried = Watch(), 0
    app.installEventFilter(watch)
    try:
        for name, action in win.actions_by_id.items():
            action.setEnabled(True)
            for key in action.shortcuts():
                watch.hits.clear()
                QTest.keyClick(win.canvas.view, key[0].key(), key[0].keyboardModifiers())
                assert watch.hits == [(name, False)], key.toString()
                tried += 1
    finally:
        app.removeEventFilter(watch)
    assert tried >= len([s for s in TABLE if not s.native])


def test_menus_and_tooltips_show_the_table(win):  # noqa: F811
    for name, action in win.actions_by_id.items():
        key = BY_ID[name].text().split(" หรือ ")[0]
        assert key in action.toolTip() and action.shortcut().toString(QKeySequence.SequenceFormat.NativeText) == key
        if name != "camera":  # ชื่อกล้องต่อท้าย
            assert action.text() == BY_ID[name].label
    assert "(Del หรือ Backspace)" in win.canvas.delete_button.toolTip() and "Ctrl+0" in win.canvas.fit_button.toolTip()
    assert tip("run_script", "บรรทัดแรก\nบรรทัดสอง") == "บรรทัดแรก (F5)\nบรรทัดสอง"
    assert [s.id for s in shortcuts.search("ctrl shift s")] == ["save_job_as"]


# ---------- ผังและรายการ ----------
def test_copy_cut_paste_duplicate_delete(app, win, area):  # noqa: F811
    build(win, "grayscale", "blur", "threshold")
    win.steps.setCurrentRow(1)
    press(K.Key_D, CTRL)
    assert blocks(win) == ["grayscale", "blur", "blur", "threshold"] and win.index == 2
    press(K.Key_X, CTRL)
    assert blocks(win) == ["grayscale", "blur", "threshold"]
    win.steps.setCurrentRow(2)
    press(K.Key_V, CTRL)
    assert blocks(win) == ["grayscale", "blur", "threshold", "blur"]
    press(K.Key_Z, CTRL)
    assert blocks(win) == ["grayscale", "blur", "threshold"], "วางหนึ่งครั้งเลิกทำได้ในครั้งเดียว"
    press(K.Key_Y, CTRL)
    press(K.Key_Z, CTRL)
    press(K.Key_Z, CTRL | SHIFT)
    assert blocks(win) == ["grayscale", "blur", "threshold", "blur"]
    press(K.Key_A, CTRL)
    assert len(win.chosen()) == 4
    press(K.Key_D, CTRL)
    assert blocks(win) == ["grayscale", "blur", "threshold", "blur"] * 2 and len(win.chosen()) == 4
    press(K.Key_Delete)
    assert blocks(win) == ["grayscale", "blur", "threshold", "blur"]
    press(K.Key_A, CTRL)
    press(K.Key_Backspace)
    assert not win.pipe.steps
    for key, modifier in ((K.Key_Delete, NONE), (K.Key_C, CTRL), (K.Key_X, CTRL), (K.Key_D, CTRL), (K.Key_Space, NONE), (K.Key_Up, ALT), (K.Key_A, CTRL)):
        press(key, modifier)  # ไม่มีขั้นแล้ว ต้องไม่ล้ม
    assert not win.pipe.steps and not win.errors


def test_space_toggles_all_chosen_and_keeps_selection(app, win, area):  # noqa: F811
    build(win, "grayscale", "blur")
    press(K.Key_Space)
    assert [s.enabled for s in win.pipe.steps] == [True, False]
    press(K.Key_Space)
    press(K.Key_A, CTRL)
    press(K.Key_Space)
    assert [s.enabled for s in win.pipe.steps] == [False, False] and len(win.chosen()) == 2
    press(K.Key_Space)
    assert [s.enabled for s in win.pipe.steps] == [True, True]
    win.show_view("list" if area == "canvas" else "canvas")
    assert len(win.chosen()) == 2, "สลับมุมมองแล้วยังเลือกขั้นเดิม"


def test_alt_arrows_move_the_step(app, win, area):  # noqa: F811
    build(win, "grayscale", "blur", "threshold")
    for _ in range(3):
        press(K.Key_Up, ALT)
    assert blocks(win) == ["threshold", "grayscale", "blur"] and win.index == 0
    press(K.Key_Down, ALT)
    assert blocks(win) == ["grayscale", "threshold", "blur"]
    press(K.Key_A, CTRL)
    press(K.Key_Down, ALT)
    assert blocks(win) == ["grayscale", "threshold", "blur"], "เลือกหลายขั้นอยู่ ยังไม่เลื่อน"


def test_moving_a_placed_step_swaps_places(app, win):  # noqa: F811
    a, b = build(win, "grayscale", "blur")
    node = win.canvas.scene.nodes[b]
    win.canvas.moved({b: node.pos() + QPointF(40, 60)})
    places = [s.pos for s in win.pipe.steps]
    focus(app, win.canvas.view)
    press(K.Key_Up, ALT)
    assert [(s.id, s.pos) for s in win.pipe.steps] == [(b, places[0]), (a, places[1])]


def test_arrows_walk_the_steps(app, win, area):  # noqa: F811
    ids = build(win, "grayscale", "blur", "threshold")
    press(K.Key_Up)
    press(K.Key_Up)
    assert win._current_id() == ids[0]
    press(K.Key_Down)
    assert win._current_id() == ids[1] and win.chosen() == [ids[1]]
    if area == "canvas":
        for _ in range(4):
            press(K.Key_Up)
        assert win._current_id() == SOURCE
        press(K.Key_Delete)
        assert len(win.pipe.steps) == 3 and "ลบไม่ได้" in win.canvas.note.text()


def test_escape_puts_a_dragged_step_back(app, win):  # noqa: F811
    a = build(win, "grayscale")[0]
    view, node = win.canvas.view, win.canvas.scene.nodes[a]
    start, undo = node.pos(), len(win._undo)
    at = view.mapFromScene(node.mapToScene(QPointF(40, 30)))
    QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, NONE, at)
    QTest.mouseMove(view.viewport(), at + QPoint(30, 40))
    QTest.mouseMove(view.viewport(), at + QPoint(60, 60))
    assert node.pos() != start
    QTest.keyClick(view, K.Key_Escape)
    QTest.mouseMove(view.viewport(), at + QPoint(80, 80))
    QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, NONE, at + QPoint(80, 80))
    assert win.canvas.scene.nodes[a].pos() == start and len(win._undo) == undo


# ---------- ช่องตัวเลขและปุ่ม ----------
def test_number_field_keeps_its_own_keys(app, win):  # noqa: F811
    build(win, "grayscale", "threshold")
    spin = win.panel.editors["value"].spin
    focus(app, spin)
    before = win._snapshot()
    press(K.Key_A, CTRL)
    assert spin.lineEdit().selectedText() == "127" and len(win.chosen()) == 1
    press(K.Key_C, CTRL)
    assert QApplication.clipboard().text() == "127"
    press(K.Key_Delete)
    assert spin.lineEdit().text() == "" and len(win.pipe.steps) == 2
    QTest.keyClicks(spin, "90")
    press(K.Key_Backspace)
    press(K.Key_Space)
    press(K.Key_Z, CTRL)
    assert win._snapshot() == before, "ขณะพิมพ์ค้าง เลิกทำมีผลเฉพาะที่พิมพ์"
    press(K.Key_A, CTRL)
    press(K.Key_V, CTRL)
    assert spin.lineEdit().text() == "127" and len(win.pipe.steps) == 2
    press(K.Key_Up)
    assert win.pipe.steps[1].params["value"] == 128 and win.index == 1


def test_undo_after_a_number_is_applied_and_focus_stays(app, win):  # noqa: F811
    build(win, "grayscale", "threshold")
    focus(app, win.panel.editors["value"].spin)
    press(K.Key_A, CTRL)
    QTest.keyClicks(QApplication.focusWidget(), "90")
    press(K.Key_Return)
    assert win.pipe.steps[1].params["value"] == 90
    press(K.Key_Z, CTRL)
    assert win.pipe.steps[1].params["value"] == 127
    assert QApplication.focusWidget() is win.panel.editors["value"].spin, "แผงสร้างใหม่แล้วโฟกัสต้องอยู่ช่องเดิม"
    press(K.Key_Y, CTRL)
    assert win.pipe.steps[1].params["value"] == 90


def test_saving_uses_the_number_being_typed(app, win, monkeypatch, tmp_path):  # noqa: F811
    build(win, "grayscale", "threshold")
    path = tmp_path / "งาน.vsteps"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
    focus(app, win.panel.editors["value"].spin)
    press(K.Key_A, CTRL)
    QTest.keyClicks(QApplication.focusWidget(), "77")
    press(K.Key_S, CTRL)
    assert json.loads(path.read_text(encoding="utf-8"))["steps"][1]["params"]["value"] == 77
    assert "*" not in win.windowTitle()


def test_slider_focus_never_deletes_a_step(app, win):  # noqa: F811
    build(win, "grayscale", "threshold")
    focus(app, win.panel.findChild(QSlider))
    press(K.Key_Delete)
    press(K.Key_X, CTRL)
    assert len(win.pipe.steps) == 2
    press(K.Key_Right)
    assert win.pipe.steps[1].params["value"] == 128
    press(K.Key_C, CTRL)
    press(K.Key_V, CTRL)
    assert blocks(win) == ["grayscale", "threshold", "threshold"]


def test_space_presses_the_focused_button(app, win):  # noqa: F811
    build(win, "grayscale", "blur")
    win.show_view("list")
    focus(app, win.up)
    press(K.Key_Space)
    assert blocks(win) == ["blur", "grayscale"] and all(s.enabled for s in win.pipe.steps)


# ---------- แท็บโค้ดและตาราง ----------
def test_code_tab_copies_text(app, win):  # noqa: F811
    build(win, "grayscale")
    win.tabs.setCurrentWidget(win.code)
    focus(app, win.code)
    press(K.Key_A, CTRL)
    press(K.Key_C, CTRL)
    assert QApplication.clipboard().text() == win.code.toPlainText() and "cv2" in win.code.toPlainText()
    press(K.Key_Delete)
    press(K.Key_X, CTRL)
    press(K.Key_Space)
    assert blocks(win) == ["grayscale"] and win.pipe.steps[0].enabled


def test_result_table_copies_cells_not_steps(app, win):  # noqa: F811
    win.load_example()
    wait(app, lambda: win.table.rowCount() == 8)
    focus(app, win.table)
    win.table.setCurrentCell(0, 5)
    press(K.Key_C, CTRL)
    assert QApplication.clipboard().text() == win.table.item(0, 5).text()
    press(K.Key_A, CTRL)
    assert len(win.table.selectedItems()) == 48 and len(win.chosen()) == 1
    press(K.Key_Delete)
    assert len(win.pipe.steps) == 6


# ---------- ภาพ ----------
def test_roi_image_keys(app, win):  # noqa: F811
    build(win, "roi")
    wait(app, lambda: win._tool_step == win.pipe.steps[0].id)
    win._framed((200, 150, 400, 300), False)
    app.processEvents()
    focus(app, win.before)
    press(K.Key_Right)
    press(K.Key_Down, SHIFT)
    assert win.before.frame_rect == (201, 160, 400, 300)
    for key, modifiers in ((K.Key_Delete, NONE), (K.Key_Space, NONE), (K.Key_A, CTRL), (K.Key_X, CTRL), (K.Key_Up, ALT)):
        press(key, modifiers)
    assert blocks(win) == ["roi"] and win.pipe.steps[0].enabled and win.before.frame_rect == (201, 160, 400, 300)
    press(K.Key_C, CTRL)
    assert QApplication.clipboard().image().size().toTuple() == (800, 600)
    press(K.Key_Z, CTRL)
    wait(app, lambda: win.before.frame_rect == (200, 150, 400, 300))


def test_zoom_keys_follow_the_focused_view(app, win):  # noqa: F811
    build(win, "grayscale")
    wait(app, lambda: win.before.image is not None and win.after.image is not None)
    views = win.after, win.canvas.view, win.before
    for view in views:
        others = [v for v in views if v is not view]
        focus(app, view)
        press(K.Key_0, CTRL)
        start, rest = view.transform().m11(), [o.transform().m11() for o in others]
        press(K.Key_Equal, CTRL)
        assert view.transform().m11() > start
        press(K.Key_Minus, CTRL)
        assert view.transform().m11() == pytest.approx(start)
        press(K.Key_Plus, CTRL)
        press(K.Key_1, CTRL)
        assert view.transform().m11() == pytest.approx(1)
        press(K.Key_0, CTRL)
        assert view.transform().m11() == pytest.approx(start)
        assert [o.transform().m11() for o in others] == rest
    focus(app, win.after)
    focus(app, win.tabs.tabBar())
    start = win.after.transform().m11()
    press(K.Key_Plus, CTRL)
    assert win.after.transform().m11() > start, "โฟกัสอยู่ที่อื่น ใช้ภาพที่คลิกล่าสุด"


def test_pointing_at_the_image_only_borrows_focus(app, win):  # noqa: F811
    build(win, "grayscale", "roi")
    wait(app, lambda: win._tool_step == win.pipe.steps[1].id)
    focus(app, win.canvas.view)
    at = QPointF(50, 50)
    QApplication.sendEvent(win.before, QEnterEvent(at, at, at))
    assert win.before.hasFocus()
    QApplication.sendEvent(win.before, QEvent(QEvent.Type.Leave))
    assert win.canvas.view.hasFocus()
    press(K.Key_Delete)
    assert blocks(win) == ["grayscale"]
    win.add_step("roi")
    wait(app, lambda: win._tool_step == win.pipe.steps[1].id)
    QApplication.sendEvent(win.before, QEnterEvent(at, at, at))
    QTest.mouseClick(win.before.viewport(), Qt.MouseButton.LeftButton, NONE, QPoint(50, 50))
    QApplication.sendEvent(win.before, QEvent(QEvent.Type.Leave))
    assert win.before.hasFocus(), "คลิกภาพแล้ว โฟกัสอยู่ที่ภาพ"


# ---------- คำสั่งทั้งหน้าต่าง ----------
def test_file_run_and_camera_keys(app, win, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (asked.append(a[1]), ("", ""))[1])
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (asked.append(a[1]), ("", ""))[1])
    monkeypatch.setattr(cameras.cv2, "VideoCapture", FakeCamera)
    monkeypatch.setattr(FakeCamera, "works", True)
    focus(app, win.canvas.view)
    for key, modifiers in ((K.Key_O, CTRL), (K.Key_I, CTRL), (K.Key_S, CTRL), (K.Key_S, CTRL | SHIFT), (K.Key_E, CTRL), (K.Key_F5, NONE)):
        press(key, modifiers)
    assert asked == ["เปิดงาน", "เปิดภาพ", "บันทึกงาน", "บันทึกงาน", "Export .py", "เลือกไฟล์ .py ที่เชื่อถือได้"]
    press(K.Key_L, CTRL)
    wait(app, lambda: win.source.shape == (90, 120, 3))
    press(K.Key_L, CTRL)
    assert not win.camera.isChecked()
    press(K.Key_T, CTRL)
    assert win.view_name == "list" and win.steps.hasFocus()
    press(K.Key_T, CTRL)
    assert win.view_name == "canvas" and win.canvas.view.hasFocus()
    win.add_step("blur")
    win._saved = win._snapshot()
    press(K.Key_N, CTRL)
    assert not win.pipe.steps


def test_add_step_by_name(app, win, area):  # noqa: F811
    for typed, block in (("ระดับเทา", "grayscale"), ("BLUR", "blur"), ("otsu", None), ("thresh", "threshold")):
        press(K.Key_K, CTRL)
        box = win.add_box
        assert box.isVisible() and box.box.text() == ""
        box.box.setText(typed)
        QTest.keyClick(box.box, K.Key_Return)
        if block:
            assert not box.isVisible() and blocks(win)[-1] == block and win._steps_view().hasFocus()
        else:
            assert box.isVisible() and "ไม่มีขั้นตอนชื่อนี้" in box.foot.text()
            QTest.keyClick(box.box, K.Key_Escape)
            assert not box.isVisible()
    assert blocks(win) == ["grayscale", "blur", "threshold"]


def test_shortcut_window_searches(app, win):  # noqa: F811
    build(win, "threshold")
    focus(app, win.panel.editors["value"].spin)
    press(K.Key_F1)
    window = win.shortcut_window
    assert window.isVisible()

    def rows():
        return [window.table.item(r, 0).text().split("\n")[0] for r in range(window.table.rowCount()) if window.table.columnSpan(r, 0) == 1]

    assert rows() == [s.label for s in TABLE]
    for typed, found in (("ctrl+d", ["ทำสำเนาขั้นตอน"]), ("ซูม", ["ซูมเข้า", "ซูมออก"]), ("delete", ["ลบขั้นตอน"])):
        window.box.setText(typed)
        assert rows() == found
    window.box.setText("ไม่มีคำนี้")
    assert window.empty.isVisible() and not window.table.isVisible()
    QTest.keyClick(window.box, K.Key_Escape)
    assert not window.isVisible()


# ---------- คลิปบอร์ด ----------
def test_paste_into_another_window(app, win):  # noqa: F811
    win.load_example()
    focus(app, win.canvas.view)
    press(K.Key_A, CTRL)
    press(K.Key_C, CTRL)
    other = MainWindow()
    try:
        other.show()
        other.activateWindow()
        wait(app, other.isActiveWindow)
        focus(app, other.canvas.view)
        press(K.Key_V, CTRL)
        assert blocks(other) == blocks(win)
        old, new = win.pipe.run(win.source), other.pipe.run(win.source)
        assert old[win.pipe.steps[-1].id].output.note == new[other.pipe.steps[-1].id].output.note
    finally:
        other._saved = other._snapshot()
        other.close()


@pytest.mark.parametrize("text", [
    "ข้อความธรรมดา", "", '{"app": "VisionSteps"', '{"app": "VisionSteps", "version": 1, "steps": [{"id": 1, "block": "ไม่มีจริง"}]}',
    '{"app": "VisionSteps", "version": 99, "steps": []}', '{"app": "VisionSteps", "version": 1, "steps": ' + "[" * 100000,
    '{"app": "VisionSteps", "x": "' + "a" * 2_100_000 + '"}',
], ids=range(7))
def test_bad_clipboard_changes_nothing(app, win, text):  # noqa: F811
    build(win, "grayscale")
    focus(app, win.canvas.view)
    before, undo = win._snapshot(), len(win._undo)
    QApplication.clipboard().setText(text)
    press(K.Key_V, CTRL)
    assert win._snapshot() == before and len(win._undo) == undo


def test_copy_then_quit_exits_cleanly(tmp_path):
    """คัดลอกแล้วปิดโปรแกรม เคยล้มหลังหน้าต่างปิด จึงต้องดูรหัสจบของโปรเซสจริง"""
    code = """
import sys
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, sys.argv[1])
from visionsteps.window import MainWindow
app = QApplication([])
w = MainWindow()
w.show()
w.add_step("blur")
assert w.copy_steps() and "VisionSteps" in app.clipboard().text()
w._saved = w._snapshot()
w.close()
"""
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(Path(__file__).parent.parent)}
    done = subprocess.run([sys.executable, "-c", code, str(tmp_path)], env=env, capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")


def test_pasted_wires_keep_their_meaning():
    pipe, source = samples.example(), samples.washers()
    ids = [s.id for s in pipe.steps]
    want = pipe.run(source)[ids[-1]].output
    # วางทั้งงานลงงานว่าง ได้ผลเดิม
    copy = Pipeline()
    new = copy.paste(pipe.pick(ids), 0)
    got = copy.run(source)[new[-1]].output
    assert (got.result, got.objects, (got.image == want.image).all()) == (want.result, want.objects, True)
    # ข้ามขั้นที่ไม่ได้เลือก สายต่อถึงกันเหมือนลบขั้นนั้น
    part = pipe.pick([ids[0], ids[2]])
    assert [s.block_id for s in part.steps] == ["grayscale", "threshold"] and part.wire(1, "image") == part.steps[0].id
    # แทรกกลาง ขั้นถัดไปต่อจากขั้นที่วาง และไม่แตะงานที่คัดลอกมา
    before = json.dumps(part.to_dict())
    new = pipe.paste(part, 1)
    assert pipe.wire(1, "image") == ids[0] and pipe.wire(3, "image") == new[-1] and json.dumps(part.to_dict()) == before
    assert Pipeline.from_dict(json.loads(json.dumps(pipe.to_dict()))).to_dict() == pipe.to_dict()


def test_paste_keeps_branches():
    pipe = Pipeline()
    a, b, c = (pipe.add(n).id for n in ("grayscale", "blur", "threshold"))
    pipe.connect(c, "image", a)
    new = pipe.paste(pipe.pick([a, b, c]), 1)
    assert pipe.wire(1, "image") == a
    assert pipe.wire(2, "image") == pipe.wire(3, "image") == new[0], "กิ่งที่แยกจากขั้นเดียวกันยังแยกจากสำเนาของขั้นนั้น"


# ---------- แป้นไทย ----------
def test_thai_layout_key_events(app, win):  # noqa: F811
    build(win, "grayscale", "blur")
    focus(app, win.canvas.view)
    thai_press("D", CTRL)
    assert blocks(win) == ["grayscale", "blur", "blur"]
    thai_press("Z", CTRL)
    assert blocks(win) == ["grayscale", "blur"]
    thai_press("Z", CTRL | SHIFT)
    thai_press("A", CTRL)
    assert len(win.chosen()) == 3
    thai_press("C", CTRL)
    thai_press("V", CTRL)
    assert len(win.pipe.steps) == 6
    thai_press("X", CTRL)
    assert len(win.pipe.steps) == 3
    thai_press("T", CTRL)
    assert win.view_name == "list"
    thai_press("K", CTRL)
    assert win.add_box.isVisible()
    win.add_box.hide()


def test_thai_zoom_keys_from_every_place(app, win):  # noqa: F811
    """ปุ่ม = และ - ของแป้นไทยมาถึงเป็น ช และ ข รู้ได้จากรหัสปุ่มของ Windows เท่านั้น"""
    build(win, "grayscale", "threshold")
    wait(app, lambda: win.before.image is not None)
    for place in (win.canvas.view, win.before, win.panel.editors["value"].spin, win.panel.findChild(QSlider), win.canvas.palette_list, win.code, win.table):
        if place is win.code:
            win.tabs.setCurrentWidget(win.code)
        if place is win.table:
            win._saved = win._snapshot()
            win.load_example()
            wait(app, lambda: win.table.rowCount() == 8)
            win.tabs.setCurrentIndex(0)
        focus(app, place)
        view, before = win._zoom_target(), win._snapshot()
        for vk, letter, bigger in ((0xBB, "ช", True), (0xBD, "ข", False)):
            start = view.transform().m11()
            QApplication.sendEvent(place, QKeyEvent(QEvent.Type.KeyPress, ord(letter), CTRL, 0, vk, 0, letter))
            assert (view.transform().m11() > start) == bigger and view.transform().m11() != start, (place, letter)
        assert win._snapshot() == before


@pytest.mark.skipif(sys.platform != "win32", reason="ผังแป้นของ Windows")
def test_real_thai_keyboard_layout(tmp_path):
    """ส่ง WM_KEYDOWN ให้หน้าต่างจริงขณะใช้ผังแป้นเกษมณีของ Windows หน้าต่างอยู่นอกจอและไม่แย่งโฟกัสของเครื่อง"""
    here = Path(__file__).parent
    env = {**os.environ, "QT_QPA_PLATFORM": "windows", "PYTHONPATH": str(here.parent), "PYTHONUTF8": "1"}
    done = subprocess.run(
        [sys.executable, str(here / "thai_layout.py"), str(tmp_path / "settings")], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    if "NO THAI LAYOUT" in done.stdout:
        pytest.skip("เครื่องนี้ไม่มีผังแป้นไทย")
    assert done.stdout.startswith("OK"), done.stdout + done.stderr
