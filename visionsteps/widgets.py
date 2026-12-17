"""แผงปรับค่าที่สร้างจากรายการพารามิเตอร์ของ block พร้อมกราฟและปุ่มช่วยตั้งค่า"""

from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .blocks.base import Choice, Histogram, Number
from .engine import SOURCE
from .imageview import to_pixmap


def ignore_wheel(widget):
    """กันค่าเปลี่ยนเองตอนหมุนล้อเมาส์เลื่อนแผง"""
    widget.wheelEvent = lambda event: event.ignore()


def show_quietly(widget, value):
    """แสดงค่าที่เปลี่ยนจากที่อื่น โดยไม่แจ้งกลับ"""
    if widget.value() != value:
        widget.blockSignals(True)
        widget.setValue(value)
        widget.blockSignals(False)


class WrapLabel(QLabel):
    """ข้อความหลายบรรทัดที่ไม่ถูกตัดท้ายเมื่อข้อความเปลี่ยนหลังจัดหน้าแล้ว"""

    def __init__(self, text="", name=""):
        super().__init__(text)
        self.setWordWrap(True)
        self.setObjectName(name)

    def setText(self, text):
        if text != self.text():
            super().setText(text)
            self._grow()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._grow()

    def _grow(self):
        self.setMinimumHeight(0)  # ค่าต่ำสุดเดิมมีผลกับ heightForWidth
        self.setMinimumHeight(self.heightForWidth(self.width()))


class _Spin:
    """ขณะพิมพ์ค้างอยู่ เลิกทำหมายถึงที่พิมพ์ เมื่อใช้ค่าแล้วหมายถึงการแก้งาน"""

    def event(self, event):
        Key = QKeySequence.StandardKey
        if event.type() == QEvent.Type.ShortcutOverride and (event.matches(Key.Undo) or event.matches(Key.Redo)):
            if self.text() == f"{self.prefix()}{self.textFromValue(self.value())}{self.suffix()}":
                event.ignore()
                return True
        return super().event(event)


class IntSpin(_Spin, QSpinBox):
    pass


class FloatSpin(_Spin, QDoubleSpinBox):
    pass


class NumberEdit(QWidget):
    changed = Signal(object)

    def __init__(self, spec: Number, value):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.spin = IntSpin() if spec.is_int else FloatSpin()
        if not spec.is_int:
            self.spin.setDecimals(4 if spec.fine else 1)  # มม. ต่อพิกเซลต้องละเอียดถึง 0.0001
        self.spin.setRange(spec.low, spec.high)
        self.spin.setSingleStep(spec.step)
        self.spin.setValue(value)
        self.spin.setKeyboardTracking(False)
        self.spin.setMinimumWidth(92)
        ignore_wheel(self.spin)
        self.slider = None
        if spec.is_int and spec.high - spec.low <= 1000:
            self.slider = QSlider(Qt.Orientation.Horizontal)
            self.slider.setRange(0, (spec.high - spec.low) // spec.step)
            self.slider.setValue((value - spec.low) // spec.step)
            self.slider.valueChanged.connect(lambda i: self.spin.setValue(spec.low + i * spec.step))
            ignore_wheel(self.slider)
            row.addWidget(self.slider, 1)
        row.addWidget(self.spin, 0 if self.slider else 1)
        self.spec = spec
        self.spin.valueChanged.connect(self._changed)

    def show_value(self, value):
        show_quietly(self.spin, value)
        if self.slider:
            show_quietly(self.slider, (value - self.spec.low) // self.spec.step)

    def _changed(self, value):
        value = self.spec.clean(value)
        self.show_value(value)
        self.changed.emit(value)


class FrameEdit(QWidget):
    """พิมพ์กรอบเป็นพิกเซล"""

    changed = Signal(object)

    def __init__(self):
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        self.image_size = None
        self.spins = []
        for i, label in enumerate(("ซ้าย", "บน", "กว้าง", "สูง")):
            spin = IntSpin()
            spin.setKeyboardTracking(False)
            spin.setSuffix(" px")
            spin.setEnabled(False)
            ignore_wheel(spin)
            spin.valueChanged.connect(self._changed)
            grid.addWidget(QLabel(label), i // 2 * 2, i % 2)
            grid.addWidget(spin, i // 2 * 2 + 1, i % 2)
            self.spins.append(spin)

    def show_frame(self, size, frame):
        for i, (spin, value) in enumerate(zip(self.spins, frame, strict=True)):
            if size != self.image_size:
                spin.blockSignals(True)
                spin.setRange(i // 2, size[i % 2] - 1 + i // 2)
                spin.blockSignals(False)
            show_quietly(spin, value)
            spin.setEnabled(True)
        self.image_size = size

    def _changed(self):
        x, y, w, h = (spin.value() for spin in self.spins)
        self.changed.emit((x, y, min(w, self.image_size[0] - x), min(h, self.image_size[1] - y)))


class HistogramEdit(QWidget):
    """จำนวนพิกเซลของแต่ละความสว่าง เส้นส้มคือค่าตัด ลากได้"""

    changed = Signal(int)
    pressed = Signal()
    released = Signal()

    def __init__(self):
        super().__init__()
        self.counts, self.cut, self.white_above, self.editable = None, None, True, False
        self._dragging = False
        self.setFixedHeight(130)

    def show_data(self, counts, cut, white_above, editable):
        self.counts, self.cut, self.white_above, self.editable = counts, cut, white_above, editable
        self.setCursor(Qt.CursorShape.SizeHorCursor if editable else Qt.CursorShape.ArrowCursor)
        self.setToolTip("ลากเส้นส้มไปตรงร่องระหว่างยอดสองลูก" if editable else "")
        self.update()

    def plot(self) -> QRectF:
        return QRectF(6, 20, self.width() - 12, self.height() - 42)

    def x_of(self, cut) -> float:
        """เส้นอยู่ขวาของแท่งค่าตัด เพราะพิกเซลที่เท่ากับค่าตัดยังเป็นฝั่งมืด"""
        return self.plot().left() + self.plot().width() * (cut + 1) / 256

    def _move(self, event):
        plot = self.plot()
        cut = min(max(round((event.position().x() - plot.left()) * 256 / plot.width()) - 1, 0), 255)
        if cut != self.cut:
            self.cut = cut
            self.update()
            self.changed.emit(cut)

    def mousePressEvent(self, event):
        if self.editable and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self.pressed.emit()
            self._move(event)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._move(event)

    def mouseReleaseEvent(self, event):
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.released.emit()

    def paintEvent(self, _event):
        painter, plot = QPainter(self), self.plot()
        painter.fillRect(plot, QColor("#e6e9ec"))
        if self.counts is None or self.cut is None:
            painter.drawText(plot, Qt.AlignmentFlag.AlignCenter, "รอภาพเข้า")
            return
        x = self.x_of(self.cut)
        left, right = QRectF(plot), QRectF(plot)
        left.setRight(x)
        right.setLeft(x)
        for side, white in ((left, not self.white_above), (right, self.white_above)):
            painter.fillRect(side, QColor("#ffffff" if white else "#4a535d"))
            painter.setPen(QColor("#26303a"))
            text = "เป็นขาว" if white else "เป็นดำ"
            if side.width() > painter.fontMetrics().horizontalAdvance(text):
                painter.drawText(QRectF(side.left(), 0, side.width(), plot.top()), Qt.AlignmentFlag.AlignCenter, text)
        heights = np.sqrt(self.counts / max(self.counts.max(), 1)) * plot.height()  # รากที่สองช่วยให้เห็นยอดเล็ก
        step = plot.width() / 256
        for i, h in enumerate(heights):
            if h:
                painter.fillRect(QRectF(plot.left() + i * step, plot.bottom() - h, step + 0.5, h), QColor("#5b9bd5"))
        painter.setPen(QPen(QColor("#9aa4ae"), 1))
        painter.drawRect(plot)
        painter.setPen(QPen(QColor("#d35400"), 2))
        painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
        if self.editable:
            painter.setBrush(QColor("#d35400"))
            painter.drawPolygon(QPolygonF([QPointF(x - 6, plot.bottom() + 9), QPointF(x + 6, plot.bottom() + 9), QPointF(x, plot.bottom())]))
        painter.setPen(QColor("#39434d"))
        foot = QRectF(plot.left(), plot.bottom() + 2, plot.width(), 20)
        painter.drawText(foot, Qt.AlignmentFlag.AlignLeft, "0 มืด")
        painter.drawText(foot, Qt.AlignmentFlag.AlignRight, "สว่าง 255")


class HueBarView(QWidget):
    """แถบบนคือเนื้อสีทั้งหมด ส่วนที่ไม่ได้เลือกมืดลง แถบล่างคือสีที่ผ่านช่วงนี้"""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(80)
        self.params = None
        hsv = np.full((1, 180, 3), 255, np.uint8)
        hsv[0, :, 0] = np.arange(180)
        self._all = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

    def show_params(self, p):
        if p != self.params:
            self.params = dict(p)
            self.update()

    def paintEvent(self, _event):
        p = self.params
        if not p:
            return
        painter, width, hues = QPainter(self), self.width(), np.arange(180)
        low, high = p["h_low"], p["h_high"]
        chosen = (hues >= low) & (hues <= high) if low <= high else (hues >= low) | (hues <= high)
        painter.drawPixmap(QRect(0, 0, width, 22), to_pixmap(np.where(chosen[None, :, None], self._all, self._all // 5)))
        painter.setPen(QPen(QColor("#10243a"), 2))
        for h in (low, high + 1):
            x = min(max(h * width / 180, 1), width - 1)
            painter.drawLine(QPointF(x, 0), QPointF(x, 27))
        ok = p["s_low"] <= p["s_high"] and p["v_low"] <= p["v_high"]
        painter.setPen(QColor("#39434d"))
        painter.drawText(QRectF(0, 28, width, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         "สีที่ผ่านช่วงนี้" if ok else "ไม่มีสีผ่าน")
        if ok:
            hsv = np.zeros((8, 64, 3), np.uint8)
            hsv[..., 0] = (low + np.linspace(0, (high - low) % 180, 64).round()) % 180
            hsv[..., 1] = np.linspace(p["s_high"], p["s_low"], 8)[:, None]
            hsv[..., 2] = np.linspace(p["v_high"], p["v_low"], 8)[:, None]
            painter.drawPixmap(QRect(0, 50, width, 28), to_pixmap(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)))


class StepInfo(QScrollArea):
    """วิธีใช้และผลล่าสุดของขั้นที่เลือก สูงคงที่ ข้อความที่เปลี่ยนตามภาพสดจึงไม่ดันตัวปรับค่า"""

    HEIGHT = 135

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedHeight(self.HEIGHT)
        self.help, self.note = WrapLabel("", "tool"), WrapLabel("", "note")
        self.note.setTextFormat(Qt.TextFormat.PlainText)  # มีข้อความจากภาพ เช่น QR ห้ามตีความเป็น HTML
        inner = QWidget()
        column = QVBoxLayout(inner)
        column.setContentsMargins(0, 0, 6, 0)
        column.addWidget(self.help)
        column.addWidget(self.note)
        column.addStretch(1)
        self.setWidget(inner)
        self.show_help("")
        self.show_note("")

    def show_help(self, text):
        self.help.setText(text)
        self.help.setVisible(bool(text))

    def show_note(self, text):
        self.note.setText(text)
        self.note.setVisible(bool(text))


class ParamPanel(QWidget):
    param_changed = Signal(str, object)
    input_changed = Signal(str, object)
    frame_changed = Signal(object)  # กรอบใหม่เป็นพิกเซล
    action_clicked = Signal()

    def __init__(self):
        super().__init__()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._body = None
        self._drags = 0
        self.info = StepInfo()  # หน้าต่างวางไว้ใต้แผง นอกส่วนที่เลื่อน
        self._clear()

    def _clear(self):
        self.gesture = 0  # เลขของการลากที่ทำอยู่ 0 = ไม่ได้ลาก ใช้รวมการลากเป็นการแก้ครั้งเดียว
        self.editors, self.fields = {}, {}
        self.frame = self.histogram = self.hue = self.action = None

    def _begin(self):
        self._drags += 1
        self.gesture = self._drags

    def _end(self):
        self.gesture = 0

    def _focused(self):
        """(ชื่อช่อง, ส่วนของช่อง) ที่ถือโฟกัสอยู่ในแผง หรือ None"""
        widget = QApplication.focusWidget()
        for key, field in self.fields.items():
            parts = [field, *field.findChildren(QWidget)]
            if widget in parts:
                return key, parts.index(widget)
        return None

    def show_step(self, pipe, index: int | None):
        """สร้างแผงใหม่ ถ้าโฟกัสอยู่ในแผงและช่องเดิมยังมี โฟกัสอยู่ที่เดิม"""
        focused = self._focused()
        self._show_step(pipe, index)
        if focused and focused[0] in self.fields:
            field = self.fields[focused[0]]
            parts = [field, *field.findChildren(QWidget)]
            if focused[1] < len(parts):
                parts[focused[1]].setFocus()

    def _show_step(self, pipe, index):
        if self._body is not None:
            self._body.hide()
            self._layout.removeWidget(self._body)
            self._body.deleteLater()
        self._clear()
        self.info.show_help("" if index is None else pipe.steps[index].block.tool_help)
        self.info.show_note("")
        self._body = QWidget()
        self._layout.addWidget(self._body)
        form = QFormLayout(self._body)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        if index is None:
            form.addRow(WrapLabel("เพิ่มขั้นตอนจากทางซ้ายเพื่อเริ่ม\nหรือเลือกเมนู ตัวอย่าง → งานสำเร็จรูป"))
            return
        step = pipe.steps[index]
        block = step.block
        form.addRow(WrapLabel(f"<b>{index + 1}. {block.name}</b>"))
        form.addRow(WrapLabel(block.help, "hint"))
        if block.tool == "frame":
            self.frame = FrameEdit()
            self.frame.changed.connect(self.frame_changed)
            form.addRow(self.frame)
            self.fields["frame"] = self.frame
        if block.action_label:
            self.action = QPushButton(block.action_label)
            self.action.setEnabled(False)
            self.action.clicked.connect(lambda: self.action_clicked.emit())
            form.addRow(self.action)
        emit = self.param_changed.emit
        if isinstance(block.chart, Histogram):
            self.histogram = HistogramEdit()
            self.histogram.pressed.connect(self._begin)
            self.histogram.released.connect(self._end)
            self.histogram.changed.connect(lambda v, k=block.chart.key: emit(k, v))
            form.addRow(self.histogram)
        elif block.chart:
            self.hue = HueBarView()
            form.addRow(self.hue)
        for q in block.params:
            if q.show_if and step.params[q.show_if[0]] not in q.show_if[1]:
                continue
            value = step.params[q.key]
            if isinstance(q, Number):
                if q.on_image:
                    continue
                editor = self.editors[q.key] = NumberEdit(q, value)
                editor.changed.connect(lambda v, k=q.key: emit(k, v))
                if editor.slider:
                    editor.slider.sliderPressed.connect(self._begin)
                    editor.slider.sliderReleased.connect(self._end)
            elif isinstance(q, Choice):
                editor = self._combo(q.options, value, lambda v, k=q.key: emit(k, v))
            else:
                editor = QCheckBox(q.label)
                editor.setChecked(value)
                editor.toggled.connect(lambda v, k=q.key: emit(k, v))
                form.addRow(editor)
                self.fields[q.key] = editor
                continue
            self.fields[q.key] = editor
            editor.setToolTip(q.help)
            form.addRow(q.label, editor)
        for port in block.ports:
            options = [("prev", "ขั้นก่อนหน้า" if port.kind == "image" else "การวัดล่าสุด")]
            if port.default == "auto":
                options.insert(0, ("auto", "อัตโนมัติ (ภาพสีล่าสุด)"))
            if port.kind == "image":
                options.append((SOURCE, "ภาพต้นฉบับ"))
            options += [(s.id, f"{i + 1}. {s.block.name}") for i, s in enumerate(pipe.steps) if s in pipe.choices(index, port)]
            combo = self._combo(options, step.inputs[port.key], lambda v, k=port.key: self.input_changed.emit(k, v))
            form.addRow(port.label, combo)
            self.fields[f"port.{port.key}"] = combo

    def show_live(self, step, output, size):
        """แสดงค่าและผลล่าสุดโดยไม่สร้างแผงใหม่ size = (กว้าง, สูง) ของภาพเข้า หรือ None ถ้ายังไม่มี"""
        if step is None:
            return
        block, p = step.block, step.params
        for key, editor in self.editors.items():
            editor.show_value(p[key])
        self.info.show_note(output.note if output else "")
        if self.frame and size:
            self.frame.show_frame(size, block.frame(size, p))
        if self.action:
            self.action.setEnabled(output is not None and block.action(output, p) is not None)
        if self.hue:
            self.hue.show_params(p)
        if self.histogram:
            editable = block.chart.key in self.editors
            cut = p[block.chart.key] if editable else output.cut if output else None
            counts = output.histogram if output else None
            self.histogram.setVisible(output is None or counts is not None)
            self.histogram.show_data(counts, cut, not p[block.chart.invert], editable)

    @staticmethod
    def _combo(options, value, changed):
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        values = [v for v, _ in options]
        combo.addItems([text for _, text in options])
        combo.setCurrentIndex(values.index(value))
        combo.currentIndexChanged.connect(lambda i: changed(values[i]))
        ignore_wheel(combo)
        return combo
