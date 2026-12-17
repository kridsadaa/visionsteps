"""โหมดตรวจงาน: ล็อกงาน กดตรวจทีละครั้งหรือตั้งเวลา นับ OK/NG และบันทึกผล

หนึ่งครั้งที่นับคือผลของภาพเดียว ไม่ใช่ทุกภาพจากกล้อง Worker ติดหมายเลขให้ภาพที่ใช้ตรวจ (ดู Worker.inspect)
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .inspection import SAVE_IMAGES, Counter, Inspection, InspectionLog, has_judge, judge

# คำสั่งที่แก้งานหรือเปลี่ยนงาน ปิดไว้ตลอดโหมดตรวจงาน
LOCKED_ACTIONS = (
    "undo", "redo", "cut", "paste", "duplicate", "select_all", "add_step", "toggle_step",
    "step_up", "step_down", "delete_step", "new_job", "open_job", "switch_view",
)
PENDING_SECONDS = 10.0  # สั่งตรวจแล้วไม่ได้ผลนานเท่านี้ ครั้งต่อไปเริ่มใหม่ได้
COLORS = {"OK": "background:#1b7f3b;color:white", "NG": "background:#c62828;color:white"}
NO_JUDGE = (
    "งานนี้ยังไม่มีขั้น \"ตัดสิน OK / NG\" ที่เปิดใช้อยู่\n"
    "โหมดตรวจงานนับ OK และ NG จึงต้องมีขั้นนี้ก่อน เพิ่มขั้นนี้ต่อจากขั้น \"หาและวัดวัตถุ\" แล้วลองอีกครั้ง"
)


def _settings() -> QSettings:
    return QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "VisionSteps", "VisionSteps")


def _big(text, size, name):
    label = QLabel(text)
    label.setObjectName(name)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setStyleSheet(f"#{name} {{ font-size: {size}pt; font-weight: 700; }}")
    return label


class RunPanel(QWidget):
    """แผงด้านขวาในโหมดตรวจงาน มีแต่ตัวควบคุม การทำงานอยู่ที่ RunMode"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.verdict = _big("-", 40, "run_verdict")
        self.verdict.setMinimumHeight(96)
        self.summary = QLabel("กดตรวจเพื่อเริ่ม")
        self.summary.setWordWrap(True)
        self.summary.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.when = QLabel()
        self.when.setObjectName("hint")
        self.when.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.inspect = QPushButton("ตรวจ (Space)")
        self.inspect.setObjectName("primary")
        self.inspect.setMinimumHeight(52)
        self.inspect.setStyleSheet("#primary { font-size: 16pt; }")
        self.inspect.setToolTip("ตรวจหนึ่งครั้ง: ภาพนิ่งตรวจภาพที่เปิดอยู่ กล้องตรวจภาพถัดไปที่ได้หลังกด")
        self.auto = QCheckBox("ตรวจเองทุก")
        self.every = QDoubleSpinBox(decimals=1, minimum=0.2, maximum=3600.0, singleStep=0.5, value=2.0, suffix=" วินาที")
        timer = QHBoxLayout()
        timer.addWidget(self.auto)
        timer.addWidget(self.every, 1)

        counts = QGridLayout()
        self.counts = {}
        for column, (key, text) in enumerate((("total", "ทั้งหมด"), ("ok", "OK"), ("ng", "NG"), ("percent", "% OK"))):
            title = QLabel(text)
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.counts[key] = _big("0", 16, f"run_{key}")
            counts.addWidget(title, 0, column)
            counts.addWidget(self.counts[key], 1, column)
        self.reset = QPushButton("เริ่มนับใหม่")
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("message")
        self.status.hide()

        self.logging = QCheckBox("บันทึกผลลงโฟลเดอร์")
        self.folder = QLabel("ยังไม่ได้เลือกโฟลเดอร์")
        self.folder.setObjectName("hint")
        self.choose = QPushButton("เลือกโฟลเดอร์…")
        self.images = QComboBox()
        for key, text in SAVE_IMAGES:
            self.images.addItem(text, key)
        self.cap = QSpinBox(minimum=1, maximum=100000, value=1000, suffix=" ภาพ")
        self.log_state = QLabel()
        self.log_state.setWordWrap(True)
        self.log_state.setObjectName("hint")
        for label in (self.folder, self.log_state, self.summary, self.status):  # ชื่อไฟล์ยาวไม่มีช่องว่าง ห้ามดันแผงให้กว้างเกินจอ
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        log = QGroupBox("บันทึกผล")
        box = QGridLayout(log)
        box.addWidget(self.logging, 0, 0, 1, 2)
        box.addWidget(self.folder, 1, 0, 1, 2)
        box.addWidget(self.choose, 2, 0, 1, 2)
        box.addWidget(QLabel("เก็บภาพ"), 3, 0)
        box.addWidget(self.images, 3, 1)
        box.addWidget(QLabel("ไม่เกิน"), 4, 0)
        box.addWidget(self.cap, 4, 1)
        box.addWidget(self.log_state, 5, 0, 1, 2)
        box.setColumnStretch(1, 1)

        self.leave = QPushButton("ออกจากโหมดตรวจงาน")
        column = QVBoxLayout(self)
        column.addWidget(self.verdict)
        column.addWidget(self.summary)
        column.addWidget(self.when)
        column.addWidget(self.inspect)
        column.addLayout(timer)
        column.addWidget(self.status)
        column.addLayout(counts)
        column.addWidget(self.reset)
        column.addWidget(log)
        column.addStretch(1)
        column.addWidget(self.leave)

    def show_inspection(self, inspection: Inspection | None):
        if inspection is None:
            self.verdict.setText("-")
            self.verdict.setStyleSheet("#run_verdict { font-size: 40pt; font-weight: 700; background:#e6e9ec; color:#39434d; border-radius: 4px; }")
            self.summary.setText("กดตรวจเพื่อเริ่ม")
            self.when.setText("")
            return
        self.verdict.setText(inspection.result)
        self.verdict.setStyleSheet(f"#run_verdict {{ font-size: 40pt; font-weight: 700; {COLORS[inspection.result]}; border-radius: 4px; }}")
        self.summary.setText(inspection.summary)
        self.when.setText(f"ครั้งที่ {inspection.number}  เวลา {inspection.time:%H:%M:%S}")

    def show_counts(self, counter: Counter):
        for key, value in (("total", counter.total), ("ok", counter.ok), ("ng", counter.ng), ("percent", counter.percent_ok())):
            self.counts[key].setText(str(value))

    def say(self, text):
        self.status.setText(text)
        self.status.setVisible(bool(text))


class _Bridge(QObject):
    """ส่งข้อความจากเธรดที่เขียนไฟล์มาที่หน้าจอ"""

    event = Signal(str, str)


class RunMode(QObject):
    """ล็อกหน้าต่างหลัก สั่งตรวจ และนับผล"""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.active = False
        self.camera = "off"
        self.pending: int | None = None
        self._pending_since = 0.0
        self.counter = Counter()
        self.last: Inspection | None = None
        self.log: InspectionLog | None = None
        self.log_folder: Path | None = None
        self.skipped = 0
        self._kept: dict = {}
        self._bridge = _Bridge(self)
        self._bridge.event.connect(self._log_event)

        self.panel = RunPanel()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.panel)
        self.dock = QDockWidget("โหมดตรวจงาน", win)
        self.dock.setObjectName("run_dock")
        self.dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        self.dock.setWidget(scroll)
        self.dock.setMinimumWidth(300)
        win.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.dock.hide()

        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.trigger(auto=True))
        p = self.panel
        p.inspect.clicked.connect(lambda: self.trigger())
        p.auto.toggled.connect(self._timer)
        p.every.valueChanged.connect(self._timer)
        p.reset.clicked.connect(lambda: self.reset())
        p.leave.clicked.connect(lambda: self.win.run_action.setChecked(False))
        p.logging.toggled.connect(self._logging)
        p.choose.clicked.connect(self._choose_folder)
        p.cap.valueChanged.connect(self._cap)
        p.images.currentIndexChanged.connect(lambda: _settings().setValue("run_images", p.images.currentData()))
        p.every.valueChanged.connect(lambda v: _settings().setValue("run_every", v))
        self._restore()
        win.worker.inspected.connect(self._inspected)
        win.worker.inspect_dropped.connect(self._dropped)
        p.show_counts(self.counter)

    def _restore(self):
        saved, p = _settings(), self.panel
        folder = saved.value("run_log_folder")
        if isinstance(folder, str) and folder:
            self._show_folder(Path(folder))
        try:
            p.every.setValue(float(saved.value("run_every", p.every.value())))
            p.cap.setValue(int(saved.value("run_cap", p.cap.value())))
        except (TypeError, ValueError):
            pass
        index = p.images.findData(saved.value("run_images"))
        if index >= 0:
            p.images.setCurrentIndex(index)

    # ---------- เข้าและออก ----------
    def set_on(self, on: bool):
        """ปุ่มโหมดตรวจงานในเมนูและแถบเครื่องมือ"""
        if on and not self.active and not self.enter():
            self._check(False)
        elif not on and self.active:
            self.leave()

    def _check(self, on):
        action = self.win.run_action
        action.blockSignals(True)
        action.setChecked(on)
        action.blockSignals(False)

    def enter(self) -> bool:
        win = self.win
        win._finish_typing()
        if not has_judge(win.pipe):
            win._error(NO_JUDGE)
            return False
        self.active = True
        self._kept = {
            "row": win.steps.currentRow(), "ids": win.chosen(), "sizes": win.split.sizes(),
            "actions": {a: a.isEnabled() for a in self._locked_actions()},
        }
        for action in self._kept["actions"]:
            action.setEnabled(False)
        for box in (win.left, win.right):
            box.setEnabled(False)
            box.hide()
        win.steps.setCurrentRow(len(win.pipe.steps) - 1)  # ผลของงานคือขั้นท้ายรายการ ไม่ใช่การแก้ จึงไม่ลงประวัติเลิกทำ
        win._show_tool()  # เอากรอบ ROI และการคลิกเลือกสีออกจากภาพ
        self._check(True)
        self.dock.show()
        QApplication.instance().installEventFilter(self)
        self.panel.say(self._camera_text())
        self._timer()
        if self.panel.logging.isChecked():
            self._start_log()
        self.panel.inspect.setFocus()
        win.statusBar().showMessage(f"โหมดตรวจงาน: แก้งานไม่ได้จนกว่าจะออก กด {win.run_action.shortcut().toString()} เพื่อออก", 8000)
        return True

    def leave(self):
        if not self.active:
            return
        win = self.win
        self.active = False
        self.timer.stop()
        self.pending = None
        win.worker.cancel_inspections()
        self._close_log()
        QApplication.instance().removeEventFilter(self)
        self.dock.hide()
        for box in (win.left, win.right):
            box.setEnabled(True)
            box.show()
        for action, enabled in self._kept["actions"].items():
            action.setEnabled(enabled)
        win.undo_action.setEnabled(bool(win._undo))
        win.redo_action.setEnabled(bool(win._redo))
        win.split.setSizes(self._kept["sizes"])
        win.steps.setCurrentRow(min(self._kept["row"], len(win.pipe.steps) - 1))
        win._select_ids([i for i in self._kept["ids"] if any(s.id == i for s in win.pipe.steps)])
        win._show_tool()
        self._check(False)
        win._steps_view().setFocus()
        win.statusBar().showMessage("ออกจากโหมดตรวจงานแล้ว แก้งานได้ตามปกติ", 6000)

    def job_replaced(self):
        """เปิดงานอื่นหรืองานใหม่ ตัวนับของงานเดิมไม่ใช้ต่อ"""
        self.leave()
        self.counter.reset()
        self.last = None
        self.panel.show_inspection(None)
        self.panel.show_counts(self.counter)

    def _locked_actions(self):
        found = [self.win.actions_by_id[name] for name in LOCKED_ACTIONS if name in self.win.actions_by_id]
        example = getattr(self.win, "example_action", None)
        return found + ([example] if example else [])

    # ---------- สั่งตรวจ ----------
    def trigger(self, auto=False) -> bool:
        """สั่งตรวจหนึ่งครั้ง คืน False ถ้ายังสั่งไม่ได้"""
        if not self.active:
            return False
        if self.pending is not None and time.monotonic() - self._pending_since < PENDING_SECONDS:
            if auto:
                self.skipped += 1
                self.panel.say(f"ตรวจไม่ทันตามเวลาที่ตั้ง ข้ามไป {self.skipped} ครั้ง ลองตั้งเวลาให้ห่างขึ้น")
            return False
        if self.camera in ("opening", "lost"):
            self.panel.say(self._camera_text())
            return False
        if self.win.source is None:
            self.panel.say("ยังไม่มีภาพ เปิดภาพหรือกล้องก่อน")
            return False
        if self.pending is not None:
            self.win.worker.cancel_inspections()
        self.pending, self._pending_since = self.win.worker.inspect(), time.monotonic()
        return True

    def _inspected(self, number, source, results):
        if not self.active or number != self.pending:
            return  # ยกเลิกไปแล้ว หรือสั่งก่อนออกจากโหมด
        self.pending = None
        inspection = judge(results, self.counter.total + 1, datetime.now())
        self.counter.add(inspection.result)
        self.last = inspection
        self.panel.show_inspection(inspection)
        self.panel.show_counts(self.counter)
        if self.log is not None:
            mode = self.panel.images.currentData()
            keep = mode == "all" or (mode == "ng" and inspection.result == "NG")
            self.log.add(inspection, source if keep else None)

    def _dropped(self, number):
        if self.active and number == self.pending:
            self.pending = None
            self.panel.say("ภาพหรือกล้องเปลี่ยนก่อนตรวจเสร็จ ครั้งนี้ไม่นับ กดตรวจอีกครั้ง")

    def _timer(self, *_):
        if self.active and self.panel.auto.isChecked():
            self.timer.start(round(self.panel.every.value() * 1000))
        else:
            self.timer.stop()

    def reset(self, ask=True) -> bool:
        if ask and self.counter.total:
            text = f"ล้างตัวนับ {self.counter.total} ครั้ง แล้วเริ่มนับใหม่ไหม"
            if self.log is not None:
                text += "\nไฟล์บันทึกเดิมยังอยู่ ผลต่อจากนี้จะเขียนลงไฟล์ใหม่"
            if QMessageBox.question(self.win, "VisionSteps", text) != QMessageBox.StandardButton.Yes:
                return False
        self.counter.reset()
        self.skipped = 0
        self.last = None
        self.panel.show_inspection(None)
        self.panel.show_counts(self.counter)
        self.panel.say(self._camera_text() if self.active else "")
        if self.log is not None:
            self._close_log()
            self._start_log()
        return True

    # ---------- กล้อง ----------
    def camera_state(self, state):
        """off, opening, live หรือ lost จากหน้าต่างหลัก"""
        self.camera = state
        if not self.active:
            return
        if state in ("opening", "lost") and self.pending is not None:
            self.pending = None
            self.win.worker.cancel_inspections()
        self.panel.say(self._camera_text())

    def _camera_text(self):
        return {
            "lost": "กล้องหลุด ไม่นับจนกว่าจะเสียบกลับ โปรแกรมจะเปิดกล้องต่อให้เอง",
            "opening": "กำลังเปิดกล้อง รอสักครู่แล้วกดตรวจ",
        }.get(self.camera, "")

    # ---------- Space ----------
    def eventFilter(self, watched, event):
        """Space ที่ใดก็ได้ในหน้าต่างนี้คือสั่งตรวจ ยกเว้นในช่องที่พิมพ์ได้"""
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and event.key() == Qt.Key.Key_Space \
                and event.modifiers() == Qt.KeyboardModifier.NoModifier and self.win.isActiveWindow():
            focus = QApplication.focusWidget()
            if not isinstance(focus, (QAbstractSpinBox, QLineEdit)) and (focus is None or focus.window() is self.win):
                if event.type() == QEvent.Type.KeyPress and not event.isAutoRepeat():
                    self.trigger()
                return True
        return False

    # ---------- บันทึก ----------
    def _show_folder(self, folder: Path):
        self.log_folder = folder
        text = str(folder)
        self.panel.folder.setText(self.panel.folder.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, 260))
        self.panel.folder.setToolTip(str(folder))

    def _choose_folder(self) -> bool:
        start = str(self.log_folder) if self.log_folder else ""
        folder = QFileDialog.getExistingDirectory(self.win, "เลือกโฟลเดอร์ที่จะบันทึกผล", start)
        if not folder:
            return False
        self.set_log_folder(folder)
        return True

    def set_log_folder(self, folder):
        self._show_folder(Path(folder))
        _settings().setValue("run_log_folder", str(folder))
        if self.log is not None:  # เปลี่ยนโฟลเดอร์ระหว่างบันทึก เริ่มไฟล์ใหม่ที่โฟลเดอร์ใหม่
            self._close_log()
            self._start_log()

    def _logging(self, on):
        if on and self.log_folder is None and not self._choose_folder():
            self.panel.logging.setChecked(False)
            return
        if on and self.active and self.log is None:
            self._start_log()
        elif not on:
            self._close_log()
            self.panel.log_state.setText("")

    def _cap(self, value):
        _settings().setValue("run_cap", value)
        if self.log is not None:
            self.log.max_images = value

    def _start_log(self):
        log = InspectionLog(self.log_folder, self._bridge.event.emit, self.panel.cap.value())
        try:
            path = log.open()
        except OSError as e:
            self.panel.logging.blockSignals(True)
            self.panel.logging.setChecked(False)
            self.panel.logging.blockSignals(False)
            self.panel.log_state.setText("")
            return self.win._error(f"บันทึกผลลงโฟลเดอร์นี้ไม่ได้: {e.strerror or e}\nเลือกโฟลเดอร์อื่นแล้วเปิดบันทึกอีกครั้ง")
        self.log = log
        self.panel.log_state.setStyleSheet("")
        self.panel.log_state.setText(f"กำลังบันทึกลง {path.name}")

    def _close_log(self):
        if self.log is not None:
            self.log.close()
            self.log = None

    def _log_event(self, kind, text):
        self.panel.log_state.setStyleSheet("color: #c62828;")
        self.panel.log_state.setText(text)
        if kind == "error":
            self._close_log()
            self.panel.logging.blockSignals(True)
            self.panel.logging.setChecked(False)
            self.panel.logging.blockSignals(False)
