"""ผลในโปรแกรมต้องตรงกับไฟล์ .py ที่ส่งออกทุกพิกเซล"""

import itertools

import numpy as np
import pytest

from visionsteps import samples
from visionsteps.blocks import BLOCKS
from visionsteps.blocks.base import Choice, Number
from visionsteps.blocks.judge import IN_MM
from visionsteps.engine import Pipeline
from visionsteps.export import to_python


def check(pipe, source):
    original = source.copy()
    results = pipe.run(source)
    assert all(not r.error for r in results.values()), [r.error for r in results.values()]
    scope = {"__name__": "exported"}
    exec(compile(to_python(pipe), "exported.py", "exec"), scope)
    image, objects, result = scope["process"](source.copy())
    last = list(results.values())[-1].output
    np.testing.assert_array_equal(image, last.image)
    assert objects == (last.objects or [])
    assert result == (last.result or "")
    np.testing.assert_array_equal(source, original)
    return last


def variants(block):
    """ทุกตัวเลือก และค่าต่ำสุด สูงสุดของตัวเลขแต่ละตัว"""
    base = block.clean({})
    switches = [q for q in block.params if not isinstance(q, Number)]
    values = [[o[0] for o in q.options] if isinstance(q, Choice) else [False, True] for q in switches]
    for combo in itertools.product(*values):
        chosen = {**base, **dict(zip((q.key for q in switches), combo, strict=True))}
        yield chosen
        for q in block.params:
            if isinstance(q, Number):
                yield {**chosen, q.key: q.low}
                yield {**chosen, q.key: q.high}


@pytest.mark.parametrize("before", [[], ["grayscale"], ["threshold"], ["roi"], ["grayscale", "roi"]], ids="-".join)
@pytest.mark.parametrize("block_id", BLOCKS)
def test_every_block(block_id, before):
    if block_id == "hsv_range" and before not in ([], ["roi"]):
        pytest.skip("ต้องใช้ภาพสี")
    block, source = BLOCKS[block_id], samples.caps()[::2, ::2].copy()
    for params in variants(block):
        pipe = Pipeline()
        for b in before:
            pipe.add(b, {"x": 10, "y": 10, "w": 80, "h": 80} if b == "roi" else None)
        if block.ports[0].kind == "objects":  # ตัดสินและแปลงหน่วยต้องมีผลวัดก่อน
            pipe.add("contours")
            if params.get("measure") in IN_MM:
                pipe.add("units")
        pipe.add(block_id, params)
        check(pipe, source)


def test_example_finds_the_small_washer():
    last = check(samples.example(), samples.washers())
    assert len(last.objects) == 8
    assert last.result == "NG"
    assert sum(not 110 <= o["diameter"] <= 130 for o in last.objects) == 1


def test_adaptive_solves_uneven_light():
    def count(params):
        pipe = Pipeline()
        pipe.add("blur")
        pipe.add("threshold", {"invert": True, **params})
        pipe.add("contours", {"min_area": 3000, "max_area": 9000})
        return len(check(pipe, samples.uneven()).objects)

    assert count({"method": "adaptive", "block": 151, "c": 10}) == 15
    assert count({"method": "fixed"}) < 15


def test_empty_pipeline_exports():
    scope = {"__name__": "exported"}
    exec(to_python(Pipeline()), scope)
    img = samples.caps()
    np.testing.assert_array_equal(scope["process"](img)[0], img)
