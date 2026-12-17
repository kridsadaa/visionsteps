"""หน้าต่างหลัก"""

from __future__ import annotations

import html
import json
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QByteArray, QEvent, QPoint, QProcess, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import __version__, samples, shortcuts
from .blocks import BLOCKS
from .blocks.base import StepError
from .camera_panel import CameraPanel
from .cameras import CameraInfo, CameraMemory
from .canvas import Canvas, settle
from .dialogs import AddStepBox, ShortcutWindow
from .engine import SOURCE, Pipeline
from .export import to_python
from .imagefile import PATTERN, SUFFIXES, read_image, write_png
from .imageview import ImageView
from .run_panel import RunMode
from .shortcuts import BY_ID, NODES, STEPS, STEPS_PANEL, WINDOW, tip
from .widgets import ParamPanel
from .worker import CameraLister, Worker

JOB_FILTER = "งาน VisionSteps (*.vsteps)"
# ตารางผลวัด: (ค่า, หัวตาราง, หน่วย) แสดงเฉพาะค่าที่ชิ้นงานมีจริง ตามลำดับนี้ ค่าอื่นต่อท้ายเป็นข้อความ
COLUMNS = (
    ("x", "x", "px"), ("y", "y", "px"), ("w", "กว้าง", "px"), ("h", "สูง", "px"), ("area", "พื้นที่", "px²"), ("diameter", "เส้นผ่านศูนย์กลาง", "px"),
    ("w_mm", "กว้าง", "มม."), ("h_mm", "สูง", "มม."), ("diameter_mm", "เส้นผ่านศูนย์กลาง", "มม."), ("area_mm2", "พื้นที่", "มม.²"),
)
SHORT = {"diameter": "Ø", "diameter_mm": "Ø"}  # หัวสองบรรทัดเมื่อมีค่า มม. ตารางแคบ จึงใช้สัญลักษณ์แทนคำยาว
EXTRA_COLUMNS = {"text": "ข้อความ", "kind": "ชนิด"}
KNOWN = {c[0] for c in COLUMNS}
VIEW_WIDTHS = {"canvas": [470, 600, 290], "list": [280, 780, 300]}
WINDOW_SIZE = (1360, 820)
CLIPBOARD_LIMIT = 2_000_000  # ตัวอักษร ข้อความยาวกว่านี้ไม่ใช่ขั้นตอนที่คัดลอกมา


def settings() -> QSettings:
    return QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "VisionSteps", "VisionSteps")


def table_columns(objects) -> tuple:
    """คอลัมน์ของตารางผลวัด ตามค่าที่ชิ้นงานมีจริง"""
    keys = list(dict.fromkeys(k for o in objects for k in o))
    known = tuple(c for c in COLUMNS if c[0] in keys)
    return known + tuple((k, EXTRA_COLUMNS.get(k, k), "") for k in keys if k not in KNOWN)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.pipe = Pipeline()
        self.source: np.ndarray | None = None
        self.results: dict = {}
        self.job_path: Path | None = None
        self._undo, self._redo, self._last_edit = [], [], ("", 0.0)
        self._saved = self._snapshot()
        self._process = None

        self.worker = Worker()
        self._build()
        self.run_mode = RunMode(self)  # โหมดตรวจงาน ต้องมีก่อนเมนูกล้องบอกสถานะครั้งแรก
        self._menus()
        self.worker.done.connect(self._show_results)
        self.worker.camera_failed.connect(self._camera_failed)
        self.worker.camera_opened.connect(self._camera_opened)
        self.worker.camera_lost.connect(self._camera_lost)
        self.worker.camera_report.connect(self._camera_reported)
        self.worker.camera_rate.connect(self.camera_panel.show_rate)
        self.worker.camera_waiting.connect(self._camera_waiting)
        self.worker.start()
        self.load_image(samples.washers())
        self.refresh()
        self.setAcceptDrops(True)
        self._restore_layout()
        self._steps_view().setFocus()

    # ---------- สร้างหน้าจอ ----------
    def _build(self):
        self.steps = QListWidget()
        self.steps.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.steps.currentRowChanged.connect(self._selected)
        self.steps.itemChanged.connect(self._toggled)
        self.add_button = QPushButton("+ เพิ่มขั้นตอน")
        self.add_button.setObjectName("primary")
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for block in BLOCKS.values():
            action = menu.addAction(block.name, lambda b=block.id: self.add_step(b))
            action.setToolTip(block.help)
        self.add_button.setMenu(menu)
        self.up, self.down, self.delete = QPushButton("เลื่อนขึ้น"), QPushButton("เลื่อนลง"), QPushButton("ลบ")
        self.up.clicked.connect(lambda: self.move_step(-1))
        self.down.clicked.connect(lambda: self.move_step(1))
        self.delete.clicked.connect(self.delete_step)
        buttons = QHBoxLayout()
        for b in (self.up, self.down, self.delete):
            buttons.addWidget(b)
        as_list = QWidget()
        box = QVBoxLayout(as_list)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.add_button)
        box.addWidget(self.steps, 1)
        box.addLayout(buttons)
        self.canvas = Canvas()
        self.canvas.edited.connect(self._canvas_edit)
        self.canvas.selected.connect(self._canvas_select)
        self.views = QStackedWidget()
        self.views.addWidget(self.canvas)
        self.views.addWidget(as_list)
        self.view_buttons, switch = {}, QHBoxLayout()
        switch.setSpacing(0)
        group = QButtonGroup(self)
        for name, text in (("canvas", "ผัง"), ("list", "รายการ")):
            button = QPushButton(text, checkable=True)
            button.setStyleSheet("QPushButton:checked { background: #d5e6f7; color: #10243a; font-weight: 600; }")
            button.clicked.connect(lambda _=False, n=name: self.show_view(n))
            group.addButton(button)
            switch.addWidget(button)
            self.view_buttons[name] = button
        switch.addStretch(1)
        left = QGroupBox("ขั้นตอน (ทำจากบนลงล่าง)")
        self.left = left
        box = QVBoxLayout(left)
        box.addLayout(switch)
        box.addWidget(self.views, 1)

        self.before, self.after = ImageView(), ImageView()
        self.before.clicked.connect(self._picked)
        self.before.area_selected.connect(self._picked_area)
        self.before.frame_changed.connect(self._framed)
        self._tool_step = None  # id ของขั้นที่ภาพช่องซ้ายเป็นภาพเข้า
        self.before_title, self.after_title = QLabel("ก่อนขั้นนี้"), QLabel("หลังขั้นนี้")
        images = QSplitter(Qt.Orientation.Horizontal)
        for view, title in ((self.before, self.before_title), (self.after, self.after_title)):
            title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # ข้อความยาวไม่ดันช่องภาพ
            view.hovered.connect(lambda x, y, v=view: self._hover(v, x, y))
            view.left.connect(lambda: self.pixel.clear())
            holder = QWidget()
            column = QVBoxLayout(holder)
            column.setContentsMargins(0, 0, 0, 0)
            column.addWidget(title)
            column.addWidget(view, 1)
            images.addWidget(holder)
        self.images = images
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setObjectName("message")
        self.message.hide()

        self.verdict = QLabel("-")
        self.verdict.setObjectName("verdict")
        self.verdict.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.verdict.setFixedWidth(130)  # ข้อความเปลี่ยนตามภาพสดได้โดยตารางไม่ขยับ
        self.verdict.setWordWrap(True)
        self.table = QTableWidget()
        self.columns = ()
        self._set_columns(COLUMNS[:6])
        self.no_rows = QLabel()
        self.no_rows.setObjectName("hint")
        self.no_rows.setWordWrap(True)
        self.no_rows.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rows = QStackedWidget()
        self.rows.addWidget(self.table)
        self.rows.addWidget(self.no_rows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        measured = QWidget()
        row = QHBoxLayout(measured)
        row.addWidget(self.verdict)
        row.addWidget(self.rows, 1)
        self.code = QPlainTextEdit(readOnly=True)
        self.code.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.code.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.tabs = QTabWidget()
        self.tabs.addTab(measured, "ผลที่วัดได้")
        self.tabs.addTab(self.code, "โค้ด Python")
        self.center = center = QSplitter(Qt.Orientation.Vertical)
        top = QWidget()
        column = QVBoxLayout(top)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(images, 1)
        column.addWidget(self.message)
        center.addWidget(top)
        center.addWidget(self.tabs)
        center.setSizes([560, 220])

        self.panel = ParamPanel()
        self.panel.param_changed.connect(self._param)
        self.panel.frame_changed.connect(lambda frame: self._framed(frame, True))
        self.panel.action_clicked.connect(self._auto_values)
        self.panel.input_changed.connect(self._input)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # ข้ามไปที่ช่องปรับค่าเลย
        inner = QWidget()
        column = QVBoxLayout(inner)
        column.setContentsMargins(0, 0, 6, 0)
        column.addWidget(self.panel)
        column.addStretch(1)
        scroll.setWidget(inner)
        right = QGroupBox("ปรับค่า")
        self.right = right
        column = QVBoxLayout(right)
        column.addWidget(scroll, 1)
        column.addWidget(QLabel("<b>วิธีใช้และผลของขั้นนี้</b>"))
        column.addWidget(self.panel.info)

        self.split = split = QSplitter()
        for w in (left, center, right):
            split.addWidget(w)
        split.setStretchFactor(1, 1)
        self._widths = dict(VIEW_WIDTHS)
        self.view_name = ""
        saved = settings().value("steps_view")
        self.show_view(saved if saved in VIEW_WIDTHS else "canvas", remember=False)
        self.setCentralWidget(split)
        self._zoomed = self.canvas.view
        QApplication.instance().focusChanged.connect(self._focus_moved)
        self.pixel = QLabel()
        self.timing = QLabel()
        self.statusBar().addWidget(self.pixel, 1)
        self.statusBar().addPermanentWidget(self.timing)

    def _action(self, menu, name, slot, bar=False, checkable=False):
        """name คือ id ในตารางคีย์ลัด หรือข้อความในเมนูของคำสั่งที่ไม่มีคีย์ลัด"""
        known = BY_ID.get(name)
        action = QAction(known.label if known else name, self)
        if checkable:
            action.setCheckable(True)
            action.toggled.connect(slot)
        else:
            action.triggered.connect(lambda *_: (self._finish_typing(), slot()))
        if known:
            action.setObjectName(name)
            action.setShortcuts(known.sequences())
            action.setAutoRepeat(known.repeat)
            action.setToolTip(tip(name))
            # ปุ่มที่ใช้เฉพาะบางส่วนผูกกับส่วนนั้น ส่วนอื่นจึงยังใช้ปุ่มเดียวกันตามปกติของมัน
            places = {WINDOW: (), STEPS: (self.left,), STEPS_PANEL: (self.left, self.right), NODES: (self.canvas.view, self.steps)}[known.where]
            if places:
                exact = known.where == NODES
                action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut if exact else Qt.ShortcutContext.WidgetWithChildrenShortcut)
                for place in places:
                    place.addAction(action)
            self.actions_by_id[name] = action
        menu.addAction(action)
        if bar:
            self.bar.addAction(action)
        return action

    def _menus(self):
        self.actions_by_id: dict[str, QAction] = {}
        self.shortcut_window = self.add_box = None
        self.bar = self.addToolBar("หลัก")
        self.bar.setMovable(False)
        self.bar.toggleViewAction().setEnabled(False)  # ซ่อนแล้วผู้เรียนหาทางเปิดกลับไม่เจอ
        file, edit, view, camera, run, python, sample, about = (
            self.menuBar().addMenu(t) for t in ("ไฟล์", "แก้ไข", "มุมมอง", "กล้อง", "ตรวจงาน", "Python", "ตัวอย่าง", "ช่วยเหลือ")
        )
        self._action(file, "open_image", self.open_image, bar=True)
        self.camera = self._action(camera, "camera", self._camera, bar=True, checkable=True)
        self._action(file, "บันทึกภาพผล", self.save_image)
        file.addSeparator()
        self._action(file, "new_job", self.new_job)
        self._action(file, "open_job", self.open_job, bar=True)
        self._action(file, "save_job", self.save_job, bar=True)
        self._action(file, "save_job_as", lambda: self.save_job(True))
        file.addSeparator()
        self._action(file, "ออก", self.close)

        self.undo_action = self._action(edit, "undo", lambda: self._travel(self._undo, self._redo), bar=True)
        self.redo_action = self._action(edit, "redo", lambda: self._travel(self._redo, self._undo), bar=True)
        edit.addSeparator()
        step_actions = [
            self._action(edit, name, slot)
            for name, slot in (("cut", self.cut_steps), ("copy", self.copy_steps), ("paste", self.paste_steps), ("duplicate", self.duplicate_steps))
        ]
        self._action(edit, "select_all", self.select_all)
        edit.addSeparator()
        self._action(edit, "add_step", self.ask_step)
        step_actions += [
            self._action(edit, name, slot)
            for name, slot in (
                ("toggle_step", self.toggle_steps), ("step_up", lambda: self.move_step(-1)), ("step_down", lambda: self.move_step(1)), ("delete_step", self.delete_step),
            )
        ]
        self.canvas.step_actions = [a for a in step_actions if a.objectName() != "toggle_step"]  # เมนูของผังมี เปิดใช้/ปิดใช้ อยู่แล้ว
        self.steps.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.steps.customContextMenuRequested.connect(lambda at: QMenu.exec(step_actions, self.steps.viewport().mapToGlobal(at)))
        self.up.setToolTip(tip("step_up"))
        self.down.setToolTip(tip("step_down"))
        self.delete.setToolTip(tip("delete_step", "ลบขั้นที่เลือก"))
        self.add_button.setToolTip(tip("add_step", "เลือกขั้นตอนที่จะเพิ่ม หรือพิมพ์ชื่อ"))
        for button in self.view_buttons.values():
            button.setToolTip(tip("switch_view"))

        self._action(view, "switch_view", lambda: self.show_view("list" if self.view_name == "canvas" else "canvas"))
        view.addSeparator()
        self._action(view, "zoom_in", lambda: self._zoom_target().zoom_by(1.25))
        self._action(view, "zoom_out", lambda: self._zoom_target().zoom_by(0.8))
        self._action(view, "zoom_fit", lambda: self._zoom_target().show_all())
        self._action(view, "zoom_full", lambda: self._zoom_target().zoom_full())

        self._action(python, "export", self.export, bar=True)
        self._action(python, "run_script", self.run_script, bar=True)
        self._camera_menu(camera)
        self.run_action = self._action(run, "run_mode", self.run_mode.set_on, bar=True, checkable=True)
        for name, make in samples.SAMPLES:
            self._action(sample, f"ภาพ: {name}", lambda m=make: self.load_image(m()))
        sample.addSeparator()
        self.example_action = self._action(sample, "งานสำเร็จรูป: นับแหวนและตัดสิน OK/NG", self.load_example)
        self._action(about, "shortcuts", self.show_shortcuts)
        self._action(about, "เกี่ยวกับ VisionSteps", self._about)

    # ---------- โฟกัส มุมมอง และขนาดหน้าต่าง ----------
    def keyPressEvent(self, event):
        """ปุ่มที่ไม่มีส่วนใดรับ: ปุ่มที่ผังแป้นไทยเปลี่ยนเป็นตัวอักษร"""
        name = shortcuts.WINDOWS_KEYS.get(event.nativeVirtualKey())
        held = event.modifiers()
        if name and held & Qt.KeyboardModifier.ControlModifier and not held & Qt.KeyboardModifier.AltModifier:
            return self.actions_by_id[name].trigger()
        super().keyPressEvent(event)

    @staticmethod
    def _finish_typing():
        """ใช้ค่าที่พิมพ์ค้างในช่องตัวเลขก่อนทำคำสั่ง ไม่อย่างนั้นบันทึกหรือ export จะได้ค่าเก่า"""
        widget = QApplication.focusWidget()
        if isinstance(widget, QAbstractSpinBox):
            widget.interpretText()

    def _steps_view(self):
        return self.canvas.view if self.view_name == "canvas" else self.steps

    def _focus_moved(self, _old, new):
        if new in (self.canvas.view, self.before, self.after):
            self._zoomed = new

    def _zoom_target(self):
        """ช่องภาพหรือผังที่ใช้ล่าสุด"""
        return self._zoomed if self._zoomed.isVisible() else self.before

    def show_view(self, name, remember=True):
        """สลับผังกับรายการ แต่ละแบบจำความกว้างที่ผู้ใช้ปรับไว้"""
        if name == self.view_name:
            return
        ids = self.chosen()
        had_focus = self.view_name and self.left.isAncestorOf(QApplication.focusWidget() or self)
        if self.view_name:
            self._widths[self.view_name] = self.split.sizes()
        self.view_name = name
        shown = list(VIEW_WIDTHS).index(name)
        for i in range(self.views.count()):  # หน้าที่ซ่อนอยู่ไม่กำหนดความกว้างของกล่องซ้าย
            policy = QSizePolicy.Policy.Preferred if i == shown else QSizePolicy.Policy.Ignored
            self.views.widget(i).setSizePolicy(policy, policy)
        self.views.setCurrentIndex(shown)
        self.view_buttons[name].setChecked(True)
        self._select_ids(ids)
        if had_focus:
            self._steps_view().setFocus()
        QApplication.sendPostedEvents(self.left, QEvent.Type.LayoutRequest)
        self.split.setSizes(self._widths[name])
        if remember:
            settings().setValue("steps_view", name)

    def _restore_layout(self):
        room, saved = self.screen().availableGeometry(), settings()
        geometry = saved.value("window")
        if not (isinstance(geometry, QByteArray) and self.restoreGeometry(geometry)):
            width, height = min(WINDOW_SIZE[0], room.width()), min(WINDOW_SIZE[1], room.height() - 32)  # เผื่อแถบชื่อหน้าต่าง
            self.resize(width, height)
            self.move(room.x() + (room.width() - width) // 2, room.y() + (room.height() - height - 32) // 2)

        def sizes(key, count):
            value = saved.value(key)
            try:
                numbers = [int(v) for v in value]
            except (TypeError, ValueError):
                return None
            return numbers if len(numbers) == count and all(0 <= n < 20000 for n in numbers) and sum(numbers) else None

        for name in VIEW_WIDTHS:
            self._widths[name] = sizes(f"widths_{name}", 3) or self._widths[name]
        self.split.setSizes(self._widths[self.view_name])
        for key, splitter in (("images", self.images), ("results", self.center)):
            if found := sizes(key, 2):
                splitter.setSizes(found)

    def _save_layout(self):
        self._widths[self.view_name] = self.split.sizes()
        saved = settings()
        saved.setValue("window", self.saveGeometry())
        for name, widths in self._widths.items():
            saved.setValue(f"widths_{name}", widths)
        saved.setValue("images", self.images.sizes())
        saved.setValue("results", self.center.sizes())

    def show_shortcuts(self):
        if self.shortcut_window is None:
            self.shortcut_window = ShortcutWindow(self)
        self.shortcut_window.open_at_search()

    def _camera_menu(self, menu):
        self.memory = CameraMemory()
        self.camera_info: CameraInfo | None = self.memory.last()
        self.camera_saved = self.memory.settings(self.camera_info) if self.camera_info else {}
        self.camera_driver_window = False
        self.cameras: list[CameraInfo] | None = None  # None = ยังไม่เคยอ่านรายชื่อ
        self.lister = CameraLister(self)
        self.lister.listed.connect(self._cameras_listed)
        self.camera_panel = CameraPanel(self.worker.camera_command, self)
        self.camera_panel.live_wanted.connect(lambda: self.camera.setChecked(True))
        self.camera_menu = menu
        menu.addSeparator()
        self.camera_menu.aboutToShow.connect(self.lister.refresh)
        self.camera_group = QActionGroup(self)
        self.camera_end = self.camera_menu.addSeparator()
        self._action(self.camera_menu, "ตั้งค่ากล้อง", self._show_camera_panel)
        button = self.bar.widgetForAction(self.camera)
        button.setMenu(self.camera_menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self._fill_camera_menu()
        self._camera_state("off")

    # ---------- แก้ไขขั้นตอน ----------
    @property
    def index(self) -> int | None:
        i = self.steps.currentRow()
        return i if 0 <= i < len(self.pipe.steps) else None

    def _snapshot(self):
        return json.dumps(self.pipe.to_dict(), sort_keys=True)

    def _checkpoint(self, key="", state=None):
        """เก็บสถานะก่อนแก้ ลากแถบเลื่อนต่อเนื่องนับเป็นการแก้ครั้งเดียว"""
        now = time.monotonic()
        if not (key and key == self._last_edit[0] and now - self._last_edit[1] < 0.8):
            self._undo.append(state or self._snapshot())
            del self._undo[:-100]
        self._last_edit = (key, now)
        self._redo.clear()

    def _locked(self) -> bool:
        """โหมดตรวจงานล็อกงานไว้ การแก้ทุกทางหยุดที่นี่ แม้ปุ่มหรือคำสั่งจะหลุดมาได้"""
        if self.run_mode.active:
            self._say("อยู่ในโหมดตรวจงาน แก้งานไม่ได้ ออกจากโหมดก่อน")
        return self.run_mode.active

    def _travel(self, source, target):
        if source and not self._locked():
            target.append(self._snapshot())
            self.pipe = Pipeline.from_dict(json.loads(source.pop()))
            self._last_edit = ("", 0.0)
            self.refresh(max(self.steps.currentRow(), 0))

    def chosen(self) -> list[int]:
        """id ของขั้นที่เลือก เรียงตามลำดับในงาน ว่าง = ภาพต้นฉบับ"""
        if self.view_name == "canvas":
            return self.canvas.chosen()
        rows = {self.steps.row(i) for i in self.steps.selectedItems()} or {self.index}
        return [s.id for i, s in enumerate(self.pipe.steps) if i in rows]

    def _select_ids(self, ids):
        """เลือกหลายขั้นในมุมมองที่เปิดอยู่ ขั้นที่แผงปรับค่าแสดงไม่เปลี่ยน"""
        if len(ids) < 2:
            return
        self.steps.blockSignals(True)
        for i, step in enumerate(self.pipe.steps):
            self.steps.item(i).setSelected(step.id in ids)
        self.steps.blockSignals(False)
        self.canvas.select_many(ids)

    def _say(self, text):
        self.statusBar().showMessage(text, 6000)

    def select_all(self):
        if self.pipe.steps:
            if self.index is None:
                self.steps.setCurrentRow(0)
            self._select_ids([s.id for s in self.pipe.steps])

    def toggle_steps(self):
        ids = self.chosen()
        if ids and self.index is not None:
            on = not self.pipe.steps[self.index].enabled

            def change(pipe):
                for s in pipe.steps:
                    if s.id in ids:
                        s.enabled = on

            self._canvas_edit(change)
            self._select_ids(ids)

    def copy_steps(self) -> bool:
        ids = self.chosen()
        if not ids:
            self._say("เลือกขั้นตอนที่จะคัดลอกก่อน")
            return False
        text = json.dumps(self.pipe.pick(ids).to_dict(), ensure_ascii=False)
        # ใช้ setText ไม่ใช้ setMimeData เพราะ QMimeData ที่สร้างจาก Python ค้างในคลิปบอร์ดแล้วโปรแกรมล้มตอนปิด
        QApplication.clipboard().setText(text)
        self._say(f"คัดลอก {len(ids)} ขั้นแล้ว")
        return True

    def cut_steps(self):
        if self.copy_steps():
            self.delete_step()

    def paste_steps(self):
        text = QApplication.clipboard().text()
        if "VisionSteps" not in text[:CLIPBOARD_LIMIT]:
            return self._say("ยังไม่มีขั้นตอนให้วาง คัดลอกขั้นตอนก่อน")
        try:
            if len(text) > CLIPBOARD_LIMIT:
                raise ValueError("ข้อมูลใหญ่เกินไป")
            part = Pipeline.from_dict(json.loads(text))  # ตรวจเหมือนเปิดไฟล์งาน
        except (ValueError, RecursionError) as e:
            return self._error(f"วางขั้นตอนไม่ได้: {e}")
        self._paste(part)

    def duplicate_steps(self):
        if ids := self.chosen():
            self._paste(self.pipe.pick(ids))
        else:
            self._say("เลือกขั้นตอนที่จะทำสำเนาก่อน")

    def _paste(self, part):
        if not part.steps or self._locked():
            return
        ids = self.chosen()
        rows = [i + 1 for i, s in enumerate(self.pipe.steps) if s.id in ids]
        at = max(rows, default=0 if self.view_name == "canvas" else len(self.pipe.steps))
        new = []

        def change(pipe):
            new.extend(pipe.paste(part, at))
            return new[-1]

        self._canvas_edit(change)
        self._select_ids(new)

    def ask_step(self):
        if self.add_box is None:
            self.add_box = AddStepBox(self)
            self.add_box.chosen.connect(self._add_named)
        self.add_box.ask(self.left.mapToGlobal(QPoint(12, 70)))

    def _add_named(self, block_id):
        if self.view_name == "canvas":
            self.canvas.add_after(block_id)
        else:
            self.add_step(block_id)
        self._steps_view().setFocus()

    def _canvas_edit(self, change):
        """การแก้จากผัง: change(pipe) คืน id ของขั้นที่จะเลือก หรือ None ให้เลือกขั้นเดิม"""
        if self._locked():
            return self.canvas.sync(self.pipe, self._current_id())  # ผังอาจขยับไปก่อนแล้ว
        state = self._snapshot()
        current = self._current_id()
        try:
            chosen = change(self.pipe)
        except StepError as e:
            self.pipe = Pipeline.from_dict(json.loads(state))
            self.refresh(self.steps.currentRow())
            return self.canvas.say(str(e))
        if self._snapshot() != state:
            self._checkpoint(state=state)
            current = current if chosen is None else chosen
            self.refresh(next((i for i, s in enumerate(self.pipe.steps) if s.id == current), -1))

    def _canvas_select(self, step_id):
        self.steps.setCurrentRow(next((i for i, s in enumerate(self.pipe.steps) if s.id == step_id), -1))

    def add_step(self, block_id):
        if self._locked():
            return
        self._checkpoint()
        at = len(self.pipe.steps) if self.index is None else self.index + 1
        self.pipe.add(block_id, at=at)
        self.refresh(at)

    def move_step(self, offset):
        if self._locked():
            return
        if len(self.chosen()) > 1:
            return self._say("เลื่อนได้ทีละขั้น เลือกขั้นเดียวก่อน")
        if self.index is not None and 0 <= self.index + offset < len(self.pipe.steps):
            self._checkpoint()
            upper = min(self.index, self.index + offset)
            a, b = self.pipe.steps[upper:upper + 2]
            if a.pos and b.pos and a.id in (self.pipe.wire(upper + 1, p.key) for p in b.block.ports):
                a.pos, b.pos = b.pos, a.pos  # อยู่สายเดียวกัน สลับที่บนผังด้วย สายจะได้ไม่ไขว้
            self.refresh(self.pipe.move(self.index, offset))

    def delete_step(self):
        if self._locked():
            return
        ids = self.chosen()
        if self.view_name == "canvas" and (len(ids) > 1 or not ids):
            return self.canvas.delete()
        if ids:
            self._checkpoint()
            for step_id in ids:
                at = next(i for i, s in enumerate(self.pipe.steps) if s.id == step_id)
                self.pipe.remove(at)
            self.refresh(at)

    def _toggled(self, item):
        i = self.steps.row(item)
        on = item.checkState() == Qt.CheckState.Checked
        if self.pipe.steps[i].enabled != on and self._locked():
            return self.refresh(i)
        if self.pipe.steps[i].enabled != on:
            self._checkpoint()
            self.pipe.steps[i].enabled = on
            self._changed()

    def _param(self, key, value):
        merge = f"{self.pipe.steps[self.index].id}.{key}"
        if self.panel.gesture:  # ลากครั้งเดียวกันนับเป็นการแก้ครั้งเดียว แม้หยุดค้างนาน
            merge += f"#{self.panel.gesture}"
            if self._last_edit[0] == merge:
                self._last_edit = (merge, time.monotonic())
        self._set_params({key: value}, merge)

    def _set_params(self, values, merge=""):
        if self._locked():
            return self.panel.show_step(self.pipe, self.index)
        step = self.pipe.steps[self.index]
        new = step.block.clean({**step.params, **values})
        if new == step.params:
            return
        self._checkpoint(merge)
        changed = {k for k in new if new[k] != step.params[k]}
        step.params = new
        if any(q.show_if and q.show_if[0] in changed for q in step.block.params):
            self.panel.show_step(self.pipe, self.index)
        self._show_tool()
        self._changed()

    def _input(self, key, value):
        if self._locked():
            return self.panel.show_step(self.pipe, self.index)
        self._checkpoint()
        self.pipe.steps[self.index].inputs[key] = value
        self._changed()

    def _picked(self, x, y):
        if step := self._tool_target():
            self._use_pick(step, step.block.pick(self.before.image, x, y, step.params))

    def _picked_area(self, area):
        if step := self._tool_target():
            self._use_pick(step, step.block.pick_area(self.before.image, area, step.params))

    def _use_pick(self, step, values):
        if values:
            self._set_params(values)
        elif step.block.tool == "area":
            self.statusBar().showMessage(f"ตรงนี้เลือกไม่ได้ {step.block.tool_hint}", 4000)

    def _framed(self, frame, small_step):
        """กรอบใหม่จากการลาก (แก้ 1 ครั้ง) หรือจากแป้นพิมพ์ (กดรัวนับเป็นครั้งเดียว)"""
        step = self._tool_target()
        if step and frame != step.block.frame(self._before_size(), step.params):
            self._set_params(step.block.set_frame(self._before_size(), frame), f"{step.id}.frame" if small_step else "")

    def _auto_values(self):
        step = self._tool_target()
        result = self.results.get(step.id) if step else None
        if result and result.output and (values := step.block.action(result.output, step.params)):
            self._set_params(values)

    def _before_size(self):
        h, w = self.before.image.shape[:2]
        return w, h

    def _tool_target(self):
        """ขั้นที่เลือก ถ้าภาพในช่องซ้ายเป็นภาพเข้าของขั้นนี้จริง ไม่ใช่ภาพค้างจากขั้นอื่น"""
        step = None if self.index is None or self.run_mode.active else self.pipe.steps[self.index]
        return step if step and step.id == self._tool_step and self.before.image is not None else None

    def _show_tool(self):
        """ให้เครื่องมือบนภาพและแผงปรับค่าตรงกับค่าปัจจุบันของขั้นที่เลือก"""
        step = self._tool_target()
        tool, size = step.block.tool if step else "", self._before_size() if step else None
        self.before.set_tool(tool, step.block.frame(size, step.params) if tool == "frame" else None)
        self.before_title.setText("ก่อนขั้นนี้" + (f"  |  {step.block.tool_hint}" if tool else ""))
        self.before_title.setToolTip(step.block.tool_help if tool else "")
        result = self.results.get(step.id) if step else None
        selected = None if self.index is None else self.pipe.steps[self.index]
        self.panel.show_live(selected, result.output if result else None, size)

    def refresh(self, row=0):
        """สร้างรายการขั้นตอนใหม่หลังเพิ่ม ลบ ย้าย หรือเปิดงาน row = -1 คือเลือกภาพต้นฉบับ"""
        settle(self.pipe)
        self.steps.blockSignals(True)
        self.steps.clear()
        for step in self.pipe.steps:
            item = QListWidgetItem()
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if step.enabled else Qt.CheckState.Unchecked)
            self.steps.addItem(item)
        self.steps.setCurrentRow(min(row, len(self.pipe.steps) - 1))
        self.steps.blockSignals(False)
        self._label_steps()
        self.panel.show_step(self.pipe, self.index)
        self._buttons()
        self._changed()

    def _buttons(self):
        i, n = self.index, len(self.pipe.steps)
        self.up.setEnabled(i is not None and i > 0)
        self.down.setEnabled(i is not None and i < n - 1)
        self.delete.setEnabled(i is not None)

    def _selected(self, _row):
        self.panel.show_step(self.pipe, self.index)
        self._buttons()
        self.canvas.select(self._current_id())
        self._show_images()

    def _current_id(self):
        return SOURCE if self.index is None else self.pipe.steps[self.index].id

    def _changed(self):
        self.canvas.sync(self.pipe, self._current_id())
        self.undo_action.setEnabled(bool(self._undo))
        self.redo_action.setEnabled(bool(self._redo))
        name = self.job_path.stem if self.job_path else "งานใหม่"
        self.setWindowTitle(f"{name}{'*' if self._snapshot() != self._saved else ''} - VisionSteps {__version__}")
        self._show_code()
        self.worker.set_pipeline(self.pipe)

    def _show_code(self):
        try:
            self.code.setPlainText(to_python(self.pipe, camera=self._export_camera()))
        except StepError as e:
            self.code.setPlainText(f"# ยังสร้างโค้ดไม่ได้\n# {e}")

    # ---------- แสดงผล ----------
    def _show_results(self, source, results, ms):
        self.source, self.results = source, results
        h, w = source.shape[:2]
        self.timing.setText(f"{w} × {h} px   ประมวลผล {ms:.1f} ms")
        self._label_steps()
        self._show_images()
        self.worker.shown()

    def _label_steps(self):
        self.steps.blockSignals(True)
        for i, step in enumerate(self.pipe.steps):
            result, mark = self.results.get(step.id), ""
            if step.enabled and result:
                mark = "  ✖" if result.error else "  ⚠" if result.warning else ""
            self.steps.item(i).setText(f"{i + 1}. {step.block.name}{mark}")
        self.steps.blockSignals(False)
        self.canvas.show_results(self.results, self.source)

    def _show_images(self):
        step = None if self.index is None else self.pipe.steps[self.index]
        result = self.results.get(step.id) if step and step.enabled else None
        before, after, note, objects, verdict, summary = self.source, None, "", [], None, ""
        if result:
            before = result.input_image if result.input_image is not None else self.source
            after = result.output.image if result.output else None
            note = result.error or result.warning
        elif step is None:
            after = self.source
        elif not step.enabled:
            before = after = self._passed_image(step)
            note = "ขั้นนี้ปิดอยู่ ภาพผ่านไปโดยไม่เปลี่ยน ติ๊กถูกที่ขั้นนี้หรือกด Space เพื่อเปิดใช้"
        for r in self.results.values():
            if r.output and r.output.objects is not None:
                objects = r.output.objects
            if r.output and r.output.result:
                verdict, summary = r.output.result, r.output.summary
        self.before.set_image(before)
        self.after.set_image(after)
        self._tool_step = step.id if result and result.input_image is not None else None
        self._show_tool()
        self.message.setText(note)
        self.message.setVisible(bool(note))
        measured = any(r.output and r.output.objects is not None for r in self.results.values())
        lines = (summary or f"{len(objects)} ชิ้น").replace("\n", "<br>")
        self.verdict.setText(f"{verdict or 'พบ'}<br><span style='font-size:12pt'>{lines}</span>" if measured else "ยังไม่วัด")
        self.rows.setCurrentIndex(0 if objects else 1)
        self.no_rows.setText(
            "ไม่พบชิ้นงาน ดูภาพหลังขั้นแยกวัตถุว่าชิ้นงานเป็นสีขาว และตรวจช่วงพื้นที่ที่ขั้นหาและวัดวัตถุ" if measured
            else "เพิ่มขั้น \"หาและวัดวัตถุ\" แล้วขนาดของแต่ละชิ้นจะแสดงที่นี่"
        )
        self.verdict.setStyleSheet({"OK": "background:#1b7f3b;color:white", "NG": "background:#c62828;color:white"}.get(verdict, ""))
        shown = objects[:500]
        self._set_columns(table_columns(shown) if shown else self.columns)
        self.table.setRowCount(len(shown))
        for r, obj in enumerate(shown):
            for c, (key, _, _) in enumerate(self.columns):
                value = obj.get(key, "")
                item = QTableWidgetItem(f"{value:g}" if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value))
                if isinstance(value, str) and value:
                    # ข้อความยาวถูกตัดในช่องแคบ ข้อความจาก QR เชื่อถือไม่ได้ จึงไม่ให้ Qt ตีความเป็น HTML
                    item.setToolTip(f"<p style='white-space:pre-wrap'>{html.escape(value[:2000])}</p>")
                self.table.setItem(r, c, item)

    def _set_columns(self, columns):
        """เปลี่ยนหัวตารางเมื่อชุดค่าที่วัดได้เปลี่ยน เช่น เพิ่มขั้นแปลงหน่วย"""
        if columns == self.columns:
            return
        self.columns = columns
        header = self.table.horizontalHeader()
        # มีทั้ง px และ มม. (10 คอลัมน์) ใช้หัวสองบรรทัด ชื่อบน หน่วยล่าง ทุกช่องกว้างพอดีเนื้อหา
        two_lines = any(unit.startswith("มม") for _, _, unit in columns)
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels([f"{SHORT.get(key, title)}\n{unit}" if two_lines and unit else title for key, title, unit in columns])
        wide = "text" in [c[0] for c in columns]  # ข้อความที่อ่านได้ยาวกว่าตัวเลข ให้ช่องนี้ได้ที่ว่างทั้งหมด
        header.setStretchLastSection(two_lines and not wide)
        for c, (key, title, unit) in enumerate(columns):
            fit = (two_lines or wide or key.startswith("diameter")) and key != "text"  # หัวยาว ห้ามตัด
            header.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents if fit else QHeaderView.ResizeMode.Stretch)
            self.table.horizontalHeaderItem(c).setToolTip(f"{title} หน่วย {unit}" if unit else title)

    def _passed_image(self, step):
        """ภาพที่ผ่านขั้นที่ปิดไว้ไปให้ขั้นถัดไป"""
        ref = self.pipe._image_ref(self.index, step.inputs.get("image", "prev"))
        if ref == SOURCE:
            return self.source
        result = self.results.get(ref)
        return result.output.image if result and result.output else None

    def _hover(self, view, x, y):
        value = view.image[y, x]
        if view.image.ndim == 2:
            self.pixel.setText(f"x {x}  y {y}   ความสว่าง {value}")
        else:
            h, s, v = cv2.cvtColor(value.reshape(1, 1, 3), cv2.COLOR_BGR2HSV)[0, 0]
            self.pixel.setText(f"x {x}  y {y}   R {value[2]}  G {value[1]}  B {value[0]}   H {h}  S {s}  V {v}")

    # ---------- ภาพและกล้อง ----------
    def load_image(self, image):
        self.camera.blockSignals(True)
        self.camera.setChecked(False)
        self.camera.blockSignals(False)
        self._camera_state("off")
        self.source = image
        self.worker.set_image(image)

    def open_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "เปิดภาพ", "", PATTERN)
        if path:
            self.open_image_file(path)

    def open_image_file(self, path):
        try:
            self.load_image(read_image(path))
        except ValueError as e:
            return self._error(str(e))
        self._say(f"เปิดภาพ {Path(path).name} แล้ว")

    def _camera(self, on):
        if on:
            self._open_camera()
        else:
            self._camera_state("off")
            self.worker.set_image(self.source)

    def _open_camera(self):
        self._camera_state("opening")
        start = self.memory.start(self.camera_info) if self.camera_info else {}
        self.worker.set_camera(self.camera_info, self.camera_saved, start)

    def _choose_camera(self, info):
        same = info.same(self.camera_info)
        if not same:
            self.camera_info, self.camera_saved = info, self.memory.settings(info)
        if not self.camera.isChecked():
            self.camera.setChecked(True)
        elif not same:
            self._open_camera()

    def _camera_failed(self, text):
        self.load_image(self.source)
        self._error(text)

    def _is_current(self, info) -> bool:
        """สัญญาณจากกล้องตัวเก่าอาจมาถึงหลังผู้ใช้เลือกตัวใหม่"""
        return self.camera.isChecked() and (self.camera_info is None or info.same(self.camera_info))

    def _camera_lost(self, info):
        if self._is_current(info):
            self._camera_state("lost")

    def _camera_waiting(self, on):
        self.camera_driver_window = on
        if on:
            self.statusBar().showMessage("ปิดหน้าต่างตั้งค่าของกล้องก่อน แล้วโปรแกรมจะทำงานต่อ")
        else:
            self.statusBar().clearMessage()

    def _camera_opened(self, info):
        if self._is_current(info):
            if self.camera_info is None:
                self.camera_saved = {}
            self.camera_info = info
            self.memory.remember(info)
            self._camera_state("live")
            self._fill_camera_menu()
            self._show_code()

    def _camera_reported(self, report):
        self.camera_driver_window = report.driver_window
        self.memory.save(report.info, report.saved, report.start)
        if self._is_current(report.info):
            self.camera_saved = report.saved
            self.camera_panel.show_report(report)
            self._show_code()

    def _camera_state(self, state):
        """off, opening, live หรือ lost"""
        self.run_mode.camera_state(state)
        name = self.camera_info.name if self.camera_info else ""
        short = name if len(name) <= 28 else name[:27] + "…"
        self.camera.setText(f"{'กล้องหลุด' if state == 'lost' else 'กล้องสด'}{': ' + short if short else ''}")
        self.camera.setToolTip(tip("camera", f"{name or 'กล้องสด'}\nกดเพื่อเปิด กดอีกครั้งเพื่อหยุดที่ภาพล่าสุด ลูกศรด้านข้างใช้เลือกกล้อง"))
        self.camera_panel.set_state(state, name)
        if state == "lost":
            self.statusBar().showMessage(f"{name} หลุด เสียบสายกลับ โปรแกรมจะเปิดต่อให้เอง")
        else:
            self.statusBar().clearMessage()

    def _cameras_listed(self, found):
        self.cameras = found
        now = next((c for c in found if c.same(self.camera_info)), None)
        if now and now != self.camera_info and not self.camera.isChecked():  # เสียบช่องเดิมแต่หมายเลขเปลี่ยน
            self.camera_info = now
            self._camera_state("off")
            self._show_code()
        self._fill_camera_menu()

    def _fill_camera_menu(self):
        for action in self.camera_group.actions():
            self.camera_group.removeAction(action)
            self.camera_menu.removeAction(action)
            action.deleteLater()
        items = [(c.name, c) for c in self.cameras or ()]
        if not items:
            items = [("กำลังค้นหากล้อง" if self.cameras is None else "ไม่พบกล้อง เสียบสายแล้วเปิดเมนูนี้ใหม่", None)]
        for text, info in items:
            action = QAction(text.replace("&", "&&"), self.camera_group)
            if info is None:
                action.setEnabled(False)
            else:
                action.setCheckable(True)
                action.setChecked(info.same(self.camera_info))
                action.triggered.connect(lambda *_, c=info: self._choose_camera(c))
            self.camera_menu.insertAction(self.camera_end, action)

    def _show_camera_panel(self):
        self.camera_panel.show()
        self.camera_panel.raise_()
        self.camera_panel.activateWindow()

    def _export_camera(self):
        """กล้องและค่าที่จะใส่ในไฟล์ .py หรือ None ถ้ายังไม่เคยใช้กล้อง"""
        return (self.camera_info, self.camera_saved) if self.camera_info else None

    def save_image(self):
        image = self.after.image
        if image is None:
            return self._error("ยังไม่มีภาพผลของขั้นที่เลือก")
        image = image.copy()
        path, _ = QFileDialog.getSaveFileName(self, "บันทึกภาพผลของขั้นที่เลือก", "result.png", "PNG (*.png)")
        if path:
            self._write(lambda: write_png(path, image))

    # ---------- งาน ----------
    def _may_discard(self) -> bool:
        if self._snapshot() == self._saved:
            return True
        box = QMessageBox(QMessageBox.Icon.Question, "VisionSteps", "งานนี้ยังไม่ได้บันทึก", parent=self)
        save = box.addButton("บันทึก", QMessageBox.ButtonRole.AcceptRole)
        drop = box.addButton("ไม่บันทึก", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("ยกเลิก", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return self.save_job() if box.clickedButton() is save else box.clickedButton() is drop

    def _replace(self, pipe, path):
        self.run_mode.job_replaced()
        settle(pipe)
        self.pipe, self.job_path = pipe, path
        self.canvas.reset_view()
        self._undo.clear()
        self._redo.clear()
        self._saved = self._snapshot()
        self.refresh(len(pipe.steps) - 1)

    def new_job(self):
        if self._may_discard():
            self._replace(Pipeline(), None)

    def load_example(self):
        if self._may_discard():
            self.load_image(samples.washers())
            self._replace(samples.example(), None)

    def open_job(self):
        if not self._may_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "เปิดงาน", "", JOB_FILTER)
        if path:
            self._load_job(path)

    def _load_job(self, path):
        try:
            self._replace(Pipeline.from_dict(json.loads(Path(path).read_text(encoding="utf-8"))), Path(path))
        except (OSError, ValueError, RecursionError) as e:
            return self._error(f"เปิดงานไม่ได้: {e}")
        self._say(f"เปิดงาน {Path(path).name} แล้ว ไฟล์งานไม่เก็บภาพ ถ้าจะใช้ภาพอื่นกด {BY_ID['open_image'].text()}")

    # ---------- ลากไฟล์มาวาง ----------
    @staticmethod
    def _droppable(mime) -> tuple[str, str]:
        """(ไฟล์งาน, ไฟล์ภาพ) ตัวแรกของแต่ละชนิดที่ลากมา ว่าง = ไม่มี"""
        paths = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]

        def first(suffixes):
            return next((p for p in paths if Path(p).suffix.lower() in suffixes), "")

        return first((".vsteps",)), first(SUFFIXES)

    def dragEnterEvent(self, event):
        job, image = self._droppable(event.mimeData())
        if job or image:
            event.acceptProposedAction()
            self.statusBar().showMessage("ปล่อยเพื่อเปิด " + " และ ".join(Path(p).name for p in (job, image) if p))

    def dragLeaveEvent(self, event):
        self.statusBar().clearMessage()

    def dropEvent(self, event):
        job, image = self._droppable(event.mimeData())
        self.statusBar().clearMessage()
        event.acceptProposedAction()
        self.activateWindow()
        QTimer.singleShot(0, lambda: self.open_files(job, image))  # กล่องข้อความต้องไม่ทำให้ต้นทางที่ลากมาค้าง

    def open_files(self, job, image):
        if job and self.run_mode.active:
            self._error("อยู่ในโหมดตรวจงาน ออกจากโหมดก่อนแล้วค่อยเปิดงานอื่น")
            job = ""
        if job and self._may_discard():
            self._load_job(job)
        if image:
            self.open_image_file(image)

    def save_job(self, as_new=False) -> bool:
        path = self.job_path
        if path is None or as_new:
            name, _ = QFileDialog.getSaveFileName(self, "บันทึกงาน", str(path or "งาน.vsteps"), JOB_FILTER)
            if not name:
                return False
            path = Path(name)
        text = json.dumps(self.pipe.to_dict(), ensure_ascii=False, indent=2)
        if not self._write(lambda: path.write_text(text, encoding="utf-8")):
            return False
        self.job_path, self._saved = path, self._snapshot()
        self._changed()
        self._say(f"บันทึก {path.name} แล้ว")
        return True

    # ---------- Python ----------
    def export_to(self, path: Path) -> Path:
        """เขียน .py พร้อมภาพที่ใช้อยู่ ไว้ข้างกัน เปิดรันได้ทันที"""
        image = path.with_name(path.stem + "_input.png")
        code = to_python(self.pipe, image.name, self._export_camera())
        write_png(image, self.source)
        path.write_text(code, encoding="utf-8")
        return image

    def export(self):
        try:
            to_python(self.pipe)
        except StepError as e:
            return self._error(str(e))
        name, _ = QFileDialog.getSaveFileName(self, "Export .py", "inspect_part.py", "Python (*.py)")
        if not name:
            return
        path = Path(name)
        image = path.with_name(path.stem + "_input.png")
        if image.exists() and QMessageBox.question(self, "VisionSteps", f"มีไฟล์ {image.name} อยู่แล้ว ให้เขียนทับไหม") != QMessageBox.StandardButton.Yes:
            return
        if self._write(lambda: self.export_to(path)):
            self.statusBar().showMessage(f"บันทึก {path.name} และ {image.name} แล้ว กด {BY_ID['run_script'].text()} เพื่อลองรัน", 8000)

    def run_script(self):
        if self._process is not None:
            return self._error("ยังมีไฟล์ .py รันอยู่ ปิดหน้าต่างภาพของไฟล์นั้นก่อน")
        path, _ = QFileDialog.getOpenFileName(self, "เลือกไฟล์ .py ที่เชื่อถือได้", "", "Python (*.py)")
        if path:
            self.start_script(path, self._script_done)

    def start_script(self, path, finished):
        log = Path(tempfile.mkdtemp(prefix="visionsteps-")) / "log.txt"
        args = ["--run-script", str(path), "--log", str(log)]
        if not getattr(sys, "frozen", False):
            args = ["-m", "visionsteps", *args]
        self._process = QProcess(self)

        def end(code, _status=None):
            text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
            log.unlink(missing_ok=True)
            log.parent.rmdir()
            self._process = None
            finished(code, text)

        self._process.finished.connect(end)
        self._process.start(sys.executable, args)
        self.statusBar().showMessage("กำลังรันไฟล์ .py", 4000)

    def _script_done(self, code, text):
        box = QMessageBox(self)
        box.setWindowTitle("ผลการรันไฟล์ .py")
        box.setIcon(QMessageBox.Icon.Warning if code else QMessageBox.Icon.Information)
        box.setText("รันแล้วมีข้อผิดพลาด" if code else "รันเสร็จแล้ว")
        box.setInformativeText(text[-3000:] or "ไม่มีข้อความจากโปรแกรม")
        box.exec()

    # ---------- อื่นๆ ----------
    def _write(self, action) -> bool:
        try:
            action()
            return True
        except OSError as e:
            self._error(f"บันทึกไม่ได้: {e}")
            return False

    def _error(self, text):
        QMessageBox.warning(self, "VisionSteps", text)

    def _about(self):
        QMessageBox.about(
            self, "เกี่ยวกับ VisionSteps",
            f"<b>VisionSteps {__version__}</b><br>ฝึกประมวลผลภาพทีละขั้น แล้วส่งออกเป็นโค้ด Python<br><br>"
            "สัญญาอนุญาต MIT ใช้ OpenCV, NumPy และ Qt (PySide6, LGPLv3) ดูโฟลเดอร์ licenses<br>"
            "ใช้เพื่อการเรียนและทดลอง ยังไม่ได้ทดสอบสำหรับตัดสินชิ้นงานจริงในไลน์ผลิต",
        )

    def closeEvent(self, event):
        self._finish_typing()
        if not self._may_discard():
            return event.ignore()
        if self.camera_driver_window:  # ปิดกล้องตอนนี้ OpenCV จะล้ม
            self._error("ปิดหน้าต่างตั้งค่าของกล้องก่อน แล้วปิดโปรแกรมอีกครั้ง")
            return event.ignore()
        if self._process is not None:
            self._process.finished.disconnect()
            self._process.kill()
            self._process.waitForFinished(2000)
        self.run_mode.leave()  # ปิดไฟล์บันทึกผล และคืนขนาดช่องก่อนจำ
        self._save_layout()
        self.worker.stop()
        event.accept()
