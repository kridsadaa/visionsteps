"""ช่องแสดงภาพ: ซูม เลื่อน และเครื่องมือลากบนภาพที่ block ขอใช้ผ่าน Block.tool"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QGraphicsScene,
    QGraphicsView,
    QLineEdit,
    QPlainTextEdit,
)
from shiboken6 import isValid

GRAB = 8  # ระยะจับขอบและจุดปรับ (px บนจอ ไม่ขึ้นกับการซูม)
HANDLE = 9  # ขนาดจุดปรับที่วาด (px บนจอ)
MOVED = 4  # ขยับน้อยกว่านี้ถือว่าเป็นการคลิก (px บนจอ)
ARROWS = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
CURSORS = {
    (-1, -1): Qt.CursorShape.SizeFDiagCursor, (1, 1): Qt.CursorShape.SizeFDiagCursor,
    (1, -1): Qt.CursorShape.SizeBDiagCursor, (-1, 1): Qt.CursorShape.SizeBDiagCursor,
    (-1, 0): Qt.CursorShape.SizeHorCursor, (1, 0): Qt.CursorShape.SizeHorCursor,
    (0, -1): Qt.CursorShape.SizeVerCursor, (0, 1): Qt.CursorShape.SizeVerCursor,
    "move": Qt.CursorShape.SizeAllCursor, "draw": Qt.CursorShape.CrossCursor,
}


def to_pixmap(image: np.ndarray) -> QPixmap:
    image = np.ascontiguousarray(image)
    h, w = image.shape[:2]
    fmt = QImage.Format.Format_Grayscale8 if image.ndim == 2 else QImage.Format.Format_BGR888
    return QPixmap.fromImage(QImage(image.data, w, h, image.strides[0], fmt))


class ImageView(QGraphicsView):
    """หมุนล้อเมาส์เพื่อซูม ลากเพื่อเลื่อน ดับเบิลคลิกเพื่อให้พอดีช่อง

    เมื่อมีเครื่องมือ การลากปุ่มซ้ายเป็นของเครื่องมือ ใช้ปุ่มกลาง หรือ Space ค้างแล้วลาก เพื่อเลื่อนภาพ
    กรอบทั้งหมดเป็น (x, y, กว้าง, สูง) หน่วยพิกเซลของภาพ
    """

    hovered = Signal(int, int)
    left = Signal()  # เมาส์ออกจากภาพ
    clicked = Signal(int, int)
    frame_changed = Signal(object, bool)  # กรอบใหม่, True = ขยับด้วยแป้นพิมพ์
    area_selected = Signal(object)

    def __init__(self):
        super().__init__()
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self._item = scene.addPixmap(QPixmap())
        self._item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.image: np.ndarray | None = None
        self.tool = ""
        self.frame_rect: tuple[int, int, int, int] | None = None
        self._fit, self._press = True, None
        self._drag = None  # {"mode", "at": จุดกดบนจอ, "start": จุดกดบนภาพ, "rect": กรอบเดิม, "now": กรอบที่กำลังลาก}
        self._pan = None
        self._space = False
        self._borrowed = None  # ส่วนที่ถือโฟกัสก่อนเมาส์ชี้ภาพ คืนให้เมื่อเมาส์ออกไปโดยไม่ได้คลิก
        self.setAcceptDrops(False)  # หน้าต่างหลักเป็นคนรับไฟล์ที่ลากมาวาง
        self.setBackgroundBrush(QColor("#2b3036"))
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)  # กรอบวาดทับด้วยพิกัดจอ
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setMinimumSize(220, 180)

    # ---------- ภาพและเครื่องมือ ----------
    def set_image(self, image):
        resized = self.image is None or image is None or self.image.shape[:2] != image.shape[:2]
        self.image = image
        self._item.setPixmap(QPixmap() if image is None else to_pixmap(image))
        if resized:
            self._cancel()
            self.scene().setSceneRect(self._item.boundingRect())
            self._fit = True
        if self._fit:
            self.fit()

    def set_tool(self, tool="", frame=None):
        """tool: "" = ดูภาพอย่างเดียว, "frame" = ปรับกรอบ, "area" = คลิกหรือลากคลุมพื้นที่"""
        if tool != self.tool or frame != self.frame_rect:
            self._cancel()  # ค่าถูกเปลี่ยนจากที่อื่น เช่น เลิกทำ ระหว่างที่ลากอยู่
        self.tool, self.frame_rect = tool, frame
        mode = QGraphicsView.DragMode.NoDrag if tool else QGraphicsView.DragMode.ScrollHandDrag
        if mode != self.dragMode():
            self.setDragMode(mode)
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self.viewport().update()

    def fit(self):
        self._fit = True
        if self.image is not None:
            self.fitInView(self._item, Qt.AspectRatioMode.KeepAspectRatio)

    # ---------- พิกัด ----------
    def _pixel(self, event):
        if self.image is None:
            return None
        pos = self.to_image(event.position())
        x, y = int(pos.x()), int(pos.y())
        h, w = self.image.shape[:2]
        return (x, y) if pos.x() >= 0 and pos.y() >= 0 and x < w and y < h else None

    def to_image(self, point) -> QPointF:
        return self.viewportTransform().inverted()[0].map(QPointF(point))

    def to_screen(self, rect) -> QRectF:
        x, y, w, h = rect
        t = self.viewportTransform()
        return QRectF(t.map(QPointF(x, y)), t.map(QPointF(x + w, y + h)))

    def _whole(self) -> bool:
        return self.frame_rect == (0, 0, self.image.shape[1], self.image.shape[0])

    def _hit(self, point, modifiers):
        """ตรงนี้ทำอะไรได้: "draw", "move" หรือ (ซ้าย/ขวา, บน/ล่าง) ของขอบที่จับ"""
        if self.frame_rect is None or self._whole() or modifiers & Qt.KeyboardModifier.ShiftModifier:
            return "draw"
        r = self.to_screen(self.frame_rect)
        if r.contains(point) and min(r.width(), r.height()) < 3 * GRAB:
            return "move"  # กรอบเล็กมากบนจอ ให้จับขอบจากด้านนอก
        if not r.adjusted(-GRAB, -GRAB, GRAB, GRAB).contains(point):
            return "draw"

        def side(v, low, high):
            distance, name = min((abs(v - low), -1), (abs(v - high), 1))
            return name if distance <= GRAB else 0

        edge = side(point.x(), r.left(), r.right()), side(point.y(), r.top(), r.bottom())
        return edge if any(edge) else "move"

    # ---------- ลากเครื่องมือ ----------
    def _dragged(self, point):
        """กรอบเมื่อเมาส์อยู่ที่ point จำกัดให้อยู่ในภาพและเล็กสุด 1 px"""
        d, now = self._drag, self.to_image(point)
        height, width = self.image.shape[:2]
        sx, sy = d["start"].x(), d["start"].y()

        def span(fixed, moving, size):
            fixed, moving = (min(max(round(v), 0), size) for v in (fixed, moving))
            low, high = min(fixed, moving), max(fixed, moving)
            if low == high:
                low = min(low, size - 1)
                high = low + 1
            return low, high - low

        if d["mode"] == "draw":
            (x, w), (y, h) = span(sx, now.x(), width), span(sy, now.y(), height)
            return x, y, w, h
        x, y, w, h = d["rect"]
        dx, dy = now.x() - sx, now.y() - sy
        if d["mode"] == "move":
            return min(max(x + round(dx), 0), width - w), min(max(y + round(dy), 0), height - h), w, h
        ex, ey = d["mode"]
        if ex:
            x, w = span(x + w, x + dx, width) if ex < 0 else span(x, x + w + dx, width)
        if ey:
            y, h = span(y + h, y + dy, height) if ey < 0 else span(y, y + h + dy, height)
        return x, y, w, h

    def _cancel(self):
        self._drag = None
        self.viewport().update()

    def _cursor(self, point=None, modifiers=Qt.KeyboardModifier.NoModifier):
        if self._pan is not None:
            shape = Qt.CursorShape.ClosedHandCursor
        elif self._space:
            shape = Qt.CursorShape.OpenHandCursor
        elif self.tool == "frame" and point is not None and self.image is not None:
            shape = CURSORS[self._drag["mode"] if self._drag else self._hit(point, modifiers)]
        else:
            shape = Qt.CursorShape.CrossCursor
        self.viewport().setCursor(shape)

    # ---------- เมาส์ ----------
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fit:
            self.fit()

    def wheelEvent(self, event):
        if self.image is None or not event.angleDelta().y():
            return
        self._zoom(1.25 if event.angleDelta().y() > 0 else 0.8)

    def _zoom(self, factor):
        if self.image is not None and 0.02 < self.transform().m11() * factor < 60:
            self._fit = False
            self.scale(factor, factor)

    def zoom_by(self, factor):
        """สั่งจากแป้นพิมพ์ ซูมที่กลางช่อง"""
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self._zoom(factor)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

    def zoom_full(self):
        self.zoom_by(1 / self.devicePixelRatioF() / self.transform().m11())

    def show_all(self):
        self.fit()

    def enterEvent(self, event):
        # ให้ Space และลูกศรใช้ได้ทันทีที่ชี้ภาพ แต่ไม่แย่งช่องที่กำลังพิมพ์
        typing = isinstance(QApplication.focusWidget(), (QAbstractSpinBox, QLineEdit, QPlainTextEdit, QComboBox))
        if self.tool and not typing and not self.hasFocus():
            self._borrowed = QApplication.focusWidget()
            self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.left.emit()
        owner, self._borrowed = self._borrowed, None
        if owner is not None and isValid(owner) and self.hasFocus():
            owner.setFocus(Qt.FocusReason.OtherFocusReason)
        super().leaveEvent(event)

    def mouseDoubleClickEvent(self, event):
        left = event.button() == Qt.MouseButton.LeftButton
        on_frame = self.tool == "frame" and self.image is not None and self._hit(event.position(), event.modifiers()) != "draw"
        if self._space or not left or on_frame:
            return self.mousePressEvent(event)  # จับขอบซ้ำเร็วๆ ต้องไม่กลายเป็นการซูมกลับ
        self.fit()

    def mousePressEvent(self, event):
        left = event.button() == Qt.MouseButton.LeftButton
        self._borrowed = None
        if self._drag:
            return
        if event.button() == Qt.MouseButton.MiddleButton or (left and self._space):
            self._pan = event.position()
        elif self.tool:
            if left and self.image is not None:
                self._drag = {
                    "mode": self._hit(event.position(), event.modifiers()) if self.tool == "frame" else "draw",
                    "at": event.position(), "start": self.to_image(event.position()), "rect": self.frame_rect, "now": None,
                }
        else:
            self._press = event.position() if left else None
            super().mousePressEvent(event)
        self._cursor(event.position(), event.modifiers())

    def mouseMoveEvent(self, event):
        if self._pan is not None:
            delta = event.position() - self._pan
            self._pan = event.position()
            self._fit = False
            for bar, d in ((self.horizontalScrollBar(), delta.x()), (self.verticalScrollBar(), delta.y())):
                bar.setValue(bar.value() - round(d))
        elif self._drag:
            if not event.buttons() & Qt.MouseButton.LeftButton:
                self._cancel()
            elif self._drag["now"] or (event.position() - self._drag["at"]).manhattanLength() >= MOVED:
                self._drag["now"] = self._dragged(event.position())
                self.viewport().update()
        else:
            super().mouseMoveEvent(event)
        if self.tool or self._space or self._pan is not None:
            self._cursor(event.position(), event.modifiers())
        at = self._pixel(event)
        if at:
            self.hovered.emit(*at)

    def mouseReleaseEvent(self, event):
        left = event.button() == Qt.MouseButton.LeftButton
        if self._pan is not None:
            if left or event.button() == Qt.MouseButton.MiddleButton:
                self._pan = None
        elif self.tool:
            drag = self._drag
            if left and drag:
                self._cancel()
                self._finish(drag["now"], event)
        else:
            super().mouseReleaseEvent(event)
            if left and self._press is not None and (event.position() - self._press).manhattanLength() < MOVED:
                self._finish(None, event)
            self._press = None
        self._cursor(event.position(), event.modifiers())

    def _finish(self, rect, event):
        if rect is None:
            if at := self._pixel(event):
                self.clicked.emit(*at)
        elif self.tool == "area":
            self.area_selected.emit(rect)
        elif rect != self.frame_rect:
            self.frame_rect = rect
            self.frame_changed.emit(rect, False)

    # ---------- แป้นพิมพ์ ----------
    def event(self, event):
        # กันคีย์ลัดของหน้าต่างแย่งปุ่มที่เครื่องมือใช้อยู่
        if event.type() == QEvent.Type.ShortcutOverride and self._uses(event):
            event.accept()
            return True
        return super().event(event)

    def _uses(self, event) -> bool:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            return self._drag is not None
        if key == Qt.Key.Key_Space:
            return True
        if event.matches(QKeySequence.StandardKey.Copy):
            return True
        plain = not event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
        return key in ARROWS and plain and self.tool == "frame" and self.frame_rect is not None and self.image is not None

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Copy):
            if self.image is not None:
                QApplication.clipboard().setPixmap(self._item.pixmap())
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            return event.ignore()  # QGraphicsView รับปุ่มไว้เฉยๆ หน้าต่างหลักจะไม่ได้ปุ่มนี้
        if not self._uses(event):
            return super().keyPressEvent(event)
        event.accept()
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
        elif event.key() == Qt.Key.Key_Space:
            if not self._space and not self._drag:
                self._space = True
                self._cursor()
        elif not self._drag:
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            (dx, dy), (x, y, w, h) = ARROWS[event.key()], self.frame_rect
            height, width = self.image.shape[:2]
            moved = min(max(x + dx * step, 0), width - w), min(max(y + dy * step, 0), height - h), w, h
            if moved != self.frame_rect:
                self.frame_rect = moved
                self.viewport().update()
                self.frame_changed.emit(moved, True)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            if not event.isAutoRepeat():
                self._space = False
                self._cursor()
            return event.accept()
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self._space, self._pan = False, None
        self._cursor()
        super().focusOutEvent(event)

    # ---------- วาดทับภาพ ----------
    def handles(self) -> list[QPointF]:
        """จุดปรับที่เห็นบนจอ ซ่อนจุดกลางด้านเมื่อกรอบเล็กจนจุดชนกัน"""
        if self.tool != "frame" or self.frame_rect is None or self.image is None:
            return []
        now = self._drag["now"] if self._drag else None
        if self._whole() and not now:
            return []
        r = self.to_screen(now or self.frame_rect)
        middle = r.center()
        corners = [QPointF(x, y) for x in (r.left(), r.right()) for y in (r.top(), r.bottom())]
        across = [QPointF(middle.x(), y) for y in (r.top(), r.bottom())] if r.width() > 4 * HANDLE else []
        down = [QPointF(x, middle.y()) for x in (r.left(), r.right())] if r.height() > 4 * HANDLE else []
        return corners + across + down

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self.viewport())
        if self.image is None:
            painter.setPen(QColor("#c3cad1"))
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, "ยังไม่มีภาพ")
        elif self.tool == "frame" and self.frame_rect is not None:
            self._paint_frame(painter)
        elif self.tool == "area" and self._drag and self._drag["now"]:
            self._paint_line(painter, self.to_screen(self._drag["now"]))
        painter.end()

    @staticmethod
    def _paint_line(painter, rect):
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for color, width in (("#10243a", 3), ("#ffffff", 1)):  # ขอบเข้มรองเส้นขาว เห็นได้บนทุกสีภาพ
            painter.setPen(QPen(QColor(color), width))
            painter.drawRect(rect)

    def _paint_frame(self, painter):
        now = self._drag["now"] if self._drag else None
        if self._whole() and not now:
            return self._paint_label(painter, "ลากบนภาพเพื่อวาดกรอบ", None)
        rect = now or self.frame_rect
        r = self.to_screen(rect)
        outside, hole = QPainterPath(), QPainterPath()
        outside.addRect(self.to_screen((0, 0, self.image.shape[1], self.image.shape[0])))
        hole.addRect(r)
        painter.fillPath(outside.subtracted(hole), QColor(0, 0, 0, 140))
        self._paint_line(painter, r)
        painter.setPen(QPen(QColor("#10243a"), 1))
        painter.setBrush(QColor("#ffffff"))
        for p in self.handles():
            painter.drawRect(QRectF(p.x() - HANDLE / 2, p.y() - HANDLE / 2, HANDLE, HANDLE))
        self._paint_label(painter, f"{rect[2]} × {rect[3]} px", r.topLeft())

    def _paint_label(self, painter, text, corner):
        """ป้ายเหนือมุมซ้ายบนของกรอบ หรือกลางช่องเมื่อไม่ระบุมุม"""
        font = QFont(self.font())
        font.setBold(True)
        painter.setFont(font)
        box = QRectF(painter.fontMetrics().boundingRect(text)).adjusted(-7, -4, 7, 4)
        view = QRectF(self.viewport().rect())
        if corner is None:
            box.moveCenter(view.center())
        else:
            box.moveBottomLeft(corner - QPointF(0, HANDLE))
            box.moveLeft(min(max(box.left(), 0), max(0, view.width() - box.width())))
            if box.top() < 0:
                box.moveTop(max(0, corner.y()) + HANDLE)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(16, 36, 58, 220))
        painter.drawRoundedRect(box, 4, 4)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
