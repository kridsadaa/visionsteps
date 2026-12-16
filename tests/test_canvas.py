"""ผังขั้นตอน ทดสอบด้วยเหตุการณ์เมาส์จริงผ่านหน้าต่างหลัก"""

import copy
import json
import os
import random
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_parity import check
from test_window import FakeCamera, app, wait, win  # noqa: F401

from visionsteps import cameras, samples
from visionsteps import canvas as canvas_module
from visionsteps.blocks import BLOCKS
from visionsteps.blocks.base import StepError
from visionsteps.engine import SOURCE, Pipeline
from visionsteps.window import MainWindow, settings

LEFT = Qt.MouseButton.LeftButton


# ---------- ตัวช่วยเมาส์ ----------
def screen(win, at: QPointF) -> QPoint:  # noqa: F811
    return win.canvas.view.mapFromScene(at)


def socket(win, sid, key, side="inputs"):  # noqa: F811
    return getattr(win.canvas.scene.nodes[sid], side)[key].scene_pos()


def body(win, sid):  # noqa: F811
    node = win.canvas.scene.nodes[sid]
    return node.mapToScene(QPointF(40, node.top + 30))


def drag(win, start, end, modifier=Qt.KeyboardModifier.NoModifier):  # noqa: F811
    """ลากด้วยปุ่มซ้าย start และ end เป็นพิกัดบนผัง"""
    port = win.canvas.view.viewport()
    a, b = screen(win, start), screen(win, end)
    assert port.rect().contains(a) and port.rect().contains(b), "จุดที่ลากต้องอยู่ในจอ"
    QTest.mousePress(port, LEFT, modifier, a)
    for i in range(1, 6):
        QTest.mouseMove(port, a + (b - a) * i / 5)
    QTest.mouseRelease(port, LEFT, modifier, b)


def palette_drag(win, block_id, at):  # noqa: F811
    palette = win.canvas.palette_list
    item = palette.item(list(BLOCKS).index(block_id))
    palette.scrollToItem(item)
    start = palette.visualItemRect(item).center()
    port = palette.viewport()
    end = port.mapFromGlobal(win.canvas.view.viewport().mapToGlobal(screen(win, at)))
    QTest.mousePress(port, LEFT, Qt.KeyboardModifier.NoModifier, start)
    for i in range(1, 6):
        QTest.mouseMove(port, start + (end - start) * i / 5)
    QTest.mouseRelease(port, LEFT, Qt.KeyboardModifier.NoModifier, end)


def wires(win):  # noqa: F811
    """สายที่วาดบนผัง {(ปลายทาง, ช่อง): ต้นทาง}"""
    return {w.key: w.start.node.step_id for w in win.canvas.scene.wires if not w.auto}


def agree(win):  # noqa: F811
    """รายการ ผัง และงาน ต้องตรงกัน"""
    nodes = win.canvas.scene.nodes
    assert set(nodes) == {SOURCE} | {s.id for s in win.pipe.steps}
    assert win.steps.count() == len(win.pipe.steps)
    for i, step in enumerate(win.pipe.steps):
        node = nodes[step.id]
        assert node.number == i + 1 and node.enabled == step.enabled
        assert win.steps.item(i).text().startswith(f"{i + 1}. {step.block.name}")
        assert (win.steps.item(i).checkState() == Qt.CheckState.Checked) == step.enabled
        for port in step.block.ports:
            ref = win.pipe.wire(i, port.key)
            assert wires(win).get((step.id, port.key)) == (None if ref == "auto" else ref)
    assert win.canvas.current == (SOURCE if win.index is None else win.pipe.steps[win.index].id)
    assert win.canvas.pipe is win.pipe


def add(win, *blocks):  # noqa: F811
    for b in blocks:
        win.add_step(b)
    return [s.id for s in win.pipe.steps]


# ---------- หน้าจอ ----------
def test_double_click_adds_after_the_selected_step(app, win):  # noqa: F811
    palette = win.canvas.palette_list
    for block in ("grayscale", "threshold"):
        spot = palette.visualItemRect(palette.item(list(BLOCKS).index(block))).center()
        QTest.mouseClick(palette.viewport(), LEFT, pos=spot)
        QTest.mouseDClick(palette.viewport(), LEFT, pos=spot)
    assert [s.block_id for s in win.pipe.steps] == ["grayscale", "threshold"]
    agree(win)
    QTest.mouseClick(win.canvas.view.viewport(), LEFT, pos=screen(win, body(win, SOURCE)))
    assert win.index is None and win.canvas.current == SOURCE
    win.canvas.add_after("blur")
    assert [s.block_id for s in win.pipe.steps] == ["blur", "grayscale", "threshold"]
    agree(win)


def test_drop_on_empty_space_continues_from_the_result(app, win):  # noqa: F811
    a, = add(win, "grayscale")
    palette_drag(win, "blur", QPointF(110, 240))
    new = win.pipe.steps[1]
    assert new.block_id == "blur" and wires(win)[new.id, "image"] == a and win.index == 1
    assert abs(new.pos[0]) <= 20 and abs(new.pos[1] - 206) <= 20
    agree(win)
    win.undo_action.trigger()
    assert len(win.pipe.steps) == 1 and win.pipe.steps[0].pos is None
    agree(win)


def test_drop_outside_the_canvas_does_nothing(app, win):  # noqa: F811
    before = win._snapshot()
    palette = win.canvas.palette_list
    QTest.mousePress(palette.viewport(), LEFT, pos=QPoint(20, 20))
    QTest.mouseMove(palette.viewport(), QPoint(30, 90))
    QTest.mouseRelease(palette.viewport(), LEFT, pos=QPoint(30, 90))
    assert win._snapshot() == before and not win._undo


def test_drop_on_wire_inserts(app, win):  # noqa: F811
    a, b = add(win, "grayscale", "threshold")
    path = next(w for w in win.canvas.scene.wires if w.key == (b, "image")).path
    palette_drag(win, "blur", path.pointAtPercent(0.5) + QPointF(30, 0))  # ไม่ต้องเล็งตรงเส้น
    assert [s.block_id for s in win.pipe.steps] == ["grayscale", "blur", "threshold"]
    new = win.pipe.steps[1].id
    assert wires(win)[new, "image"] == a and wires(win)[b, "image"] == new
    agree(win)
    win.undo_action.trigger()
    assert [s.id for s in win.pipe.steps] == [a, b]
    agree(win)


def test_drop_on_wire_is_refused_when_it_cannot_work(app, win):  # noqa: F811
    a, b = add(win, "grayscale", "threshold")
    path = next(w for w in win.canvas.scene.wires if w.key == (b, "image")).path
    undo = len(win._undo)
    palette_drag(win, "judge", path.pointAtPercent(0.5))
    assert [s.id for s in win.pipe.steps] == [a, b] and len(win._undo) == undo
    assert "หาและวัดวัตถุ" in win.canvas.note.text() and not win.canvas.note.isHidden()


def test_move_is_one_undo_and_survives_saving(app, win, tmp_path, monkeypatch):  # noqa: F811
    a, b = add(win, "grayscale", "blur")
    undo = len(win._undo)
    start = win.canvas.scene.nodes[b].pos()
    drag(win, body(win, b), body(win, b) + QPointF(33, 61))
    moved = win.canvas.scene.nodes[b].pos()
    assert moved != start and moved.x() % 20 == moved.y() % 20 == 0
    assert len(win._undo) == undo + 1 and win.pipe.steps[1].pos == moved.toTuple()
    agree(win)
    path = tmp_path / "ผัง.vsteps"
    monkeypatch.setattr("visionsteps.window.QFileDialog.getSaveFileName", lambda *a: (str(path), ""))
    monkeypatch.setattr("visionsteps.window.QFileDialog.getOpenFileName", lambda *a: (str(path), ""))
    assert win.save_job()
    win.undo_action.trigger()
    assert win.canvas.scene.nodes[b].pos() == start
    win.redo_action.trigger()
    assert win.canvas.scene.nodes[b].pos() == moved
    win._replace(Pipeline(), None)
    win.open_job()
    assert win.canvas.scene.nodes[b].pos() == moved and not win.windowTitle().startswith("ผัง*")
    win.canvas.arrange_button.click()
    assert win.canvas.scene.nodes[b].pos() == start
    agree(win)


def test_clicking_a_node_selects_the_step(app, win):  # noqa: F811
    a, b = add(win, "grayscale", "threshold")
    wait(app, lambda: b in win.results)
    undo = len(win._undo)
    QTest.mouseClick(win.canvas.view.viewport(), LEFT, pos=screen(win, body(win, a)))
    assert win.index == 0 and win.after.image is win.results[a].output.image
    win.steps.setCurrentRow(1)
    assert win.canvas.chosen() == [b] and len(win._undo) == undo
    agree(win)


@pytest.mark.parametrize("backwards", [False, True])
def test_connect_by_dragging(app, win, backwards):  # noqa: F811
    a, b, c = add(win, "grayscale", "blur", "threshold")
    ends = [socket(win, a, "image", "outputs"), socket(win, c, "image")]
    undo = len(win._undo)
    drag(win, *(ends[::-1] if backwards else ends))
    assert wires(win)[c, "image"] == a and wires(win)[b, "image"] == a
    assert len(win._undo) == undo + 1
    agree(win)
    win.undo_action.trigger()
    assert wires(win)[c, "image"] == b
    agree(win)


def test_dropping_a_wire_on_the_body_is_enough(app, win):  # noqa: F811
    a, b, c = add(win, "grayscale", "blur", "threshold")
    drag(win, socket(win, SOURCE, "image", "outputs"), body(win, c))
    assert wires(win)[c, "image"] == SOURCE


def test_cycle_is_refused_with_a_reason(app, win):  # noqa: F811
    a, b, c = add(win, "grayscale", "blur", "threshold")
    before, undo = win._snapshot(), len(win._undo)
    port = win.canvas.view.viewport()
    QTest.mousePress(port, LEFT, pos=screen(win, socket(win, b, "image", "outputs")))
    QTest.mouseMove(port, screen(win, socket(win, a, "image")))
    valid = {(n.step_id, s.key) for n in win.canvas.scene.nodes.values() for s in n.sockets() if s.valid}
    assert valid == {(c, "image")}
    QTest.mouseRelease(port, LEFT, pos=screen(win, socket(win, a, "image")))
    assert win._snapshot() == before and len(win._undo) == undo
    assert "วน" in win.canvas.note.text() and not win.canvas.note.isHidden()
    assert not any(s.valid for n in win.canvas.scene.nodes.values() for s in n.sockets())
    agree(win)


def test_kinds_do_not_mix(app, win):  # noqa: F811
    win.load_example()
    c, j = win.pipe.steps[4].id, win.pipe.steps[5].id
    before = win._snapshot()
    win.canvas.view.show_all()
    drag(win, socket(win, c, "image", "outputs"), socket(win, j, "objects"))
    assert win._snapshot() == before and "ผลวัด" in win.canvas.note.text()
    drag(win, socket(win, SOURCE, "image", "outputs"), socket(win, j, "objects"))
    assert win._snapshot() == before and "หาและวัดวัตถุ" in win.canvas.note.text()


def test_select_many_then_delete_and_undo(app, win):  # noqa: F811
    a, b, c, d = add(win, "grayscale", "blur", "threshold", "morphology")
    win.canvas.view.show_all()
    port = win.canvas.view.viewport()
    QTest.mouseClick(port, LEFT, pos=screen(win, body(win, b)))
    QTest.mouseClick(port, LEFT, Qt.KeyboardModifier.ControlModifier, screen(win, body(win, c)))
    assert win.canvas.chosen() == [b, c]
    undo = len(win._undo)
    QTest.keyClick(win.canvas.view, Qt.Key.Key_Delete)
    assert [s.id for s in win.pipe.steps] == [a, d] and wires(win)[d, "image"] == a
    assert len(win._undo) == undo + 1
    agree(win)
    win.undo_action.trigger()
    assert [s.id for s in win.pipe.steps] == [a, b, c, d]
    agree(win)


def test_shift_drag_selects_and_group_moves_once(app, win):  # noqa: F811
    a, b = add(win, "grayscale", "blur")
    nodes = win.canvas.scene.nodes
    drag(win, nodes[a].pos() + QPointF(-20, -10), nodes[b].pos() + QPointF(200, 60), Qt.KeyboardModifier.ShiftModifier)
    assert win.canvas.chosen() == [a, b]
    gap, undo = nodes[b].pos() - nodes[a].pos(), len(win._undo)
    drag(win, body(win, a), body(win, a) + QPointF(40, 20))
    assert nodes[b].pos() - nodes[a].pos() == gap and len(win._undo) == undo + 1
    agree(win)


def test_checkbox_menu_and_final(app, win):  # noqa: F811
    a, b = add(win, "grayscale", "blur")
    node = win.canvas.scene.nodes[b]
    QTest.mouseClick(win.canvas.view.viewport(), LEFT, pos=screen(win, node.mapToScene(node.check_rect().center())))
    assert not win.pipe.steps[1].enabled and node.state_text() == "○ ปิดอยู่"
    assert win.canvas.scene.nodes[a].final and not node.final
    agree(win)

    def act(text, sid):
        menu = win.canvas.menu_at(body(win, sid))
        action = next(x for x in menu.actions() if x.text() == text)
        assert action.isEnabled()
        action.trigger()

    act("เปิดใช้", b)
    assert win.pipe.steps[1].enabled
    win.canvas.add_at("threshold", (260.0, 200.0))
    c = win.pipe.steps[2].id
    win.canvas._connect(c, "image", a)
    assert win.canvas.scene.nodes[c].final
    win.canvas.view.show_all()
    act("ใช้เป็นผลของงาน", b)
    assert [s.id for s in win.pipe.steps] == [a, c, b] and win.canvas.scene.nodes[b].final
    agree(win)
    act("ลบขั้นตอน", b)
    agree(win)


def test_pan_and_zoom_do_not_edit(app, win):  # noqa: F811
    add(win, "grayscale")
    before, undo, port = win._snapshot(), len(win._undo), win.canvas.view.viewport()
    old = screen(win, QPointF(0, 0))
    QTest.mousePress(port, LEFT, pos=QPoint(8, 8))
    QTest.mouseMove(port, QPoint(40, 60))
    QTest.mouseRelease(port, LEFT, pos=QPoint(40, 60))
    assert screen(win, QPointF(0, 0)) - old == QPoint(32, 52)
    center = QPointF(port.rect().center())
    zoom = win.canvas.view.transform().m11()
    wheel = QWheelEvent(center, port.mapToGlobal(center), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(port, wheel)
    assert win.canvas.view.transform().m11() > zoom
    assert win._snapshot() == before and len(win._undo) == undo and win.index == 0


def test_view_choice_is_remembered(app, win):  # noqa: F811
    assert win.view_name == "canvas" and win.canvas.isVisible() and not win.steps.isVisible()
    QTest.mouseClick(win.view_buttons["list"], LEFT)
    assert win.steps.isVisible() and settings().value("steps_view") == "list"
    again = MainWindow()
    assert again.view_name == "list" and again.view_buttons["list"].isChecked()
    again.worker.stop()
    win.add_step("blur")
    win.show_view("canvas")
    agree(win)


def test_list_edits_reach_the_canvas(app, win):  # noqa: F811
    a, b, c = add(win, "grayscale", "blur", "threshold")
    drag(win, body(win, c), body(win, c) + QPointF(20, 20))
    win.move_step(-1)
    assert wires(win) == {(a, "image"): SOURCE, (c, "image"): a, (b, "image"): c}
    agree(win)
    win.add_step("morphology")
    assert all(s.pos for s in win.pipe.steps)
    rects = [canvas_module.node_rect(s) for s in win.pipe.steps]
    assert not any(p.intersects(q) for i, p in enumerate(rects) for q in rects[i + 1:])
    win.steps.item(0).setCheckState(Qt.CheckState.Unchecked)
    agree(win)


def test_live_camera_thumbnails_are_capped(app, win, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cameras.cv2, "VideoCapture", FakeCamera)
    monkeypatch.setattr(FakeCamera, "works", True)
    add(win, "blur")
    made, frames = [], []
    real = canvas_module.to_pixmap
    monkeypatch.setattr(canvas_module, "to_pixmap", lambda image: made.append(image.shape) or real(image))
    win.worker.done.connect(lambda *a: frames.append(1))
    start = time.monotonic()
    win.camera.setChecked(True)
    wait(app, lambda: len(frames) > 60 and time.monotonic() - start > 0.8)
    rounds = (time.monotonic() - start) * 1000 / canvas_module.THUMB_EVERY_MS + 1
    assert 2 <= len(made) <= 2 * rounds, "สองขั้น อัปเดตไม่เกินรอบละหนึ่งครั้ง"
    win.camera.setChecked(False)
    made.clear()
    win.show_view("list")
    win.load_image(samples.caps())
    wait(app, lambda: win.source.shape == (600, 800, 3))
    QTest.qWait(300)
    assert not made, "ผังที่ซ่อนอยู่ต้องไม่สร้างภาพย่อ"
    win.show_view("canvas")
    assert made


# ---------- engine ----------
def linear(*blocks):
    pipe = Pipeline()
    return pipe, [pipe.add(b).id for b in blocks]


def all_wires(pipe):
    return {(s.id, p.key): pipe.wire(i, p.key) for i, s in enumerate(pipe.steps) for p in s.block.ports}


def test_bad_positions_are_ignored():
    pipe, _ = linear("blur", "blur", "blur")
    good = pipe.to_dict()
    for bad in ([float("nan"), 0], [float("inf"), 0], [10 ** 400, 0], [True, 0], ["1", 2], [1], "ab", {"x": 1}, None, 5):
        data = json.loads(json.dumps(good))
        data["steps"][0]["pos"] = data["source_pos"] = bad
        data["steps"][1]["pos"] = [20, 40]
        again = Pipeline.from_dict(data)
        assert again.steps[0].pos is None and again.source_pos is None and again.steps[1].pos == (20.0, 40.0)
        canvas_module.settle(again)
        assert all(s.pos for s in again.steps)
        json.dumps(again.to_dict(), allow_nan=False)
    assert "pos" not in good["steps"][0] and "source_pos" not in good


def test_old_jobs_are_laid_out_top_to_bottom():
    pipe = samples.example()
    where = canvas_module.positions(pipe)
    ys = [where[SOURCE][1]] + [where[s.id][1] for s in pipe.steps]
    assert ys == sorted(set(ys)) and {x for x, _ in where.values()} == {0.0}
    assert all(s.pos is None for s in pipe.steps)


def test_connect_reorders_without_changing_other_wires():
    pipe, (a, b, c) = linear("grayscale", "blur", "threshold")
    pipe.connect(c, "image", a)
    d = pipe.add("roi").id
    pipe.connect(d, "image", SOURCE)
    pipe.connect(a, "image", d)
    assert [s.id for s in pipe.steps].index(d) < [s.id for s in pipe.steps].index(a)
    assert all_wires(pipe) == {(a, "image"): d, (b, "image"): a, (c, "image"): a, (d, "image"): SOURCE}


def test_auto_drawing_follows_a_new_crop():
    """เสียบ ROI เข้าต้นสาย ภาพที่วาดผลต้องถูกตัดตาม ไม่ค้างที่ภาพเต็ม"""
    pipe = samples.example()
    first, last = pipe.steps[0].id, pipe.steps[-1].id
    roi = pipe.add("roi").id
    pipe.connect(roi, "image", SOURCE)
    pipe.connect(first, "image", roi)
    pipe.set_final(last)
    check(pipe, samples.washers())


def test_wrong_wires_are_refused():
    pipe = samples.example()
    ids = [s.id for s in pipe.steps]
    before = pipe.to_dict()
    for args in [(ids[0], "image", ids[2]), (ids[0], "image", ids[0]), (ids[5], "objects", SOURCE), (ids[5], "objects", ids[1]),
                 (ids[0], "draw_on", SOURCE), (ids[1], "image", 99), (ids[1], "image", "prev")]:
        with pytest.raises(StepError):
            pipe.connect(*args)
    assert pipe.to_dict() == before


def test_removing_the_middle_joins_its_neighbours():
    pipe, (a, b, c, d) = linear("grayscale", "blur", "threshold", "morphology")
    pipe.connect(c, "image", a)
    pipe.connect(d, "image", c)
    pipe.remove([s.id for s in pipe.steps].index(c))
    assert all_wires(pipe)[d, "image"] == a


def test_removing_the_result_keeps_its_branch_as_the_result():
    pipe, (a, b) = linear("grayscale", "blur")
    side = pipe.add("hsv_range").id
    pipe.connect(side, "image", SOURCE)
    last = pipe.add("threshold").id
    pipe.connect(last, "image", b)
    pipe.remove(3)
    assert pipe.steps[-1].id == b and all_wires(pipe)[side, "image"] == SOURCE


def branching() -> Pipeline:
    """สองกิ่งจากภาพต้นฉบับ มารวมกันที่การวาดผล"""
    pipe, (gray, mask, clean, found, judge) = linear("grayscale", "threshold", "morphology", "contours", "judge")
    pipe.steps[1].params["invert"] = True
    soft = pipe.add("blur").id
    pipe.connect(soft, "image", SOURCE)
    pipe.connect(found, "draw_on", soft)
    assert pipe.steps[-1].id == judge
    return pipe


def test_branching_job_exports_the_same_result():
    pipe = branching()
    last = check(pipe, samples.washers())
    assert len(last.objects) == 8
    check(Pipeline.from_dict(json.loads(json.dumps(pipe.to_dict()))), samples.washers())


def test_branching_job_in_the_window(app, win):  # noqa: F811
    win._replace(branching(), None)
    agree(win)
    wait(app, lambda: len(win.results) == 6)
    expected = win.pipe.run(win.source)[win.pipe.steps[-1].id].output.image
    np.testing.assert_array_equal(win.after.image, expected)


def upstream(pipe, step_id) -> set:
    """ทุกขั้นที่อยู่ต้นน้ำ รวมภาพที่ส่งผ่านขั้น "ตัดสิน" ที่ปิดอยู่"""
    todo, seen = [step_id], set()
    while todo:
        at = todo.pop()
        if type(at) is int and at not in seen:
            seen.add(at)
            i = pipe._index(at)
            todo += [pipe.wire(i, key) for key in {"image", *(p.key for p in pipe.steps[i].block.ports)}]
    return seen


@pytest.mark.parametrize("seed", range(40))
def test_random_edits_keep_the_graph_sound(seed):
    """แก้สุ่ม: สายอื่นไม่เปลี่ยน ลำดับถูกต้อง ไฟล์อ่านกลับได้ และ export ตรงเมื่อไม่มีข้อผิดพลาด"""
    rng, pipe, source = random.Random(seed), Pipeline(), samples.washers()[::4, ::4].copy()
    blocks = ["grayscale", "blur", "threshold", "morphology", "contours", "judge", "roi"]
    for _ in range(30):
        n = len(pipe.steps)
        action = rng.choice(["add", "add", "connect", "connect", "connect", "insert", "remove", "final", "toggle", "move"])
        if action == "add" or n < 3:
            pipe.add(rng.choice(blocks), at=rng.randint(0, n))
            continue
        step = rng.choice(pipe.steps)
        port = rng.choice(step.block.ports)
        before, on = all_wires(pipe), {p.step.id: p.refs for p in pipe.plan() if not p.error}
        if action == "connect":
            ref = rng.choice([SOURCE, *(s.id for s in pipe.steps)])
            if not pipe.refusal(step.id, port.key, ref):
                old = copy.deepcopy(pipe)
                pipe.connect(step.id, port.key, ref)
                after = all_wires(pipe)
                assert after[step.id, port.key] == ref
                assert {k for k, v in before.items() if v is not None and after[k] != v} <= {(step.id, port.key)}
                for p in pipe.plan():  # ขั้นที่ไม่ได้อยู่ปลายน้ำต้องได้ภาพจากที่เดิม
                    if p.step.id in on and step.id not in upstream(old, p.step.id) | upstream(pipe, p.step.id):
                        assert p.refs == on[p.step.id]
        elif action == "insert":
            block = rng.choice(blocks)
            if not pipe.insert_refusal(block, step.id, port.key):
                new = pipe.insert(block, step.id, port.key).id
                after = all_wires(pipe)
                assert after[step.id, port.key] == new
                assert {k for k, v in before.items() if v is not None and after[k] != v} <= {(step.id, port.key)}
        elif action == "final" and not pipe.final_refusal(step.id):
            pipe.set_final(step.id)
            assert pipe.steps[-1] is step
            after = all_wires(pipe)
            assert all(after[k] == v for k, v in before.items() if v is not None)
        elif action == "remove":
            pipe.remove(pipe.steps.index(step))
        elif action == "toggle":
            step.enabled = not step.enabled
        elif action == "move":
            pipe.move(pipe.steps.index(step), rng.choice([-1, 1]))
        order = {s.id: i for i, s in enumerate(pipe.steps)}
        for (sid, _), ref in all_wires(pipe).items():
            assert ref in (SOURCE, "auto", None) or order[ref] < order[sid]
        assert Pipeline.from_dict(json.loads(json.dumps(pipe.to_dict()))).to_dict() == pipe.to_dict()
        where = canvas_module.auto_layout(pipe)
        assert len(set(where.values())) == len(where)
        results = pipe.run(source)
        if results and not any(r.error for r in results.values()):
            from visionsteps.export import to_python
            scope = {"__name__": "exported"}
            exec(to_python(pipe), scope)
            np.testing.assert_array_equal(scope["process"](source.copy())[0], list(results.values())[-1].output.image)
