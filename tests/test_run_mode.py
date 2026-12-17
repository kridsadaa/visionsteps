"""โหมดตรวจงานในหน้าต่างจริง: ล็อกงาน สั่งตรวจ นับ บันทึก และออก"""

import csv
import json
import time

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from test_window import app, wait, win  # noqa: F401

from visionsteps import cameras, samples

CTRL = Qt.KeyboardModifier.ControlModifier


def settle_for(app, seconds=0.3):  # noqa: F811
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


@pytest.fixture
def running(app, win):  # noqa: F811
    """งานตัวอย่างนับแหวน (ภาพตัวอย่างได้ NG) ในโหมดตรวจงาน"""
    win.load_example()
    wait(app, lambda: win.verdict.text().startswith("NG"))
    win.run_action.setChecked(True)
    assert win.run_mode.active
    return win.run_mode


def inspect_once(app, run):  # noqa: F811
    before = run.counter.total
    assert run.trigger()
    wait(app, lambda: run.counter.total == before + 1)


def rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def test_job_without_judge_is_refused(app, win):  # noqa: F811
    win.add_step("grayscale")
    win.run_action.setChecked(True)
    assert not win.run_mode.active and not win.run_action.isChecked()
    assert "ตัดสิน OK / NG" in win.errors[0]
    assert win.left.isVisible() and win.actions_by_id["undo"].isEnabled()


def test_lock_blocks_every_edit(app, win, tmp_path):  # noqa: F811
    win.load_example()
    win._param("count_min", 2)  # มีประวัติเลิกทำไว้ลอง
    win.steps.setCurrentRow(0)
    assert win.copy_steps()
    job = tmp_path / "อื่น.vsteps"
    job.write_text(json.dumps(samples.example().to_dict()), encoding="utf-8")
    win.run_action.setChecked(True)
    run = win.run_mode
    assert run.active
    state, undo, redo = win._snapshot(), list(win._undo), list(win._redo)

    assert not win.left.isVisible() and not win.right.isVisible() and not win.left.isEnabled()
    for name in ("undo", "paste", "delete_step", "add_step", "toggle_step", "open_job", "new_job"):
        assert not win.actions_by_id[name].isEnabled(), name
    assert not win.example_action.isEnabled()
    # ทางตรงทุกทาง ถึงปุ่มจะหลุดมาได้ก็ต้องไม่แก้
    win.add_step("blur")
    win.delete_step()
    win.move_step(-1)
    win.paste_steps()
    win.duplicate_steps()
    win.toggle_steps()
    win._param("count_min", 9)
    win._input("objects", "prev")
    win._canvas_edit(lambda pipe: pipe.add("blur") and None)
    win._travel(win._undo, win._redo)
    win.steps.item(0).setCheckState(Qt.CheckState.Unchecked)
    win._picked(10, 10)
    win._auto_values()
    for key, mod in ((Qt.Key.Key_V, CTRL), (Qt.Key.Key_Z, CTRL), (Qt.Key.Key_D, CTRL), (Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier), (Qt.Key.Key_K, CTRL)):
        QTest.keyClick(QApplication.focusWidget() or win, key, mod)
    win.open_files(str(job), "")
    assert "โหมดตรวจงาน" in win.errors[-1], "ลากไฟล์งานมาวางต้องบอกให้ออกจากโหมดก่อน"
    app.processEvents()
    assert win._snapshot() == state and win._undo == undo and win._redo == redo and win.run_mode.active

    win.run_action.setChecked(False)
    assert not run.active and win.left.isVisible() and win.right.isVisible() and win.left.isEnabled()
    assert win._undo == undo, "เข้าและออกจากโหมดต้องไม่ลงประวัติเลิกทำ"
    assert win.actions_by_id["undo"].isEnabled() and win.actions_by_id["paste"].isEnabled() and win.example_action.isEnabled()
    assert win.index == 0, "กลับมาเลือกขั้นเดิม"
    win.add_step("blur")
    assert win._snapshot() != state, "ออกแล้วแก้ได้ตามปกติ"


def test_one_trigger_is_one_count(app, running):  # noqa: F811
    w = running.win
    got = []
    w.worker.inspected.connect(lambda n, source, results: got.append(source))
    assert running.trigger()
    assert not running.trigger(), "ยังไม่ได้ผลครั้งก่อน ไม่สั่งซ้อน"
    wait(app, lambda: running.counter.total == 1)
    settle_for(app)  # ภาพเดิมถูกประมวลผลซ้ำได้ แต่ต้องไม่นับเพิ่ม
    assert (running.counter.total, running.counter.ng, running.counter.ok) == (1, 1, 0)
    assert len(got) == 1 and got[0] is w.source
    p = running.panel
    assert p.verdict.text() == "NG" and p.counts["total"].text() == "1" and p.counts["percent"].text() == "0.0"
    assert "ครั้งที่ 1" in p.when.text() and p.summary.text()


def test_space_inspects_except_in_number_fields(app, running):  # noqa: F811
    p = running.panel
    p.inspect.setFocus()
    QTest.keyClick(p.inspect, Qt.Key.Key_Space)
    wait(app, lambda: running.counter.total == 1)
    p.every.setFocus()
    QTest.keyClick(p.every, Qt.Key.Key_Space)
    settle_for(app)
    assert running.counter.total == 1 and running.pending is None


def test_timer_inspects_until_switched_off(app, running):  # noqa: F811
    running.panel.every.setValue(0.2)
    running.panel.auto.setChecked(True)
    wait(app, lambda: running.counter.total >= 3)
    running.panel.auto.setChecked(False)
    settle_for(app)
    total = running.counter.total
    settle_for(app, 0.5)
    assert running.counter.total == total and not running.timer.isActive()


def test_reset_asks_first(app, running, monkeypatch):  # noqa: F811
    inspect_once(app, running)
    answers = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]
    monkeypatch.setattr(QMessageBox, "question", lambda *a: answers.pop(0))
    running.panel.reset.click()
    assert running.counter.total == 1
    running.panel.reset.click()
    assert running.counter.total == 0 and running.panel.verdict.text() == "-" and running.panel.counts["ng"].text() == "0"


def test_logging_writes_csv_and_ng_images(app, running, tmp_path):  # noqa: F811
    running.set_log_folder(tmp_path)
    running.panel.images.setCurrentIndex(running.panel.images.findData("ng"))
    running.panel.logging.setChecked(True)
    path = running.log.path
    for _ in range(2):
        inspect_once(app, running)
    running.win.run_action.setChecked(False)  # ออกแล้วต้องปิดไฟล์
    assert running.log is None
    table = rows(path)
    assert [r[0] for r in table[1:]] == ["1", "2"] and {r[2] for r in table[1:]} == {"NG"}
    assert len(json.loads(table[1][5])) == int(table[1][3]) > 0
    saved = sorted(p.name for p in (tmp_path / f"{path.stem}_images").iterdir())
    assert saved == ["00001_NG.png", "00002_NG.png"]


def test_image_cap_is_shown(app, running, tmp_path):  # noqa: F811
    running.set_log_folder(tmp_path)
    running.panel.images.setCurrentIndex(running.panel.images.findData("all"))
    running.panel.cap.setValue(1)
    running.panel.logging.setChecked(True)
    for _ in range(2):
        inspect_once(app, running)
    wait(app, lambda: "ครบ 1 ภาพ" in running.panel.log_state.text())
    assert running.log.images == 1


def test_unwritable_folder_is_reported(app, running, tmp_path):  # noqa: F811
    blocked = tmp_path / "เป็นไฟล์"
    blocked.write_text("x")
    running.set_log_folder(blocked)
    running.panel.logging.setChecked(True)
    assert running.log is None and not running.panel.logging.isChecked()
    assert "บันทึกผลลงโฟลเดอร์นี้ไม่ได้" in running.win.errors[-1]
    inspect_once(app, running)  # ยังตรวจได้


def test_nothing_is_written_without_logging(app, running, tmp_path, monkeypatch):  # noqa: F811
    folder = tmp_path / "log"
    folder.mkdir()
    monkeypatch.chdir(folder)
    running.set_log_folder(folder)
    inspect_once(app, running)
    assert not list(folder.iterdir())


def test_changed_image_drops_the_pending_inspection(app, running):  # noqa: F811
    w = running.win
    with w.worker._cond:
        w.worker._ready = False  # หน้าจอยังไม่ได้แสดงผลครั้งก่อน เธรดประมวลผลจึงรอ
    assert running.trigger()
    w.load_image(samples.caps())
    assert running.pending is None and "ไม่นับ" in running.panel.status.text()
    w.worker.shown()
    settle_for(app)
    assert running.counter.total == 0
    inspect_once(app, running)


def test_close_during_run_mode(app, running, tmp_path):  # noqa: F811
    running.set_log_folder(tmp_path)
    running.panel.logging.setChecked(True)
    running.panel.auto.setChecked(True)
    log = running.log
    inspect_once(app, running)
    w = running.win
    w._saved = w._snapshot()
    w.close()
    assert not running.active and running.log is None and log._thread is None and not running.timer.isActive()
    assert w.worker.isFinished()
    assert len(rows(log.path)) >= 2
    log.path.rename(log.path.with_suffix(".old"))  # ไฟล์ปิดแล้วจริง


def test_opening_another_job_leaves_run_mode(app, running, tmp_path):  # noqa: F811
    inspect_once(app, running)
    job = tmp_path / "งาน.vsteps"
    job.write_text(json.dumps(samples.example().to_dict()), encoding="utf-8")
    running.win._load_job(str(job))
    assert not running.active and running.counter.total == 0 and running.win.left.isVisible()


def test_thai_layout_toggles_run_mode(app, win):  # noqa: F811
    win.load_example()
    win._steps_view().setFocus()
    app.processEvents()
    for active in (True, False):
        QTest.sendKeyEvent(QTest.KeyAction.Click, QApplication.focusWidget(), Qt.Key.Key_R, "พ", CTRL)
        app.processEvents()
        assert win.run_mode.active is active


class NumberedCamera:
    """ภาพแต่ละภาพมีเลขลำดับในสองพิกเซลแรก"""

    latest = 0

    def __init__(self, *_):
        self.n = 0

    def set(self, *_):
        return False

    def get(self, _prop):
        return -1

    def isOpened(self):
        return True

    def read(self):
        time.sleep(0.01)
        self.n += 1
        NumberedCamera.latest = self.n
        frame = np.zeros((90, 120, 3), np.uint8)
        frame[0, 0, 0], frame[0, 1, 0] = self.n & 255, self.n >> 8
        return True, frame

    def release(self):
        pass


def test_camera_inspects_a_frame_read_after_the_trigger(app, running, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cameras.cv2, "VideoCapture", NumberedCamera)
    w = running.win
    w.camera.setChecked(True)
    wait(app, lambda: running.camera == "live" and w.source.shape == (90, 120, 3))
    got = []
    w.worker.inspected.connect(lambda n, source, results: got.append(int(source[0, 0, 0]) + 256 * int(source[0, 1, 0])))
    for _ in range(3):
        asked = NumberedCamera.latest
        inspect_once(app, running)
        assert got[-1] > asked
    assert running.counter.total == 3 and len(got) == 3
    w._camera_state("lost")  # กล้องหลุด: ไม่สั่งตรวจ และบอกเหตุ
    assert not running.trigger() and "กล้องหลุด" in running.panel.status.text()
    w.camera.setChecked(False)
    wait(app, lambda: running.camera == "off")
    inspect_once(app, running)  # หยุดกล้องแล้วตรวจภาพล่าสุดได้
