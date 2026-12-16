"""ลากไฟล์มาวาง จำขนาดหน้าต่าง และข้อความตอนยังไม่มีผล"""

import json

import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from test_window import app, wait, win  # noqa: F401

from visionsteps import samples
from visionsteps.engine import SOURCE
from visionsteps.imagefile import write_png
from visionsteps.window import MainWindow, settings


def drop(window, paths, at=None, text=""):
    """ลากไฟล์จากนอกโปรแกรมมาวางเหนือ at (ส่วนใดก็ได้ของหน้าต่าง) คืนว่ารับหรือไม่"""
    data = QMimeData()
    if paths:
        data.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    if text:
        data.setText(text)
    args = Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(QPoint(5, 5), *args)
    enter.ignore()
    QApplication.sendEvent(at or window, enter)
    if enter.isAccepted():
        QApplication.sendEvent(window, QDropEvent(QPointF(5, 5), *args))
    return enter.isAccepted()


def test_drop_files_anywhere(app, win, tmp_path):  # noqa: F811
    picture, job, other = tmp_path / "ฝา.PNG", tmp_path / "งานนับ.vsteps", tmp_path / "อ่าน.txt"
    write_png(picture, samples.caps())
    job.write_text(json.dumps(samples.example().to_dict()), encoding="utf-8")
    other.write_text("x")
    assert not drop(win, [other]) and not drop(win, [], text="ข้อความ") and not drop(win, [tmp_path])
    for part in (win, win.before.viewport(), win.canvas.view.viewport(), win.canvas.palette_list.viewport(), win.code.viewport(), win.panel):
        win.load_image(samples.washers())
        assert drop(win, [other, picture], part), part
        wait(app, lambda: (win.source[115, 115] == samples.caps()[115, 115]).all())
    assert drop(win, [picture, job])
    wait(app, lambda: len(win.pipe.steps) == 6)
    assert win.job_path == job and not win.errors
    job.write_text("{", encoding="utf-8")
    drop(win, [job])
    wait(app, lambda: win.errors)
    assert "เปิดงานไม่ได้" in win.errors[0] and len(win.pipe.steps) == 6


def test_drop_asks_before_discarding(app, win, tmp_path, monkeypatch):  # noqa: F811
    job = tmp_path / "a.vsteps"
    job.write_text(json.dumps(samples.example().to_dict()), encoding="utf-8")
    win.add_step("blur")
    asked = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: asked.append(box.text()))  # ปิดกล่อง = ยกเลิก
    drop(win, [job])
    wait(app, lambda: asked)
    app.processEvents()
    assert [s.block_id for s in win.pipe.steps] == ["blur"]


def reopen(win):  # noqa: F811
    win._saved = win._snapshot()
    win.close()
    again = MainWindow()
    again.show()
    QTest.qWait(20)
    return again


def test_layout_is_remembered(app, win):  # noqa: F811
    win.resize(1300, 700)
    win.split.setSizes([520, 500, 280])
    app.processEvents()
    canvas = win.split.sizes()
    win.show_view("list")
    win.center.setSizes([300, 300])
    app.processEvents()
    widths, center = win.split.sizes(), win.center.sizes()
    assert widths[0] < canvas[0] - 100, "รายการไม่ต้องกว้างเท่าผัง"
    again = reopen(win)
    try:
        assert again.view_name == "list" and again._widths["canvas"] == canvas
        assert again._widths["list"] == widths
        assert [int(v) for v in settings().value("results")] == center
        assert abs(again.center.sizes()[0] - again.center.sizes()[1]) < 20, "แบ่งครึ่งเหมือนเดิม"
    finally:
        again.close()


@pytest.mark.parametrize("bad", ["x", ["1", "x", "3"], [0, 0, 0], [-5, 4, 3], ""], ids=range(5))
def test_broken_layout_settings_are_ignored(app, win, bad):  # noqa: F811
    normal = win.split.sizes()
    for key in ("window", "widths_canvas", "widths_list", "images", "results"):
        settings().setValue(key, bad)
    broken = MainWindow()
    broken.show()
    app.processEvents()
    assert all(broken.split.sizes()) and all(broken.center.sizes()) and all(normal)
    broken.close()


def test_empty_and_measured_states(app, win):  # noqa: F811
    wait(app, lambda: win.verdict.text() == "ยังไม่วัด")
    assert win.rows.currentWidget() is win.no_rows and "หาและวัดวัตถุ" in win.no_rows.text()
    source = win.canvas.scene.nodes[SOURCE]
    assert not source.final
    bottom = win.canvas.view.mapFromScene(source.mapToScene(source.rect().bottomLeft())).y()
    assert win.canvas.hint.y() > bottom, "คำแนะนำต้องไม่ทับกล่องภาพต้นฉบับ"
    win.load_example()
    wait(app, lambda: win.verdict.text().startswith("NG"))
    assert win.rows.currentWidget() is win.table
    header = win.table.horizontalHeader()
    assert all(header.sectionSize(c) >= header.sectionSizeHint(c) for c in range(header.count())), "หัวตารางต้องไม่ถูกตัด"


def test_smallest_window_fits_a_small_screen(app, win):  # noqa: F811
    """1366×768 และ 1920×1080 ที่ 150% (1280×720) หักแถบงานและแถบชื่อแล้ว"""
    for view in ("canvas", "list"):
        win.show_view(view)
        app.processEvents()
        size = win.minimumSizeHint()
        assert size.width() <= 1280 and size.height() <= 640, (view, size)


def test_disabled_step_shows_the_image_passing_through(app, win):  # noqa: F811
    for name in ("grayscale", "threshold", "blur"):
        win.add_step(name)
    win.steps.setCurrentRow(1)
    win.toggle_steps()
    gray = win.pipe.steps[0].id
    wait(app, lambda: gray in win.results and win.pipe.steps[1].id not in win.results)
    assert win.before.image is win.after.image is win.results[gray].output.image
    assert "ปิดอยู่" in win.message.text() and win.before.tool == ""


def test_pixel_readout_clears_when_the_mouse_leaves(app, win):  # noqa: F811
    wait(app, lambda: win.before.image is not None)
    win.before.hovered.emit(5, 5)
    assert win.pixel.text()
    QApplication.sendEvent(win.before, QEvent(QEvent.Type.Leave))
    assert win.pixel.text() == ""
