import json

import numpy as np
import pytest

from visionsteps import samples
from visionsteps.blocks import BLOCKS
from visionsteps.blocks.base import StepError
from visionsteps.engine import Pipeline
from visionsteps.export import to_python


def test_round_trip():
    pipe = samples.example()
    pipe.steps[1].enabled = False
    again = Pipeline.from_dict(json.loads(json.dumps(pipe.to_dict())))
    assert again.to_dict() == pipe.to_dict()


@pytest.mark.parametrize("data", [
    None, {}, {"app": "VisionSteps", "version": 99, "steps": []},
    {"app": "VisionSteps", "version": 1, "steps": [{"id": 1, "block": "nope"}]},
    {"app": "VisionSteps", "version": 1, "steps": [{"id": 1, "block": "blur"}, {"id": 1, "block": "blur"}]},
])
def test_bad_files_are_refused(data):
    with pytest.raises(ValueError):
        Pipeline.from_dict(data)


def test_file_values_cannot_inject_code():
    evil = "0); __import__('os').system('calc'"
    steps = [{"id": i, "block": b, "params": {q.key: evil for q in block.params}, "inputs": {p.key: evil for p in block.ports}}
             for i, (b, block) in enumerate(BLOCKS.items(), 1) if b != "hsv_range"]
    pipe = Pipeline.from_dict({"app": "VisionSteps", "version": 1, "steps": steps})
    assert "__import__" not in to_python(pipe) and "__import__" not in json.dumps(pipe.to_dict())


def test_numbers_are_clamped():
    blur = BLOCKS["blur"]
    assert blur.clean({"size": 4})["size"] == 5
    assert blur.clean({"size": 9999})["size"] == 51
    assert blur.clean({"size": float("nan")})["size"] == 5


def test_disabled_step_is_skipped():
    pipe = samples.example()
    pipe.steps[2].enabled = False
    pipe.steps[2].inputs["image"] = "source"
    plan = {p.number: p for p in pipe.plan()}
    assert 3 not in plan and plan[4].refs["image"] == "source"


def test_moving_repairs_links():
    pipe = Pipeline()
    a, b = pipe.add("grayscale"), pipe.add("blur")
    b.inputs["image"] = a.id
    pipe.move(1, -1)
    assert b.inputs["image"] == "prev"
    pipe.move(0, -1)
    assert [s.id for s in pipe.steps] == [b.id, a.id]


def test_judge_without_measure_explains_itself():
    pipe = Pipeline()
    s = pipe.add("judge")
    assert "หาและวัดวัตถุ" in pipe.run(np.zeros((10, 10, 3), np.uint8))[s.id].error
    with pytest.raises(StepError):
        to_python(pipe)


def test_hsv_on_gray_is_refused_everywhere():
    pipe = Pipeline()
    pipe.add("grayscale")
    pipe.add("hsv_range")
    last = pipe.add("blur")
    assert pipe.run(samples.caps())[last.id].error
    with pytest.raises(StepError):
        to_python(pipe)


def test_hsv_pick_selects_red_across_zero():
    img = samples.caps()
    p = BLOCKS["hsv_range"].pick(img, 305, 115, {})
    assert p["h_low"] > p["h_high"]
    pipe = Pipeline()
    pipe.add("hsv_range", p)
    c = pipe.add("contours")
    assert len(pipe.run(img)[c.id].output.objects) == 3


def test_objects_carry_their_unit_through_the_plan():
    pipe = samples.example()
    judge = pipe.steps[-1]
    units = pipe.add("units", at=len(pipe.steps) - 1)
    kinds = {p.step.id: p for p in pipe.plan()}
    assert kinds[pipe.steps[-3].id].objects_kind == "px" and kinds[units.id].objects_kind == "mm"
    assert kinds[judge.id].kinds["objects"] == "mm" and kinds[judge.id].refs["image"] == units.id
    units.enabled = False
    assert {p.step.id: p for p in pipe.plan()}[judge.id].kinds["objects"] == "px"
