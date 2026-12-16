"""จุดเริ่มโปรแกรม"""

from __future__ import annotations

import argparse
import os
import runpy
import sys
import tempfile
import traceback
from pathlib import Path

STYLE = """
* { font-family: "Leelawadee UI", "Segoe UI"; font-size: 10pt; }
QPlainTextEdit { font-family: Consolas, "Leelawadee UI"; }
QListWidget::item { padding: 7px 4px; }
QListWidget::item:selected { background: #d5e6f7; color: #10243a; }
QPushButton { padding: 6px 10px; }
#primary { background: #1463a5; color: white; font-weight: 600; border: 0; border-radius: 4px; padding: 8px; }
#primary:hover { background: #0f5189; }
QGraphicsView { border: 2px solid #b8c0c8; }
QGraphicsView:focus { border-color: #1463a5; }
#hint { color: #55606b; }
#tool { background: #e3eefa; color: #10243a; padding: 6px; border-radius: 4px; }
#note { background: #eef1f3; color: #26303a; padding: 6px; border-radius: 4px; }
#message { background: #fff3cd; color: #5c4400; padding: 8px; }
#verdict { font-size: 18pt; font-weight: 700; border-radius: 4px; background: #e6e9ec; color: #39434d; }
"""


def run_script(path: str, log: str) -> int:
    """รันไฟล์ .py ด้วย Python ที่แพ็กมากับโปรแกรม"""
    with open(log, "w", encoding="utf-8", buffering=1) as out:
        sys.stdout = sys.stderr = out
        sys.argv = [path]
        try:
            runpy.run_path(path, run_name="__main__")
            return 0
        except SystemExit as e:
            return e.code if isinstance(e.code, int) else int(e.code is not None)
        except BaseException:
            traceback.print_exc()
            return 1


def self_test(app, window, report: str, screenshot: str | None) -> None:
    """ตรวจโปรแกรมที่แพ็กแล้ว: ประมวลผล, export ลงโฟลเดอร์ชื่อไทย, รันไฟล์ .py, เทียบผล"""
    import numpy as np
    from PySide6.QtCore import QTimer

    from .imagefile import read_image

    folder = tempfile.TemporaryDirectory(prefix="ทดสอบ ")
    script = Path(folder.name) / "ตรวจแหวน.py"

    def finish(text):
        Path(report).write_text(text, encoding="utf-8")
        window._saved = window._snapshot()
        window.close()
        folder.cleanup()
        app.exit(0 if text.startswith("PASS") else 1)

    def guarded(step):
        def call(*args):
            try:
                step(*args)
            except Exception:
                finish("FAIL\n" + traceback.format_exc())

        return call

    @guarded
    def check():
        assert not app.windowIcon().isNull(), "ไม่พบไอคอน"
        last = window.results[window.pipe.steps[-1].id].output
        assert (last.result, len(last.objects)) == ("NG", 8), (last.result, len(last.objects))
        if screenshot:
            window.grab().save(screenshot)
        window.export_to(script)
        text = script.read_text(encoding="utf-8")
        assert "SHOW_WINDOW = " in text
        script.write_text(text.replace("SHOW_WINDOW = ", "SHOW_WINDOW = False and ", 1), encoding="utf-8")
        window.start_script(script, guarded(lambda code, log: ran(code, log, last.image)))

    def ran(code, log, expected):
        assert code == 0 and "NG" in log, log
        np.testing.assert_array_equal(read_image(script.with_name("ตรวจแหวน_input_result.png")), expected)
        finish("PASS\n" + log)

    window.load_example()
    QTimer.singleShot(2500, check)
    QTimer.singleShot(90000, lambda: finish("FAIL timeout"))


def main() -> int:
    parser = argparse.ArgumentParser(prog="VisionSteps")
    parser.add_argument("--run-script")
    parser.add_argument("--log", default=os.devnull)
    parser.add_argument("--self-test", metavar="REPORT")
    parser.add_argument("--screenshot")
    args = parser.parse_args()
    if args.run_script:
        return run_script(args.run_script, args.log)

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from .window import MainWindow

    app = QApplication(sys.argv[:1])
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icon.png"))))
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyleSheet(STYLE)
    window = MainWindow()
    window.show()
    if args.self_test:
        self_test(app, window, args.self_test, args.screenshot)
    return app.exec()
