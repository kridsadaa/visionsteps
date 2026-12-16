"""หน้าต่างตั้งค่ากล้อง แสดงเฉพาะรายการที่กล้องตัวที่ใช้อยู่ปรับได้จริง"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget

from .cameras import BY_KEY, SETTINGS

SIZES = ((640, 480), (800, 600), (1280, 720), (1280, 960), (1600, 1200), (1920, 1080), (2560, 1440), (2592, 1944), (3840, 2160))
RATES = (0, 5, 10, 15, 24, 30, 60)


def show_value(key, value) -> str:
    if key == "size":
        return f"{value[0]} × {value[1]}"
    if key == "fps":
        return f"{value}" if value else "ให้กล้องเลือก"
    if isinstance(value, bool):
        return "เปิด" if value else "ปิด"
    return str(value)


class CameraPanel(QDialog):
    """ส่งทุกการแก้ผ่าน command(name, key, value) ซึ่งคืนหมายเลขคำสั่ง และแสดงค่าที่กล้องตอบกลับมา"""

    live_wanted = Signal()

    def __init__(self, command, parent=None):
        super().__init__(parent)
        self._command = command
        self._number = 0  # คำสั่งล่าสุดที่ส่งไป
        self._live = False
        self._keys, self._editors = [], {}
        self.setWindowTitle("ตั้งค่ากล้อง")
        self.setMinimumWidth(400)

        self.name, self.status, self.note = QLabel(), QLabel(), QLabel()
        for label in (self.name, self.status, self.note):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
        self.name.setStyleSheet("font-weight: 700")
        self.status.setObjectName("hint")
        self.note.setObjectName("message")
        self.open_button = QPushButton("เปิดกล้องสด")
        self.open_button.setObjectName("primary")
        self.open_button.clicked.connect(self.live_wanted)
        self.missing = QLabel()
        self.missing.setObjectName("hint")
        self.missing.setWordWrap(True)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.reset_button = QPushButton("กลับค่าเริ่มต้น")
        self.reset_button.setToolTip("กลับไปใช้ค่าก่อนที่ VisionSteps จะแก้ และลืมค่าที่ตั้งไว้ของกล้องตัวนี้")
        self.reset_button.clicked.connect(lambda: self._send("reset"))
        self.driver_button = QPushButton("ตั้งค่าเพิ่มเติมของกล้อง")
        self.driver_button.setToolTip("เปิดหน้าต่างที่มากับไดรเวอร์กล้อง ค่าที่แก้ในนั้น VisionSteps ไม่ได้จำไว้")
        self.driver_button.clicked.connect(lambda: self._send("driver"))
        buttons = QHBoxLayout()
        for button in (self.reset_button, self.driver_button):
            button.setAutoDefault(False)
            buttons.addWidget(button)
        self.open_button.setAutoDefault(False)

        column = QVBoxLayout(self)
        for w in (self.name, self.status, self.open_button, self.note):
            column.addWidget(w)
        column.addWidget(self._scroll, 1)
        column.addWidget(self.missing)
        column.addLayout(buttons)
        self.set_state("off", "")
        self.resize(430, 620)

    # ---------- สถานะกล้อง ----------
    def set_state(self, state, name):
        """off, opening, live หรือ lost"""
        self._live = state == "live"
        self.name.setText(name or "ยังไม่ได้เลือกกล้อง")
        self.status.setText({
            "off": "เปิดกล้องสดก่อน จึงจะเห็นว่ากล้องปรับอะไรได้บ้าง",
            "opening": "กำลังเปิดกล้อง",
            "live": "กำลังตรวจว่ากล้องปรับอะไรได้บ้าง ภาพอาจกะพริบครู่หนึ่ง",
            "lost": "กล้องหลุด เสียบสายกลับ โปรแกรมจะเปิดต่อให้เอง",
        }[state])
        self.open_button.setVisible(state == "off")
        self._build([])
        self._note("")
        self.missing.hide()
        self.reset_button.setEnabled(False)
        self.driver_button.setEnabled(False)
        if self._live and self.isVisible():
            self._send("probe")

    def showEvent(self, event):
        super().showEvent(event)
        if self._live:
            self._send("probe")

    def _send(self, name, key=None, value=None):
        self._number = self._command(name, key, value)

    def _note(self, text):
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def show_rate(self, size, fps):
        if self._live:
            self.status.setText(f"ได้จริง {size[0]} × {size[1]} px ประมาณ {fps:.0f} ภาพต่อวินาที (รวมเวลาประมวลผล)")

    # ---------- ค่าที่กล้องตอบกลับ ----------
    def show_report(self, report):
        if not self._live or report.number < self._number:
            return  # มีการแก้ที่ใหม่กว่ารออยู่
        values = report.values
        if list(values) != self._keys:
            self._build(list(values))
            self.status.setText("กำลังวัดความเร็วภาพ")
            missing = [s.label for s in SETTINGS if s.key not in values]
            self.missing.setText("กล้องตัวนี้ไม่ให้ปรับ: " + ", ".join(missing))
            self.missing.setVisible(bool(missing))
        for key, value in values.items():
            self._show(key, value)
            manual = self._editors.get(BY_KEY[key].auto)
            if manual is not None:
                on = values[BY_KEY[key].auto]
                self._editors[key].setEnabled(not on)
                self._editors[key].setToolTip("กล้องปรับให้เองอยู่ ปิดโหมดอัตโนมัติก่อนจึงจะตั้งเองได้" if on else BY_KEY[key].help)
        self._scroll.setEnabled(not report.driver_window)
        self.reset_button.setEnabled(not report.driver_window)
        self.driver_button.setVisible(report.has_driver_window)
        self.driver_button.setEnabled(not report.driver_window)
        if report.driver_window:
            self._note("หน้าต่างของกล้องเปิดอยู่ (อาจอยู่หลังหน้าต่างนี้) ปิดหน้าต่างนั้นก่อนจึงจะปรับตรงนี้ต่อได้")
        elif report.refused is None:
            self._note("")
        elif report.refused[0] == "driver":
            self._note("กล้องตัวนี้ไม่มีหน้าต่างตั้งค่าเพิ่มเติม")
        else:
            key, wanted = report.refused
            now = f" ตอนนี้ใช้ {show_value(key, values[key])}" if key in values else ""
            self._note(f"{BY_KEY[key].label}: กล้องไม่รับ {show_value(key, wanted)}{now}")

    def _build(self, keys):
        self._keys, self._editors = keys, {}
        body = QWidget()
        form = QFormLayout(body)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        for key in keys:
            spec = BY_KEY[key]
            if spec.switch:
                editor = QCheckBox(spec.label)
                editor.toggled.connect(lambda on, k=key: self._send("set", k, on))
                form.addRow(editor)
            elif key in ("size", "fps"):
                editor = QComboBox()
                for value in SIZES if key == "size" else RATES:
                    editor.addItem(show_value(key, value), value)
                editor.activated.connect(lambda i, k=key, e=editor: self._send("set", k, _item(k, e.itemData(i))))
                form.addRow(spec.label, editor)
            else:
                editor = QSpinBox()
                editor.setRange(-10000, 20000)  # OpenCV บอกช่วงของกล้องไม่ได้ ใช้ค่าที่กล้องตอบกลับแทน
                editor.setSingleStep(spec.step)
                editor.setKeyboardTracking(False)
                editor.valueChanged.connect(lambda v, k=key: self._send("set", k, v))
                form.addRow(spec.label, editor)
            editor.wheelEvent = lambda event: event.ignore()  # กันค่าเปลี่ยนเองตอนเลื่อนหน้าต่าง
            editor.setToolTip(spec.help)
            self._editors[key] = editor
        self._scroll.setWidget(body)

    def _show(self, key, value):
        editor = self._editors[key]
        editor.blockSignals(True)
        if isinstance(editor, QCheckBox):
            editor.setChecked(value)
        elif isinstance(editor, QSpinBox):
            editor.setValue(value)
        else:
            at = next((i for i in range(editor.count()) if _item(key, editor.itemData(i)) == value), -1)
            if at < 0:  # กล้องใช้ค่าที่ไม่มีในรายการ
                at = editor.count()
                editor.addItem(show_value(key, value), value)
            editor.setCurrentIndex(at)
        editor.blockSignals(False)


def _item(key, data):
    return tuple(data) if key == "size" else data  # Qt คืน tuple เป็น list
