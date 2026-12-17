"""โหมดตรวจงานส่วนที่ไม่ใช้หน้าจอ: ตัดสิน นับ และเขียนบันทึก"""

import csv
import json
from datetime import datetime

import numpy as np
import pytest

from visionsteps import inspection, samples
from visionsteps.blocks.base import Output
from visionsteps.engine import Pipeline, StepResult
from visionsteps.inspection import Counter, InspectionLog, has_judge, judge

WHEN = datetime(2026, 12, 17, 9, 30, 5, 250000)
IMAGE = np.zeros((40, 60, 3), np.uint8)


def results(verdict="OK", summary="3 ชิ้น", objects=None, error=""):
    found = StepResult(Output(IMAGE, objects if objects is not None else [{"x": 1, "y": 2, "area": 30.5}]))
    judged = StepResult(Output(IMAGE, None, verdict, summary=summary) if verdict else None, error=error)
    return {1: StepResult(Output(IMAGE)), 2: found, 3: judged}


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def wait_closed(log):
    log.close(10)
    assert log._thread is None


def test_has_judge():
    assert has_judge(samples.example())
    pipe = samples.example()
    next(s for s in pipe.steps if s.block_id == "judge").enabled = False
    assert not has_judge(pipe), "ขั้นตัดสินที่ปิดไว้ไม่นับ"
    assert not has_judge(Pipeline())


def test_judge_reads_the_last_verdict_and_any_keys():
    objects = [{"x": 1, "diameter_mm": np.float64(2.5), "text": "A1"}]
    got = judge(results("NG", "พบ 1 ชิ้น\nต้องการ 3", objects), 7, WHEN)
    assert (got.number, got.result, got.summary, got.count) == (7, "NG", "พบ 1 ชิ้น ต้องการ 3", 1)
    assert json.loads(inspection.measures_json(got.objects)) == [{"x": 1, "diameter_mm": 2.5, "text": "A1"}]


def test_error_counts_as_ng():
    got = judge(results(None, error="ต้องมีขั้น \"หาและวัดวัตถุ\""), 1)
    assert got.result == "NG" and got.summary.startswith("ตรวจไม่ได้: ต้องมีขั้น")
    assert judge({}, 1).result == "NG"


def test_counter_and_reset():
    c = Counter()
    assert c.percent_ok() == "-"
    for r in ("OK", "OK", "NG"):
        c.add(r)
    assert (c.total, c.ok, c.ng, c.percent_ok()) == (3, 2, 1, "66.7")
    c.reset()
    assert (c.total, c.ok, c.ng) == (0, 0, 0)


def test_csv_content_and_encoding(tmp_path):
    log = InspectionLog(tmp_path)
    path = log.open(WHEN)
    assert path.name == "inspect_20261217_093005.csv"
    log.add(judge(results("OK", "3 ชิ้น"), 1, WHEN))
    log.add(judge(results("NG", "=เกิน", [{"x": np.int32(4), "w": 7}]), 2, WHEN))
    wait_closed(log)
    assert path.read_bytes().startswith(b"\xef\xbb\xbf"), "Excel ภาษาไทยต้องมี BOM"
    rows = read_rows(path)
    assert rows[0] == list(inspection.HEADER)
    assert rows[1] == ["1", "2026-12-17 09:30:05.250", "OK", "1", "3 ชิ้น", '[{"x":1,"y":2,"area":30.5}]', ""]
    assert rows[2][2:6] == ["NG", "1", "'=เกิน", '[{"x":4,"w":7}]'], "ข้อความที่เหมือนสูตรต้องไม่กลายเป็นสูตรใน Excel"


def test_never_overwrites(tmp_path):
    first = tmp_path / "inspect_20261217_093005.csv"
    first.write_text("ของเดิม", encoding="utf-8")
    log = InspectionLog(tmp_path)
    path = log.open(WHEN)
    wait_closed(log)
    assert path.name == "inspect_20261217_093005_2.csv" and first.read_text(encoding="utf-8") == "ของเดิม"


def test_images_only_when_given_and_named_by_result(tmp_path):
    log = InspectionLog(tmp_path)
    path = log.open(WHEN)
    log.add(judge(results("OK"), 1, WHEN))  # ไม่ส่งภาพ = ไม่เก็บ
    log.add(judge(results("NG"), 2, WHEN), IMAGE)
    wait_closed(log)
    rows = read_rows(path)
    assert rows[1][6] == "" and rows[2][6] == f"{path.stem}_images/00002_NG.png"
    assert sorted(p.name for p in (tmp_path / f"{path.stem}_images").iterdir()) == ["00002_NG.png"]


def test_image_cap(tmp_path):
    events = []
    log = InspectionLog(tmp_path, lambda kind, text: events.append((kind, text)), max_images=2)
    path = log.open(WHEN)
    for n in range(1, 5):
        log.add(judge(results("NG"), n, WHEN), IMAGE)
    wait_closed(log)
    rows = read_rows(path)
    assert len(rows) == 5 and [r[6] != "" for r in rows[1:]] == [True, True, False, False], "ครบแล้วยังเขียนแถว แต่ไม่เก็บภาพ"
    assert events == [("images", "เก็บภาพครบ 2 ภาพแล้ว หยุดเก็บภาพ ผลยังบันทึกใน CSV")]


def test_low_disk_stops_images(tmp_path):
    events = []
    log = InspectionLog(tmp_path, lambda *e: events.append(e), min_free=1 << 62)
    log.open(WHEN)
    log.add(judge(results("NG"), 1, WHEN), IMAGE)
    wait_closed(log)
    assert events[0][0] == "images" and "พื้นที่ดิสก์" in events[0][1] and log.images == 0 and log.rows == 1


def test_unwritable_folder(tmp_path):
    not_a_folder = tmp_path / "file.txt"
    not_a_folder.write_text("x")
    with pytest.raises(OSError):
        InspectionLog(not_a_folder).open()
    with pytest.raises(OSError):
        InspectionLog(tmp_path / "ไม่มี").open()


def test_full_disk_while_writing(tmp_path):
    events = []
    log = InspectionLog(tmp_path, lambda *e: events.append(e))
    log.open(WHEN)
    log.add(judge(results("OK"), 1, WHEN))
    wait_closed(log)
    log2 = InspectionLog(tmp_path, lambda *e: events.append(e))
    log2.open(WHEN)

    class Full:
        def __init__(self, f):
            self.f = f

        def write(self, _):
            raise OSError(28, "No space left on device")

        def flush(self):
            pass

        def close(self):
            self.f.close()

    log2._file = Full(log2._file)
    log2.add(judge(results("OK"), 1, WHEN))
    log2.add(judge(results("OK"), 2, WHEN))
    wait_closed(log2)
    assert events == [("error", "บันทึกผลไม่ได้ หยุดบันทึกแล้ว: No space left on device")] and log2.failed
    log2.add(judge(results("OK"), 3, WHEN))  # หยุดแล้ว ไม่ล้ม


def test_slow_disk_skips_images_not_rows(tmp_path, monkeypatch):
    log = InspectionLog(tmp_path)
    log.open(WHEN)
    gate = __import__("threading").Event()
    real = log._write
    monkeypatch.setattr(log, "_write", lambda *a: (gate.wait(10), real(*a)))
    for n in range(1, inspection.IMAGES_WAITING + 4):
        log.add(judge(results("NG"), n, WHEN), IMAGE)
    gate.set()
    wait_closed(log)
    assert log.rows == inspection.IMAGES_WAITING + 3 and log.images == inspection.IMAGES_WAITING
