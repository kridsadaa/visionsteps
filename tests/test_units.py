"""แปลงหน่วยเป็นมิลลิเมตร และการตัดสินด้วยขนาดจริง"""

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from test_parity import check
from test_window import app, wait, win  # noqa: F401

from visionsteps import samples
from visionsteps.blocks import BLOCKS
from visionsteps.blocks.base import StepError
from visionsteps.blocks.judge import NEED_MM
from visionsteps.engine import Pipeline
from visionsteps.export import to_python
from visionsteps.window import COLUMNS, table_columns

MM_KEYS = ("w_mm", "h_mm", "diameter_mm", "area_mm2")


def measured(*after, scale=0.125):
    """งานตัวอย่างของแหวนจนถึงขั้นหาและวัดวัตถุ แล้วต่อด้วยขั้นใน after"""
    pipe = samples.example()
    pipe.steps.pop()
    for block_id in after:
        pipe.add(block_id, {"mm_per_px": scale} if block_id == "units" else None)
    return pipe


def exported(pipe, source):
    scope = {"__name__": "exported"}
    exec(compile(to_python(pipe), "exported.py", "exec"), scope)
    return scope["process"](source.copy())


def test_units_last_adds_mm_and_keeps_pixels():
    pipe = measured("units")
    last = check(pipe, samples.washers())
    px = pipe.run(samples.washers())[pipe.steps[-2].id].output.objects
    assert len(last.objects) == 8
    for o, before in zip(last.objects, px, strict=True):
        assert {k: o[k] for k in before} == before  # ค่าพิกเซลเดิมยังอยู่ครบ
        assert o["w_mm"] == round(before["w"] * 0.125, 2)
        assert o["area_mm2"] == round(before["area"] * 0.125**2, 2)
        assert set(MM_KEYS) <= set(o) and "w_mm" not in before  # ไม่แก้ชิ้นของขั้นก่อนหน้า
    assert "1 px = 0.1250 มม." in last.note and "ระยะกล้อง" in last.note


def test_units_then_judge_in_mm():
    pipe = measured("units")
    pipe.add("judge", {"count_min": 8, "count_max": 8, "measure": "diameter_mm", "low": 13.75, "high": 16.25})
    last = check(pipe, samples.washers())
    assert last.result == "NG"
    assert sum(not 13.75 <= o["diameter_mm"] <= 16.25 for o in last.objects) == 1
    assert "มม." in last.note


@pytest.mark.parametrize("measure", ["diameter_mm", "w_mm", "h_mm", "area_mm2"])
def test_judge_in_mm_without_units_is_refused_everywhere(measure):
    pipe = measured("judge")
    pipe.steps[-1].params["measure"] = measure
    assert pipe.run(samples.washers())[pipe.steps[-1].id].error == NEED_MM
    with pytest.raises(StepError, match="แปลงหน่วย"):
        to_python(pipe)


def test_disabled_units_passes_objects_through():
    pipe = measured("units", "judge")
    judge = pipe.steps[-1]
    judge.params["measure"] = "w_mm"
    units = pipe.steps[-2]
    units.enabled = False
    assert pipe.run(samples.washers())[judge.id].error == NEED_MM  # ข้ามขั้นที่ปิด จึงไม่มีค่ามิลลิเมตร
    with pytest.raises(StepError):
        to_python(pipe)
    judge.params["measure"] = "w"
    judge.inputs["objects"] = units.id  # ต่อตรงกับขั้นที่ปิด ก็ได้ผลวัดก่อนขั้นนั้น
    plan = {p.step.id: p for p in pipe.plan()}
    assert plan[judge.id].refs["objects"] == pipe.steps[-3].id and not plan[judge.id].error
    check(pipe, samples.washers())


def test_removing_units_reconnects_the_judge():
    pipe = measured("units", "judge")
    contours, units, judge = pipe.steps[-3:]
    pipe.connect(judge.id, "objects", units.id)
    pipe.remove(pipe._index(units.id))
    assert judge.inputs["objects"] == "prev" and pipe.wire(pipe._index(judge.id), "objects") == contours.id
    check(pipe, samples.washers())


def test_two_units_steps_use_the_last_scale():
    pipe = measured("units", "units", "judge")
    pipe.steps[-2].params["mm_per_px"] = 0.5
    pipe.steps[-1].params["measure"] = "w_mm"
    last = check(pipe, samples.washers())
    assert all(o["w_mm"] == round(o["w"] * 0.5, 2) for o in last.objects)


def test_units_without_measuring_step():
    pipe = Pipeline()
    pipe.add("grayscale")
    s = pipe.add("units")
    assert "หาและวัดวัตถุ" in pipe.run(samples.washers())[s.id].error
    with pytest.raises(StepError):
        to_python(pipe)


def test_units_after_judge_keeps_the_verdict_in_export():
    """ผล OK/NG ที่ export มาจากขั้นตัดสิน เหมือนป้ายผลในโปรแกรม ไม่ใช่จากขั้นสุดท้าย"""
    pipe = samples.example()
    pipe.add("units")
    results = pipe.run(samples.washers())
    image, objects, result = exported(pipe, samples.washers())
    last = results[pipe.steps[-1].id].output
    np.testing.assert_array_equal(image, last.image)
    assert objects == last.objects and set(MM_KEYS) <= set(objects[0])
    assert result == results[pipe.steps[-2].id].output.result == "NG"


def test_reference_button_sets_scale_from_largest_piece():
    pipe = measured("units")
    units = pipe.steps[-1]
    units.params.update(ref_mm=15.0, ref_by="diameter")
    out = pipe.run(samples.washers())[units.id].output
    largest = max(out.objects, key=lambda o: o["area"])
    values = units.block.action(out, units.params)
    assert values == {"mm_per_px": round(15.0 / largest["diameter"], 4)}
    units.params.update(values)
    out = pipe.run(samples.washers())[units.id].output
    largest = max(out.objects, key=lambda o: o["area"])
    assert abs(largest["diameter_mm"] - 15.0) < 0.01
    assert f"ชิ้นที่ {out.objects.index(largest) + 1} (ใหญ่สุด)" in out.note
    units.params["ref_by"] = "w"
    assert units.block.action(out, units.params) == {"mm_per_px": round(15.0 / largest["w"], 4)}


def test_reference_button_needs_objects():
    units = BLOCKS["units"]
    p = units.clean({})
    out = units.run({"image": np.zeros((5, 5, 3), np.uint8), "objects": []}, p)
    assert units.action(out, p) is None and out.objects == []
    assert "ค่าเริ่มต้น" in out.note


def test_scale_keeps_four_decimals_and_file_round_trip():
    block = BLOCKS["units"]
    assert block.clean({"mm_per_px": 0.012345})["mm_per_px"] == 0.0123
    assert block.clean({"mm_per_px": 0})["mm_per_px"] == 0.0001
    pipe = measured("units", "judge")
    pipe.steps[-1].params["measure"] = "area_mm2"
    again = Pipeline.from_dict(json.loads(json.dumps(pipe.to_dict())))
    assert again.to_dict() == pipe.to_dict()


def test_insert_units_on_objects_wire():
    pipe = measured("judge")
    contours, judge = pipe.steps[-2:]
    pipe.connect(judge.id, "objects", contours.id)
    assert pipe.insert_refusal("units", judge.id, "objects") == ""
    assert pipe.insert_refusal("blur", judge.id, "objects")  # ขั้นภาพยังแทรกบนสายผลวัดไม่ได้
    units = pipe.insert("units", judge.id, "objects")
    assert [s.id for s in pipe.steps[-3:]] == [contours.id, units.id, judge.id]
    plan = {p.step.id: p for p in pipe.plan()}
    assert plan[units.id].refs["objects"] == contours.id and plan[judge.id].refs["objects"] == units.id
    judge.params["measure"] = "h_mm"
    check(pipe, samples.washers())


def test_refusal_mentions_measuring_steps():
    pipe = measured("judge")
    assert "ผลวัด" in pipe.refusal(pipe.steps[-1].id, "objects", pipe.steps[0].id)
    assert pipe.refusal(pipe.steps[-1].id, "objects", pipe.steps[-2].id) == ""


def test_table_columns_follow_object_keys():
    old = table_columns([{"x": 1, "y": 2, "w": 3, "h": 4, "area": 5.0, "diameter": 6.0}])
    assert old == COLUMNS[:6]
    mm = table_columns([{**dict.fromkeys(("x", "y", "w", "h", "area", "diameter"), 1), **dict.fromkeys(MM_KEYS, 1)}])
    assert [c[0] for c in mm] == ["x", "y", "w", "h", "area", "diameter", *MM_KEYS]
    assert [c[2] for c in mm[6:]] == ["มม.", "มม.", "มม.", "มม.²"]
    text = table_columns([{"text": "AB12", "x": 1, "y": 1, "w": 1, "h": 1}])
    assert [c[:2] for c in text] == [("x", "x"), ("y", "y"), ("w", "กว้าง"), ("h", "สูง"), ("text", "ข้อความ")]


def test_window_table_and_reference_button(app, win):  # noqa: F811
    win.load_example()
    wait(app, lambda: win.verdict.text().startswith("NG"))
    assert win.table.columnCount() == 6
    win.steps.setCurrentRow(4)
    win.add_step("units")
    wait(app, lambda: win.table.columnCount() == 10)
    headers = [win.table.horizontalHeaderItem(c).text() for c in range(10)]
    assert headers[6:] == ["กว้าง\nมม.", "สูง\nมม.", "Ø\nมม.", "พื้นที่\nมม.²"]
    assert win.table.horizontalHeaderItem(8).toolTip() == "เส้นผ่านศูนย์กลาง หน่วย มม."
    units = win.pipe.steps[win.index]
    assert units.block_id == "units" and win.panel.action.isEnabled()
    win.panel.editors["ref_mm"].spin.setValue(15.0)
    wait(app, lambda: units.params["ref_mm"] == 15.0)
    win.panel.action.click()
    wait(app, lambda: units.params["mm_per_px"] != 0.1)
    assert win.panel.editors["mm_per_px"].spin.text().replace(",", ".") == f"{units.params['mm_per_px']:.4f}"
