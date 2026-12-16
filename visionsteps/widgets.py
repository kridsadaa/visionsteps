"""ชิ้นส่วนหน้าจอ: ช่องแสดงภาพ และแผงปรับค่าที่สร้างจากรายการพารามิเตอร์ของ block"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .blocks.base import Choice, Number
from .engine import SOURCE


def to_pixmap(image: np.ndarray) -> QPixmap:
    image = np.ascontiguousarray(image)
    h, w = image.shape[:2]
    fmt = QImage.Format.Format_Grayscale8 if image.ndim == 2 else QImage.Format.Format_BGR888
    return QPixmap.fromImage(QImage(image.data, w, h, image.strides[0], fmt))


class ImageView(QGraphicsView):
    """หมุนล้อเมาส์เพื่อซูม ลากเพื่อเลื่อน ดับเบิลคลิกเพื่อให้พอดีช่อง"""

    hovered = Signal(int, int)
    clicked = Signal(int, int)

    def __init__(self):
        super().__init__()
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self._item = scene.addPixmap(QPixmap())
        self._item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.image: np.ndarray | None = None
        self._fit, self._press = True, None
        self.setBackgroundBrush(QColor("#2b3036"))
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setMinimumSize(220, 180)

    def set_image(self, image):
        resized = self.image is None or image is None or self.image.shape[:2] != image.shape[:2]
        self.image = image
        self._item.setPixmap(QPixmap() if image is None else to_pixmap(image))
        if resized:
            self.scene().setSceneRect(self._item.boundingRect())
            self._fit = True
        if self._fit:
            self.fit()

    def fit(self):
        self._fit = True
        if self.image is not None:
            self.fitInView(self._item, Qt.AspectRatioMode.KeepAspectRatio)

    def _pixel(self, event):
        if self.image is None:
            return None
        pos = self.mapToScene(event.position().toPoint())
        x, y = int(pos.x()), int(pos.y())
        h, w = self.image.shape[:2]
        return (x, y) if pos.x() >= 0 and pos.y() >= 0 and x < w and y < h else None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fit:
            self.fit()

    def wheelEvent(self, event):
        if self.image is None or not event.angleDelta().y():
            return
        factor = 1.25 if event.angleDelta().y() > 0 else 0.8
        if 0.02 < self.transform().m11() * factor < 60:
            self._fit = False
            self.scale(factor, factor)

    def mouseDoubleClickEvent(self, event):
        self.fit()

    def mousePressEvent(self, event):
        self._press = event.position() if event.button() == Qt.MouseButton.LeftButton else None
        super().mousePressEvent(event)
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        if self._press is not None and (event.position() - self._press).manhattanLength() < 4:
            at = self._pixel(event)
            if at:
                self.clicked.emit(*at)
        self._press = None

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        at = self._pixel(event)
        if at:
            self.hovered.emit(*at)


class NumberEdit(QWidget):
    changed = Signal(object)

    def __init__(self, spec: Number, value):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.spin = QSpinBox() if spec.is_int else QDoubleSpinBox()
        if not spec.is_int:
            self.spin.setDecimals(1)
        self.spin.setRange(spec.low, spec.high)
        self.spin.setSingleStep(spec.step)
        self.spin.setValue(value)
        self.spin.setKeyboardTracking(False)
        self.spin.setMinimumWidth(92)
        self.slider = None
        if spec.is_int and spec.high - spec.low <= 1000:
            self.slider = QSlider(Qt.Orientation.Horizontal)
            self.slider.setRange(0, (spec.high - spec.low) // spec.step)
            self.slider.setValue((value - spec.low) // spec.step)
            self.slider.valueChanged.connect(lambda i: self.spin.setValue(spec.low + i * spec.step))
            row.addWidget(self.slider, 1)
        row.addWidget(self.spin, 0 if self.slider else 1)
        self.spec = spec
        self.spin.valueChanged.connect(self._changed)

    def _changed(self, value):
        value = self.spec.clean(value)
        self.spin.blockSignals(True)
        self.spin.setValue(value)
        self.spin.blockSignals(False)
        if self.slider:
            self.slider.blockSignals(True)
            self.slider.setValue((value - self.spec.low) // self.spec.step)
            self.slider.blockSignals(False)
        self.changed.emit(value)


class ParamPanel(QWidget):
    param_changed = Signal(str, object)
    input_changed = Signal(str, object)

    def __init__(self):
        super().__init__()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._body = None

    def show_step(self, pipe, index: int | None):
        if self._body is not None:
            self._body.hide()
            self._layout.removeWidget(self._body)
            self._body.deleteLater()
        self._body = QWidget()
        self._layout.addWidget(self._body)
        form = QFormLayout(self._body)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        if index is None:
            hint = QLabel("กด \"+ เพิ่มขั้นตอน\" ทางซ้ายเพื่อเริ่ม\nหรือเลือกเมนู ตัวอย่าง → งานสำเร็จรูป")
            hint.setWordWrap(True)
            form.addRow(hint)
            return
        step = pipe.steps[index]
        title, about = QLabel(f"<b>{index + 1}. {step.block.name}</b>"), QLabel(step.block.help)
        about.setWordWrap(True)
        about.setObjectName("hint")
        form.addRow(title)
        form.addRow(about)
        emit = self.param_changed.emit
        for q in step.block.params:
            if q.show_if and step.params[q.show_if[0]] not in q.show_if[1]:
                continue
            value = step.params[q.key]
            if isinstance(q, Number):
                editor = NumberEdit(q, value)
                editor.changed.connect(lambda v, k=q.key: emit(k, v))
            elif isinstance(q, Choice):
                editor = self._combo(q.options, value, lambda v, k=q.key: emit(k, v))
            else:
                editor = QCheckBox(q.label)
                editor.setChecked(value)
                editor.toggled.connect(lambda v, k=q.key: emit(k, v))
                form.addRow(editor)
                continue
            editor.setToolTip(q.help)
            form.addRow(q.label, editor)
        for port in step.block.ports:
            options = [("prev", "ขั้นก่อนหน้า" if port.kind == "image" else "การวัดล่าสุด")]
            if port.default == "auto":
                options.insert(0, ("auto", "อัตโนมัติ (ภาพสีล่าสุด)"))
            if port.kind == "image":
                options.append((SOURCE, "ภาพต้นฉบับ"))
            options += [(s.id, f"{i + 1}. {s.block.name}") for i, s in enumerate(pipe.steps) if s in pipe.choices(index, port)]
            combo = self._combo(options, step.inputs[port.key], lambda v, k=port.key: self.input_changed.emit(k, v))
            form.addRow(port.label, combo)

    @staticmethod
    def _combo(options, value, changed):
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        values = [v for v, _ in options]
        combo.addItems([text for _, text in options])
        combo.setCurrentIndex(values.index(value))
        combo.currentIndexChanged.connect(lambda i: changed(values[i]))
        combo.wheelEvent = lambda event: event.ignore()  # กันค่าเปลี่ยนเองตอนเลื่อนแผง
        return combo
