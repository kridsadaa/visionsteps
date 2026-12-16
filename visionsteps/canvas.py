"""ผังขั้นตอน: มุมมองที่สองของงานเดียวกับรายการ

ผังไม่แก้งานเอง ทุกการแก้ส่งออกทางสัญญาณ edited เป็นฟังก์ชันที่รับ Pipeline
หน้าต่างหลักเป็นคนเก็บสถานะก่อนแก้และเรียกฟังก์ชัน การเลิกทำจึงใช้ทางเดียวกับรายการ
"""

from __future__ import annotations

import math

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPainterPathStroker, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from .blocks import BLOCKS
from .blocks.base import COLOR, GRAY
from .engine import SOURCE, Pipeline
from .shortcuts import tip
from .widgets import to_pixmap

GRID, GAP, COLUMN = 20, 40, 260
WIDTH, BODY, LABELS = 220, 68, 18
THUMB = QRectF(8, 8, 68, 52)
THUMB_EVERY_MS = 200  # กล้องสดอัปเดตภาพย่อไม่เกิน 5 ครั้งต่อวินาที
MIN_ZOOM, READABLE, MAX_ZOOM = 0.25, 0.7, 2.5

INK, MUTED, LINE, PAPER = QColor("#1d2a36"), QColor("#55606b"), QColor("#9aa5b0"), QColor("#ffffff")
BLUE, PURPLE, RED, AMBER = QColor("#1463a5"), QColor("#7a3d9a"), QColor("#b3261e"), QColor("#7a5800")
ARROWS = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
KIND_NAMES = {COLOR: "ภาพสี", GRAY: "ภาพระดับเทา"}


def font(size=9.0, bold=False) -> QFont:
    f = QFont()
    f.setFamilies(["Leelawadee UI", "Segoe UI", "Segoe UI Symbol"])
    f.setPointSizeF(size)
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


def split_name(name: str) -> tuple[str, str]:
    """"แยกวัตถุ (Threshold)" -> ("แยกวัตถุ", "Threshold")"""
    thai, _, english = name.partition(" (")
    return thai, english.rstrip(")")


def snap(value: float) -> float:
    return float(round(value / GRID) * GRID)


# ---------- จัดตำแหน่ง ----------
def node_height(block) -> float:
    """ความสูงรวมแถวชื่อช่อง ช่องเดียวแบบธรรมดาไม่ต้องมีชื่อ"""
    if block is None:
        return BODY
    labelled_in = len(block.ports) > 1 or block.ports[0].kind != "image"
    return BODY + LABELS * labelled_in + LABELS * block.makes_objects


def node_rect(step) -> QRectF:
    return QRectF(*step.pos, WIDTH, node_height(step.block))


def auto_layout(pipe: Pipeline) -> dict:
    """เรียงบนลงล่างตามสาย สายที่ไปถึงผลของงานอยู่คอลัมน์ซ้ายสุด กิ่งอื่นไปทางขวา"""
    parents = {s.id: [r for p in s.block.ports if (r := pipe.wire(i, p.key)) not in ("auto", None)] for i, s in enumerate(pipe.steps)}
    level = {SOURCE: 0}
    for s in pipe.steps:
        level[s.id] = 1 + max((level[r] for r in parents[s.id]), default=0)
    main, at = [], pipe.steps[-1].id if pipe.steps else SOURCE
    while at != SOURCE:
        main.append(at)
        at = parents[at][0] if parents[at] else SOURCE
    column, taken = {SOURCE: 0}, {(0, 0)}
    for sid in main[::-1] + [s.id for s in pipe.steps if s.id not in main]:
        above = parents[sid][0] if parents[sid] else SOURCE
        # จองช่องที่สายลากผ่านด้วย สายจะได้ไม่ลอดใต้ขั้นอื่น
        rows = range(level[above] + 1, level[sid] + 1)
        c = column[above]
        while any((c, r) in taken for r in rows):
            c += 1
        column[sid] = c
        taken.update((c, r) for r in rows)
    heights: dict[int, float] = {0: node_height(None)}
    for s in pipe.steps:
        heights[level[s.id]] = max(heights.get(level[s.id], 0), node_height(s.block))
    tops, y = {}, 0.0
    for r in sorted(heights):
        tops[r] = y
        y = math.ceil((y + heights[r] + GAP - GRID / 2) / GRID) * GRID
    return {sid: (float(column[sid] * COLUMN), tops[level[sid]]) for sid in column}


def _placed(pipe: Pipeline) -> bool:
    return pipe.source_pos is not None or any(s.pos for s in pipe.steps)


def positions(pipe: Pipeline) -> dict:
    auto = auto_layout(pipe)
    if not _placed(pipe):
        return auto
    return {SOURCE: pipe.source_pos or auto[SOURCE], **{s.id: s.pos or auto[s.id] for s in pipe.steps}}


def pin(pipe: Pipeline) -> None:
    """จำตำแหน่งที่เห็นอยู่ตอนนี้ลงในงาน ใช้ก่อนวางขั้นใดขั้นหนึ่งด้วยมือ"""
    where = positions(pipe)
    pipe.source_pos = where[SOURCE]
    for s in pipe.steps:
        s.pos = where[s.id]


def make_room(pipe: Pipeline, step) -> None:
    """เลื่อนขั้นที่อยู่ใต้ลงไป เมื่อขั้นใหม่วางทับ"""
    mine = node_rect(step)
    others = [s for s in pipe.steps if s is not step]
    source = QRectF(*pipe.source_pos, WIDTH, BODY)
    if mine.intersects(source):
        step.pos = (step.pos[0], snap(source.bottom() + GAP))
        mine = node_rect(step)
    hit = [node_rect(s).top() for s in others if node_rect(s).intersects(mine.adjusted(0, 0, 0, GRID / 2))]
    if hit:
        top = min(hit)
        if top < mine.top():  # ทับส่วนล่างของขั้นบน ขยับขั้นใหม่ลงให้พ้นก่อน
            above = max(node_rect(s).bottom() for s in others if node_rect(s).intersects(mine) and node_rect(s).top() < mine.top())
            step.pos = (step.pos[0], math.ceil((above + GAP / 2) / GRID) * GRID)
            mine = node_rect(step)
            hit = [node_rect(s).top() for s in others if node_rect(s).intersects(mine.adjusted(0, 0, 0, GRID / 2))]
            if not hit:
                return
            top = min(hit)
        shift = math.ceil((mine.bottom() + GAP / 2 - top) / GRID) * GRID
        for s in others:
            if s.pos[1] >= top:
                s.pos = (s.pos[0], s.pos[1] + shift)


def settle(pipe: Pipeline) -> None:
    """งานที่จัดตำแหน่งเองแล้ว: ขั้นที่เพิ่มจากรายการยังไม่มีตำแหน่ง วางไว้ใต้ต้นทางของมัน"""
    if not _placed(pipe):
        return
    auto = auto_layout(pipe)
    pipe.source_pos = pipe.source_pos or auto[SOURCE]
    missing = [s for s in pipe.steps if not s.pos]
    if len(missing) == len(pipe.steps):
        for s in missing:
            s.pos = auto[s.id]
        return
    for s in missing:
        above = pipe.wire(pipe.steps.index(s), s.block.ports[0].key)
        origin = next((o for o in pipe.steps if o.id == above and o.pos), None)
        x, bottom = (origin.pos[0], node_rect(origin).bottom()) if origin else (pipe.source_pos[0], pipe.source_pos[1] + BODY)
        s.pos = (x, math.ceil((bottom + GAP / 2) / GRID) * GRID)
        rest = Pipeline([o for o in pipe.steps if o.pos], pipe.source_pos)
        make_room(rest, s)


# ---------- ชิ้นส่วนบนผัง ----------
class Socket:
    """จุดต่อสาย วงกลม = ภาพ สี่เหลี่ยมข้าวหลามตัด = ผลวัด"""

    def __init__(self, node, key, label, kind, is_input, x, y):
        self.node, self.key, self.label, self.kind, self.is_input = node, key, label, kind, is_input
        self.at = QPointF(x, y)
        self.valid = False

    def scene_pos(self) -> QPointF:
        return self.node.pos() + self.at

    def paint(self, painter):
        r = 7.5 if self.valid else 5.5
        painter.setPen(QPen(PURPLE if self.kind == "objects" else BLUE, 3 if self.valid else 1.8))
        painter.setBrush(PAPER if self.is_input else painter.pen().color())
        if self.kind == "objects":
            x, y, d = self.at.x(), self.at.y(), r + 1.5
            painter.drawPolygon(QPolygonF([QPointF(x, y - d), QPointF(x + d, y), QPointF(x, y + d), QPointF(x - d, y)]))
        else:
            painter.drawEllipse(self.at, r, r)
        if self.valid:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(painter.pen().color(), 1.2, Qt.PenStyle.DotLine))
            painter.drawEllipse(self.at, 13, 13)


class Node(QGraphicsItem):
    """หนึ่งขั้นตอน หรือภาพต้นฉบับเมื่อ block เป็น None"""

    def __init__(self, step_id, block):
        super().__init__()
        self.step_id, self.block = step_id, block
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setZValue(1)
        self.number, self.enabled, self.final, self.auto_text = 0, True, False, ""
        self.status, self.detail = "", ""  # status: "" | "error" | "warning"
        self.thumb, self.shown = QPixmap(), None
        self.h = node_height(block)
        self.top = LABELS if block and self.h - LABELS * block.makes_objects > BODY else 0
        self.inputs, self.outputs = {}, {}
        if block:
            n = len(block.ports)
            for i, p in enumerate(block.ports):
                self.inputs[p.key] = Socket(self, p.key, p.label, p.kind, True, WIDTH * (2 * i + 1) / (2 * n), 0)
        if block and block.makes_objects:
            self.outputs["image"] = Socket(self, "image", "ภาพ", "image", False, WIDTH / 4, self.h)
            self.outputs["objects"] = Socket(self, "objects", "ผลวัด", "objects", False, WIDTH * 3 / 4, self.h)
        else:
            self.outputs["image"] = Socket(self, "image", "ภาพ", "image", False, WIDTH / 2, self.h)
        self.names = split_name(block.name) if block else ("ภาพต้นฉบับ", "")

    def sockets(self):
        return [*self.inputs.values(), *self.outputs.values()]

    def rect(self) -> QRectF:
        return QRectF(0, 0, WIDTH, self.h)

    def check_rect(self) -> QRectF:
        return QRectF(WIDTH - 25, self.top + 8, 17, 17)

    def boundingRect(self):
        return self.rect().adjusted(-16, -16, 16, 26)

    def shape(self):
        path = QPainterPath()
        path.addRect(self.rect())
        return path

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return QPointF(snap(value.x()), snap(value.y()))
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged and self.scene():
            self.scene().node_moved()
        return super().itemChange(change, value)

    def state_text(self) -> str:
        if not self.enabled:
            return "○ ปิดอยู่"
        return {"error": "✖ มีปัญหา", "warning": "⚠ ควรตรวจ"}.get(self.status, self.detail)

    def paint(self, painter, _option, _widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bad = {"error": RED, "warning": AMBER}.get(self.status) if self.enabled else None
        pen = QPen(BLUE, 3) if self.isSelected() else QPen(bad or LINE, 1.6 if bad else 1.2)
        if not self.enabled:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(QColor("#eaf2fa") if self.isSelected() else PAPER if self.enabled else QColor("#eceef0"))
        painter.drawRoundedRect(self.rect(), 6, 6)

        painter.translate(0, self.top)
        box = THUMB
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#2b3036") if not self.thumb.isNull() else QColor("#dde2e6"))
        painter.drawRect(box)
        if not self.thumb.isNull():
            size = QSize(self.thumb.size()).scaled(box.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
            target = QRectF(0, 0, size.width(), size.height())
            target.moveCenter(box.center())
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.setOpacity(1 if self.enabled else 0.4)
            painter.drawPixmap(target, self.thumb, QRectF(self.thumb.rect()))
            painter.setOpacity(1)

        x = box.right() + 8
        room = WIDTH - x - (30 if self.block else 8)
        title = f"{self.number}. {self.names[0]}" if self.block else self.names[0]
        self._text(painter, title, QRectF(x, 5, room, 21), font(9.5, True), INK if self.enabled else MUTED)
        self._text(painter, self.names[1], QRectF(x, 25, WIDTH - x - 8, 18), font(8.5), MUTED)
        self._text(painter, self.state_text(), QRectF(x, 43 if self.names[1] or not self.block else 27, WIDTH - x - 8, 19), font(9, bool(bad) or not self.enabled), bad or MUTED)
        painter.translate(0, -self.top)

        if self.block:  # ช่องติ๊กเหมือนในรายการ
            c = self.check_rect()
            painter.setPen(QPen(MUTED, 1.2))
            painter.setBrush(PAPER)
            painter.drawRoundedRect(c, 2, 2)
            if self.enabled:
                painter.setPen(QPen(INK, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPolyline(QPolygonF([c.topLeft() + QPointF(4, 9), c.topLeft() + QPointF(7.5, 12.5), c.topLeft() + QPointF(13.5, 5)]))

        for group, y in ((self.inputs, 5), (self.outputs, self.h - LABELS - 4)):
            if (group is self.inputs and not self.top) or (group is self.outputs and len(group) < 2):
                continue
            width = WIDTH / len(group)
            for s in group.values():
                text = self.auto_text if s.key == "draw_on" and self.auto_text else s.label
                area = QRectF(s.at.x() - width / 2 + 4, y, width - 8, LABELS)
                self._text(painter, text, area, font(8), PURPLE if s.kind == "objects" else BLUE, Qt.AlignmentFlag.AlignHCenter)
        for s in self.sockets():
            s.paint(painter)
        if self.final:
            area = QRectF(WIDTH - 98, self.h - 2, 92, 21)
            if len(self.outputs) > 1:
                area.moveLeft(WIDTH / 2 - 46)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(INK)
            painter.drawRoundedRect(area, 4, 4)
            self._text(painter, "★ ผลของงาน", area, font(8.5, True), PAPER, Qt.AlignmentFlag.AlignHCenter)

    @staticmethod
    def _text(painter, text, area, f, color, align=Qt.AlignmentFlag.AlignLeft):
        painter.setFont(f)
        painter.setPen(color)
        text = QFontMetricsF(f).elidedText(text, Qt.TextElideMode.ElideRight, area.width())
        painter.drawText(area, align | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextDontClip, text)


def wire_path(a: QPointF, b: QPointF, blocks=()) -> QPainterPath:
    """สายโค้งจากบนลงล่าง ถ้ามีขั้นอื่นขวางอยู่ให้อ้อมทางขวา"""
    path = QPainterPath(a)
    low, high = min(a.x(), b.x()) - 4, max(a.x(), b.x()) + 4
    wall = [r for r in blocks if r.left() < high and r.right() > low and r.top() > a.y() and r.bottom() < b.y()]
    if b.y() > a.y() and wall:
        lane = max(max(r.right() for r in wall) + 24, high)
        path.cubicTo(a + QPointF(0, 34), QPointF(lane, a.y()), QPointF(lane, a.y() + 46))
        path.lineTo(lane, b.y() - 46)
        path.cubicTo(QPointF(lane, b.y()), b - QPointF(0, 34), b)
        return path
    reach = max(18.0, min(80.0, abs(b.y() - a.y()) / 2)) if b.y() > a.y() else 80.0
    path.cubicTo(a + QPointF(0, reach), b - QPointF(0, reach), b)
    return path


def wire_pen(kind, strong=False, auto=False) -> QPen:
    """ผลวัดเป็นเส้นประหนา ภาพเป็นเส้นทึบ สายอัตโนมัติเป็นจุด"""
    pen = QPen(PURPLE if kind == "objects" else BLUE, 2.8 if kind == "objects" else 2)
    if kind == "objects":
        pen.setDashPattern([3, 2])
    if auto:
        pen = QPen(LINE, 1.8, Qt.PenStyle.DotLine)
    if strong:
        pen.setWidthF(5)
    return pen


class Wire(QGraphicsItem):
    def __init__(self, start: Socket, end: Socket, auto=False):
        super().__init__()
        self.start, self.end, self.auto, self.hot = start, end, auto, False
        self.path = QPainterPath()

    @property
    def key(self):
        return self.end.node.step_id, self.end.key

    def update_path(self, rects):
        self.prepareGeometryChange()
        self.path = wire_path(self.start.scene_pos(), self.end.scene_pos(), rects)

    def boundingRect(self):
        return self.path.boundingRect().adjusted(-12, -12, 12, 12)

    def shape(self):
        stroke = QPainterPathStroker()
        stroke.setWidth(22)
        return stroke.createStroke(self.path)

    def paint(self, painter, _option, _widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(wire_pen(self.end.kind, self.hot, self.auto))
        painter.drawPath(self.path)


class Scene(QGraphicsScene):
    """เก็บขั้นและสาย และวาดสิ่งที่กำลังลากอยู่"""

    def __init__(self):
        super().__init__()
        self.nodes: dict = {}
        self.wires: list[Wire] = []
        self.loose = None  # (จุดเริ่ม, จุดปลาย, kind) สายที่กำลังลาก
        self.ghost = None  # (กรอบ, ชื่อ) ขั้นที่กำลังลากเข้ามา
        self.quiet = False

    def node_moved(self):
        if not self.quiet:
            self.route()

    def route(self):
        rects = {sid: n.rect().translated(n.pos()) for sid, n in self.nodes.items()}
        for w in self.wires:
            ends = (w.start.node.step_id, w.end.node.step_id)
            w.update_path([r for sid, r in rects.items() if sid not in ends])

    def drawForeground(self, painter, _rect):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.loose:
            a, b, kind = self.loose
            painter.setPen(wire_pen(kind))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(wire_path(a, b))
        if self.ghost:
            area, name = self.ghost
            painter.setPen(QPen(BLUE, 2, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(255, 255, 255, 225))
            painter.drawRoundedRect(area, 6, 6)
            Node._text(painter, name, area.adjusted(10, 0, -10, 0), font(9.5, True), INK, Qt.AlignmentFlag.AlignHCenter)


class View(QGraphicsView):
    """ลากที่ว่าง = เลื่อนผัง, Shift+ลาก = เลือกหลายขั้น, ล้อเมาส์ = ซูม"""

    def __init__(self, canvas):
        super().__init__(canvas.scene)
        self.canvas = canvas
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setRubberBandSelectionMode(Qt.ItemSelectionMode.IntersectsItemShape)
        self.setMouseTracking(True)
        self.setMinimumSize(240, 200)
        self.setAcceptDrops(False)  # หน้าต่างหลักเป็นคนรับไฟล์ที่ลากมาวาง
        self.auto_fit, self.whole = True, False
        self._pan = self._wire = self._before = None
        self.horizontalScrollBar().valueChanged.connect(canvas.schedule)
        self.verticalScrollBar().valueChanged.connect(canvas.schedule)

    # ---------- ซูม ----------
    def show_all(self, *_):
        self.whole = True
        self.fit()

    def fit(self):
        """พอดีช่อง แต่ไม่ย่อจนอ่านไม่ออก เว้นแต่ผู้ใช้สั่งให้เห็นทั้งผัง"""
        self.auto_fit = True
        rects = [n.mapRectToScene(n.rect()) for n in self.canvas.scene.nodes.values()]
        area = QRectF()
        for r in rects:
            area = area.united(r)
        area = area.adjusted(-40, -24, 40, 36)
        size = self.viewport().size()
        zoom = min(size.width() / area.width(), size.height() / area.height(), 1.0)
        zoom = max(zoom, MIN_ZOOM if self.whole else READABLE)
        self.resetTransform()
        self.scale(zoom, zoom)
        # เห็นไม่หมด ให้เห็นขั้นที่เลือกอยู่
        current = self.canvas.scene.nodes[self.canvas.current]
        center, half = current.mapToScene(current.rect().center()), (size.width() / zoom / 2, size.height() / zoom / 2)
        x = area.center().x() if area.width() <= 2 * half[0] else min(max(center.x(), area.left() + half[0]), area.right() - half[0])
        y = area.center().y() if area.height() <= 2 * half[1] else min(max(center.y(), area.top() + half[1]), area.bottom() - half[1])
        self.centerOn(x, y)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.auto_fit and self.canvas.scene.nodes:
            self.fit()
        self.canvas.place_note()

    def wheelEvent(self, event):
        turn = event.angleDelta().y()
        if not turn:
            return
        self.zoom_to(self.transform().m11() * 1.2 ** (turn / 120))

    def zoom_to(self, zoom):
        factor = min(max(zoom, MIN_ZOOM), MAX_ZOOM) / self.transform().m11()
        self.auto_fit = False
        self.scale(factor, factor)
        self.canvas.schedule()

    def zoom_by(self, factor):
        self._from_center(self.transform().m11() * factor)

    def zoom_full(self):
        self._from_center(1.0)

    def _from_center(self, zoom):
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)  # สั่งจากแป้นพิมพ์ ไม่เกี่ยวกับตำแหน่งเมาส์
        self.zoom_to(zoom)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor("#f5f6f7"))
        if self.transform().m11() < 0.5:
            return
        painter.setPen(QPen(QColor("#d3d8dc"), 1.5))
        x0, y0 = math.floor(rect.left() / GRID) * GRID, math.floor(rect.top() / GRID) * GRID
        painter.drawPoints([QPointF(x, y) for x in range(x0, int(rect.right()) + 1, GRID) for y in range(y0, int(rect.bottom()) + 1, GRID)])

    # ---------- หาสิ่งที่อยู่ใต้เมาส์ ----------
    def socket_at(self, pos) -> Socket | None:
        reach = max(12.0, 10 / self.transform().m11())
        near = [(math.hypot(*(s.scene_pos() - pos).toTuple()), s) for n in self.canvas.scene.nodes.values() for s in n.sockets()]
        distance, socket = min(near, key=lambda d: d[0])
        return socket if distance <= reach else None

    def node_at(self, pos) -> Node | None:
        return next((i for i in self.canvas.scene.items(pos) if isinstance(i, Node)), None)

    def wire_at(self, pos) -> Wire | None:
        return next((i for i in self.canvas.scene.items(pos) if isinstance(i, Wire) and not i.auto), None)

    def wire_near(self, pos) -> Wire | None:
        """สายใกล้เมาส์ที่สุด ใช้ตอนวางขั้นใหม่ ซึ่งไม่ต้องเล็งให้ตรงเส้น"""
        def distance(wire):
            return min(math.hypot(*(wire.path.pointAtPercent(i / 20) - pos).toTuple()) for i in range(21))

        around = QRectF(pos.x() - 45, pos.y() - 15, 90, 30)
        near = [i for i in self.canvas.scene.items(around) if isinstance(i, Wire) and not i.auto]
        return min(near, key=distance, default=None)

    # ---------- เมาส์ ----------
    def mousePressEvent(self, event):
        left = event.button() == Qt.MouseButton.LeftButton
        pos = self.mapToScene(event.position().toPoint())
        if self._busy():
            return
        if left and (socket := self.socket_at(pos)):
            self._wire = (socket, self.canvas.begin_wire(socket))
            return self._drag_wire(pos)
        node = self.node_at(pos)
        if left and node and node.block and node.check_rect().contains(node.mapFromScene(pos)):
            return self.canvas.set_enabled([node.step_id], not node.enabled)
        shift = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        if event.button() == Qt.MouseButton.MiddleButton or (left and not node and not shift):
            self._pan = (event.position(), event.position())
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() == Qt.MouseButton.RightButton:
            return
        self.setDragMode(QGraphicsView.DragMode.NoDrag if node else QGraphicsView.DragMode.RubberBandDrag)
        self._before = {sid: n.pos() for sid, n in self.canvas.scene.nodes.items()}
        super().mousePressEvent(event)

    def _busy(self):
        return self._wire or self._pan or self._before is not None

    def mouseMoveEvent(self, event):
        if self._wire:
            return self._drag_wire(self.mapToScene(event.position().toPoint()))
        if self._pan:
            start, last = self._pan
            if (event.position() - start).manhattanLength() >= 4:
                step = event.position() - last
                self.auto_fit = False
                self.horizontalScrollBar().setValue(round(self.horizontalScrollBar().value() - step.x()))
                self.verticalScrollBar().setValue(round(self.verticalScrollBar().value() - step.y()))
                self._pan = (QPointF(-99, -99), event.position())  # เลยระยะคลิกแล้ว ลากต่อได้ทันที
            return
        if self._before is None:
            socket = self.socket_at(self.mapToScene(event.position().toPoint()))
            self.viewport().setCursor(Qt.CursorShape.CrossCursor if socket else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._wire and event.button() == Qt.MouseButton.LeftButton:
            pos = self.mapToScene(event.position().toPoint())
            start, refusals = self._wire
            target = self._target(pos, refusals)
            self.cancel()
            return self.canvas.end_wire(start, target, refusals)
        if self._pan:
            clicked = self._pan[0].x() != -99
            self.cancel()
            if clicked:
                self.canvas.restore_selection()
            return
        super().mouseReleaseEvent(event)
        before, self._before = self._before, None
        if before is not None:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            nodes = self.canvas.scene.nodes
            moved = {sid: nodes[sid].pos() for sid, p in before.items() if sid in nodes and nodes[sid].pos() != p}
            if moved:
                self.auto_fit = False
                self.canvas.moved(moved)

    def mouseDoubleClickEvent(self, event):
        self.mousePressEvent(event)

    def _drag_wire(self, pos):
        start, refusals = self._wire
        target = self._target(pos, refusals)
        end = target.scene_pos() if target else pos
        a, b = (end, start.scene_pos()) if start.is_input else (start.scene_pos(), end)
        self.canvas.scene.loose = (a, b, start.kind)
        self.canvas.say(refusals.get(target, "") if target else "", keep=True)
        self.canvas.scene.update()

    def _target(self, pos, refusals) -> Socket | None:
        """จุดใต้เมาส์ หรือจุดที่ต่อได้ของขั้นใต้เมาส์ ไม่ต้องเล็งให้ตรงจุดพอดี"""
        socket = self.socket_at(pos)
        if socket in refusals:
            return socket
        node = self.node_at(pos)
        mine = [s for s in refusals if s.node is node]
        return min(mine, key=lambda s: (bool(refusals[s]), (s.scene_pos() - pos).manhattanLength()), default=None)

    def cancel(self):
        """หยุดสิ่งที่กำลังลากอยู่"""
        if self._wire:
            self.canvas.clear_wire()
        self._wire = self._pan = self._before = None
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor)

    def keyPressEvent(self, event):
        held = Qt.KeyboardModifier
        plain = not event.modifiers() & (held.ControlModifier | held.ShiftModifier | held.AltModifier)
        if event.key() == Qt.Key.Key_Escape and self._busy():
            self.abort()
        elif event.key() in ARROWS and plain:
            if not self._busy():
                self.canvas.walk(*ARROWS[event.key()])
        elif event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            event.ignore()  # QGraphicsView รับปุ่มไว้เฉยๆ หน้าต่างหลักจะไม่ได้ปุ่มนี้
        else:
            super().keyPressEvent(event)

    def abort(self):
        """Esc ระหว่างลาก: ขั้นที่ย้ายกลับที่เดิม"""
        before = self._before or {}
        if before:
            grabbed = self.canvas.scene.mouseGrabberItem()
            if grabbed:
                grabbed.ungrabMouse()
            for sid, p in before.items():
                if sid in self.canvas.scene.nodes:
                    self.canvas.scene.nodes[sid].setPos(p)
        self.cancel()

    def contextMenuEvent(self, event):
        if event.reason() == event.Reason.Keyboard:
            node = self.canvas.scene.nodes[self.canvas.current]
            at = node.mapToScene(node.rect().center())
            self.canvas.menu_at(at).exec(self.viewport().mapToGlobal(self.mapFromScene(at)))
        elif not self._busy():
            self.canvas.menu_at(self.mapToScene(event.pos())).exec(event.globalPos())


class Palette(QListWidget):
    """รายการ block ลากไปวางบนผัง หรือดับเบิลคลิกเพื่อต่อท้ายขั้นที่เลือก

    จัดการเมาส์เองแทน QDrag เพื่อให้ผังแสดงตำแหน่งและสายที่จะได้ระหว่างลาก
    """

    dragged = Signal(str, object)  # block, ตำแหน่งบนจอ
    dropped = Signal(str, object)
    canceled = Signal()
    chosen = Signal(str)

    def __init__(self):
        super().__init__()
        self.setFixedWidth(142)
        self.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrap(True)
        self.setStyleSheet("QListWidget::item { padding: 5px 4px; border-bottom: 1px solid #e3e7ea; }")
        for block in BLOCKS.values():
            thai, english = split_name(block.name)
            item = QListWidgetItem(f"{thai}\n{english}" if english else thai)
            item.setData(Qt.ItemDataRole.UserRole, block.id)
            item.setToolTip(f"{block.help}\nลากไปวางบนผัง หรือดับเบิลคลิก")
            self.addItem(item)
        self._press = None
        self._dragging = False

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        item = self.itemAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and item:
            self._press = (event.position(), item.data(Qt.ItemDataRole.UserRole))

    def mouseMoveEvent(self, event):
        if not self._press:
            return
        start, block = self._press
        if self._dragging or (event.position() - start).manhattanLength() >= QApplication.startDragDistance():
            self._dragging = True
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            self.dragged.emit(block, event.globalPosition())

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        press, dragging = self._press, self._dragging
        self._stop()
        if press and dragging:
            self.dropped.emit(press[1], event.globalPosition())

    def mouseDoubleClickEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and item:
            self.chosen.emit(item.data(Qt.ItemDataRole.UserRole))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self._dragging:
            self._stop()
            self.canceled.emit()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem():
            self.chosen.emit(self.currentItem().data(Qt.ItemDataRole.UserRole))
        else:
            super().keyPressEvent(event)

    def _stop(self):
        self._press, self._dragging = None, False
        self.viewport().unsetCursor()


# ---------- ผังทั้งหน้า ----------
class Canvas(QWidget):
    edited = Signal(object)  # ฟังก์ชัน(pipe) คืน id ของขั้นที่ควรเลือกต่อ หรือ None
    selected = Signal(object)  # SOURCE หรือ id

    def __init__(self):
        super().__init__()
        self.pipe = Pipeline()
        self.current = SOURCE
        self.step_actions = []  # คำสั่งของขั้นจากหน้าต่างหลัก แสดงในเมนูคลิกขวา
        self._results, self._image = {}, None
        self._bounds = None
        self._quiet = False
        self.scene = Scene()
        self.view = View(self)
        self.palette_list = Palette()
        self.palette_list.dragged.connect(self._drag)
        self.palette_list.dropped.connect(self._drop)
        self.palette_list.canceled.connect(self._clear_drag)
        self.palette_list.chosen.connect(self.add_after)
        self.scene.selectionChanged.connect(self._selection_changed)

        self.note = QLabel(self.view.viewport())
        self.note.setWordWrap(True)
        self.note.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.note.setStyleSheet("background: #fff3cd; color: #5c4400; border: 1px solid #d9c37a; padding: 6px;")
        self.note.hide()
        self.hint = QLabel("ลากขั้นตอนจากทางซ้ายมาวางที่นี่\nหรือดับเบิลคลิกที่ชื่อขั้นตอน", self.view.viewport())
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hint.setStyleSheet("color: #55606b; background: transparent;")
        self._note_timer = QTimer(self, singleShot=True, interval=5000)
        self._note_timer.timeout.connect(self.note.hide)
        self._thumb_timer = QTimer(self, singleShot=True, interval=THUMB_EVERY_MS)
        self._thumb_timer.timeout.connect(self._update_nodes)

        self.arrange_button, self.fit_button, self.delete_button = QPushButton("จัดเรียง"), QPushButton("พอดีช่อง"), QPushButton("ลบ")
        self.arrange_button.setToolTip("เรียงขั้นตอนจากบนลงล่างให้อัตโนมัติ")
        self.fit_button.setToolTip(tip("zoom_fit", "แสดงทั้งผัง\nหมุนล้อเมาส์เพื่อซูม ลากที่ว่างเพื่อเลื่อน"))
        self.delete_button.setToolTip(tip("delete_step", "ลบขั้นที่เลือก\nกด Shift แล้วลากเพื่อเลือกหลายขั้น"))
        self.arrange_button.clicked.connect(self.arrange)
        self.fit_button.clicked.connect(self.view.show_all)
        self.delete_button.clicked.connect(self.delete)
        buttons = QHBoxLayout()
        for b in (self.arrange_button, self.fit_button, self.delete_button):
            buttons.addWidget(b)
        middle = QHBoxLayout()
        middle.addWidget(self.palette_list)
        middle.addWidget(self.view, 1)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addLayout(middle, 1)
        column.addLayout(buttons)

    # ---------- รับข้อมูลจากหน้าต่างหลัก ----------
    def sync(self, pipe: Pipeline, current) -> None:
        """วาดผังให้ตรงกับงาน"""
        self.view.cancel()
        self._clear_drag()
        kept = [sid for sid, n in self.scene.nodes.items() if n.isSelected() and n.block] if current == self.current else []
        self.pipe = pipe
        scene, self._quiet, self.scene.quiet = self.scene, True, True
        steps = {s.id: s for s in pipe.steps}
        for w in scene.wires:
            scene.removeItem(w)
        scene.wires = []
        for sid, node in list(scene.nodes.items()):
            if sid != SOURCE and (sid not in steps or steps[sid].block is not node.block):
                scene.removeItem(scene.nodes.pop(sid))
        for sid in [SOURCE, *steps]:
            if sid not in scene.nodes:
                scene.nodes[sid] = Node(sid, None if sid == SOURCE else steps[sid].block)
                scene.addItem(scene.nodes[sid])
        for sid, (x, y) in positions(pipe).items():
            scene.nodes[sid].setPos(x, y)
        final = next((s.id for s in reversed(pipe.steps) if s.enabled), SOURCE)
        for sid, node in scene.nodes.items():
            node.final = sid == final and bool(pipe.steps)
        for i, step in enumerate(pipe.steps):
            node = scene.nodes[step.id]
            node.number, node.enabled = i + 1, step.enabled
            for port in step.block.ports:
                ref = pipe.wire(i, port.key)
                if port.default == "auto":
                    node.auto_text = "วาดบน: อัตโนมัติ" if ref == "auto" else ""
                if ref not in (None, "auto"):
                    self._add_wire(ref, node.inputs[port.key])
        self.hint.setVisible(not pipe.steps)
        self._quiet = scene.quiet = False
        self.select(current)
        if len(kept) > 1 and current in kept:
            self.select_many(kept)
        bounds = QRectF()
        for node in scene.nodes.values():
            bounds = bounds.united(node.mapRectToScene(node.rect()))
        scene.setSceneRect(bounds.adjusted(-800, -600, 800, 600))
        if bounds != self._bounds:  # การปรับค่าไม่เปลี่ยนรูปผัง จึงไม่ขยับมุมมอง
            self._bounds = bounds
            if self.view.auto_fit:
                self.view.fit()
            else:
                node = scene.nodes[self.current]
                self.view.ensureVisible(node.mapRectToScene(node.rect()), 10, 10)
        self._update_nodes()

    def reset_view(self) -> None:
        """เปิดงานอื่น เริ่มมุมมองใหม่"""
        self.view.auto_fit, self.view.whole, self._bounds = True, False, None

    def _add_wire(self, ref, end: Socket, auto=False):
        wire = Wire(self.scene.nodes[ref].outputs[end.kind], end, auto)
        self.scene.addItem(wire)
        self.scene.wires.append(wire)

    def select(self, current) -> None:
        self.current = current if current in self.scene.nodes else SOURCE
        self._quiet = True
        for sid, node in self.scene.nodes.items():
            node.setSelected(sid == self.current)
        self._quiet = False
        self._show_auto_wire()
        self.delete_button.setEnabled(self.current != SOURCE)

    def select_many(self, ids) -> None:
        """เลือกหลายขั้นโดยไม่เปลี่ยนขั้นที่แผงปรับค่าแสดงอยู่"""
        self._quiet = True
        for sid, node in self.scene.nodes.items():
            node.setSelected(sid in ids)
        self._quiet = False
        self.delete_button.setEnabled(bool(self.chosen()))

    def walk(self, dx, dy) -> None:
        """เลือกขั้นข้างเคียงตามทิศของลูกศร"""
        here = self.scene.nodes[self.current].sceneBoundingRect().center()
        best = None
        for sid, node in self.scene.nodes.items():
            d = node.sceneBoundingRect().center() - here
            ahead, aside = d.x() * dx + d.y() * dy, abs(d.x() * dy) + abs(d.y() * dx)
            if ahead > GRID / 2 and aside <= ahead * 2 and (best is None or ahead + 2 * aside < best[0]):
                best = ahead + 2 * aside, sid
        if best:
            self.select(best[1])
            node = self.scene.nodes[self.current]
            self.view.ensureVisible(node.mapRectToScene(node.rect()), 10, 10)
            self.selected.emit(self.current)

    def _show_auto_wire(self):
        """เลือกขั้นที่วาดผลอัตโนมัติ จะเห็นเส้นจุดว่าใช้ภาพจากไหน"""
        for w in [w for w in self.scene.wires if w.auto]:
            self.scene.removeItem(w)
            self.scene.wires.remove(w)
        item = next((p for p in self.pipe.plan() if p.step.id == self.current), None)
        if item:
            for port in item.step.block.ports:
                if item.step.inputs[port.key] == "auto":
                    self._add_wire(item.refs[port.key], self.scene.nodes[self.current].inputs[port.key], True)
        self.scene.route()

    def show_results(self, results: dict, image) -> None:
        self._results, self._image = results, image
        self.schedule()

    def schedule(self, *_):
        if self.hint.isVisible():
            self.place_note()
        if not self._thumb_timer.isActive():
            self._thumb_timer.start()

    def _update_nodes(self):
        """อัปเดตเฉพาะขั้นที่มองเห็น"""
        if not self.isVisible():
            return
        seen = self.view.mapToScene(self.view.viewport().rect()).boundingRect()
        kinds = {p.step.id: p.out_kind for p in self.pipe.plan()}
        for sid, node in self.scene.nodes.items():
            if not node.mapRectToScene(node.rect()).intersects(seen):
                continue
            result = self._results.get(sid) if node.enabled else None
            output = result.output if result else None
            image = self._image if sid == SOURCE else output.image if output else None
            if image is not node.shown:
                node.shown = image
                node.thumb = QPixmap() if image is None else to_pixmap(self._small(image))
            node.status = "error" if result and result.error else "warning" if result and result.warning else ""
            if sid == SOURCE:
                node.detail = "" if image is None else f"{image.shape[1]} × {image.shape[0]} px"
            elif output and output.result:
                node.detail = f"{output.result}  {len(output.objects)} ชิ้น"
            elif output and output.objects is not None:
                node.detail = f"พบ {len(output.objects)} ชิ้น"
            else:
                node.detail = KIND_NAMES.get(kinds.get(sid), "ภาพขาวดำ") if output else ""
            note = (result.error or result.warning) if result else "" if node.enabled else "ขั้นนี้ปิดอยู่ ภาพผ่านไปขั้นถัดไปโดยไม่เปลี่ยน"
            about = node.block.name if node.block else "ภาพที่เปิดไว้หรือภาพจากกล้อง"
            node.setToolTip(f"{about}\n{note}" if note else about)
            node.update()

    @staticmethod
    def _small(image: np.ndarray) -> np.ndarray:
        h, w = image.shape[:2]
        scale = min(THUMB.width() * 2 / w, THUMB.height() * 2 / h, 1)
        return cv2.resize(image, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)

    def showEvent(self, event):
        super().showEvent(event)
        if self.view.auto_fit and self.scene.nodes:
            self.view.fit()
        self._update_nodes()

    # ---------- ข้อความ ----------
    def say(self, text: str, keep=False) -> None:
        self._note_timer.stop()
        self.note.setText(text)
        self.note.setVisible(bool(text))
        if text:
            self.place_note()
            if not keep:
                self._note_timer.start()

    def place_note(self):
        area = self.view.viewport().rect()
        if SOURCE in self.scene.nodes:  # ใต้ภาพต้นฉบับเสมอ ไม่ทับกัน
            node = self.scene.nodes[SOURCE]
            bottom = self.view.mapFromScene(node.mapToScene(node.rect().bottomLeft())).y()
            self.hint.setGeometry(0, bottom + 14, area.width(), 50)
        width = min(area.width() - 16, 340)
        self.note.setFixedWidth(width)
        height = self.note.heightForWidth(width)
        self.note.setGeometry((area.width() - width) // 2, area.height() - height - 8, width, height)

    # ---------- การเลือก ----------
    def chosen(self) -> list[int]:
        """id ของขั้นที่เลือก ตามลำดับในงาน ไม่รวมภาพต้นฉบับ"""
        return [s.id for s in self.pipe.steps if self.scene.nodes[s.id].isSelected()]

    def _selection_changed(self):
        if self._quiet or not all(isValid(n) for n in self.scene.nodes.values()):  # ตอนปิดหน้าต่าง Qt ลบขั้นทีละตัว
            return
        picked = [sid for sid, n in self.scene.nodes.items() if n.isSelected()]
        self.delete_button.setEnabled(bool(self.chosen()))
        if len(picked) == 1 and picked[0] != self.current:
            self.current = picked[0]
            self._show_auto_wire()
            self.selected.emit(self.current)

    def restore_selection(self):
        """คลิกที่ว่าง: เลิกเลือกหลายขั้น กลับไปขั้นที่แผงปรับค่าแสดงอยู่"""
        self.select(self.current)

    # ---------- ต่อสาย ----------
    def begin_wire(self, start: Socket) -> dict:
        """หาว่าต่อจากจุดนี้ไปจุดไหนได้บ้าง คืน {จุด: เหตุผลที่ต่อไม่ได้ ว่าง = ต่อได้}"""
        refusals = {}
        for node in self.scene.nodes.values():
            for s in (node.outputs if start.is_input else node.inputs).values():
                refusals[s] = self._refusal(*((s, start) if start.is_input else (start, s)))
                s.valid = not refusals[s]
            node.setOpacity(1 if node is start.node or any(s.valid for s in node.sockets()) else 0.45)
        return refusals

    def _refusal(self, out: Socket, into: Socket) -> str:
        if into.kind == "objects" and out.kind != "objects" and out.node.block and out.node.block.makes_objects:
            return "ช่องนี้รับผลวัด ให้ลากจากจุด ◆ ผลวัด"
        if into.kind == "image" and out.kind == "objects":
            return "ช่องนี้รับภาพ ให้ลากจากจุด ● ภาพ"
        return self.pipe.refusal(into.node.step_id, into.key, out.node.step_id)

    def clear_wire(self):
        self.scene.loose = None
        for node in self.scene.nodes.values():
            node.setOpacity(1)
            for s in node.sockets():
                s.valid = False
        self.say("")
        self.scene.update()

    def end_wire(self, start: Socket, target: Socket | None, refusals: dict):
        if target is None:
            return
        if refusals[target]:
            return self.say(refusals[target])
        out, into = (target, start) if start.is_input else (start, target)
        self._connect(into.node.step_id, into.key, out.node.step_id)

    def _connect(self, step_id, key, ref):
        index = next(i for i, s in enumerate(self.pipe.steps) if s.id == step_id)
        if self.pipe.wire(index, key) == ref:
            return

        def change(pipe):
            pipe.connect(step_id, key, ref)
            return step_id

        self.edited.emit(change)

    # ---------- เพิ่มขั้นตอน ----------
    def add_after(self, block_id: str):
        """ต่อท้ายขั้นที่เลือก เหมือนปุ่มเพิ่มในรายการ"""
        self.view.setFocus()  # กดปุ่มกับขั้นที่เพิ่งเพิ่มต่อได้ทันที
        current = self.current

        def change(pipe):
            at = next((i + 1 for i, s in enumerate(pipe.steps) if s.id == current), 0)
            return pipe.add(block_id, at=at).id

        self.edited.emit(change)

    def _spot(self, block_id, point):
        """ตำแหน่งบนผังที่อยู่ใต้เมาส์ หรือ None เมื่ออยู่นอกผัง"""
        local = self.view.viewport().mapFromGlobal(point)
        if not self.view.viewport().rect().contains(local.toPoint()):
            return None
        at = self.view.mapToScene(local.toPoint())
        return at, (snap(at.x() - WIDTH / 2), snap(at.y() - node_height(BLOCKS[block_id]) / 2))

    def _drag(self, block_id, point):
        self._clear_drag()
        spot = self._spot(block_id, point)
        if spot is None:
            return
        at, (x, y) = spot
        wire, height = self.view.wire_near(at), node_height(BLOCKS[block_id])
        self.scene.ghost = (QRectF(x, y, WIDTH, height), split_name(BLOCKS[block_id].name)[0])
        if wire:
            wire.hot = True
            self.say(self.pipe.insert_refusal(block_id, *wire.key) or "ปล่อยเพื่อแทรกบนสายนี้", keep=True)
        else:
            kind = BLOCKS[block_id].ports[0].kind
            makers = [s.id for s in self.pipe.steps if s.block.makes_objects]
            last = self.pipe.steps[-1].id if self.pipe.steps else SOURCE
            origin = last if kind == "image" else makers[-1] if makers else None
            if origin is not None:
                self.scene.loose = (self.scene.nodes[origin].outputs[kind].scene_pos(), QPointF(x + WIDTH / 2, y), kind)
        self.scene.update()

    def _clear_drag(self):
        self.scene.ghost = self.scene.loose = None
        for w in self.scene.wires:
            w.hot = False
        self.say("")
        self.scene.update()

    def _drop(self, block_id, point):
        self._clear_drag()
        spot = self._spot(block_id, point)
        if spot:
            at, corner = spot
            wire = self.view.wire_near(at)
            self.add_at(block_id, corner, wire.key if wire else None)

    def add_at(self, block_id, corner, wire_key=None):
        """วางบนสาย = แทรก วางที่ว่าง = ต่อจากผลของงาน"""
        if wire_key:
            reason = self.pipe.insert_refusal(block_id, *wire_key)
            if reason:
                return self.say(reason)

        def change(pipe):
            if wire_key and not _placed(pipe):
                return pipe.insert(block_id, *wire_key).id  # ผังที่จัดอัตโนมัติอยู่ ให้จัดต่อ
            pin(pipe)
            step = pipe.insert(block_id, *wire_key) if wire_key else pipe.add(block_id)
            step.pos = corner
            make_room(pipe, step)
            return step.id

        self.view.setFocus()
        if not wire_key:
            self.view.auto_fit = False  # ขั้นที่วางต้องอยู่ใต้เมาส์ ไม่ให้ผังขยับหนี
        self.edited.emit(change)

    # ---------- แก้ขั้นที่มีอยู่ ----------
    def moved(self, places: dict):
        def change(pipe):
            pin(pipe)
            for sid, p in places.items():
                if sid == SOURCE:
                    pipe.source_pos = p.toTuple()
                else:
                    next(s for s in pipe.steps if s.id == sid).pos = p.toTuple()

        self.edited.emit(change)

    def delete(self, *_):
        ids = self.chosen()
        if not ids:
            return self.say("ภาพต้นฉบับลบไม่ได้ เปลี่ยนภาพได้ที่ปุ่ม เปิดภาพ" if self.current == SOURCE else "เลือกขั้นที่จะลบก่อน")

        def change(pipe):
            at = 0
            for sid in ids:
                at = next(i for i, s in enumerate(pipe.steps) if s.id == sid)
                pipe.remove(at)
            return pipe.steps[min(at, len(pipe.steps) - 1)].id if pipe.steps else SOURCE

        self.edited.emit(change)

    def set_enabled(self, ids, on: bool):
        def change(pipe):
            for s in pipe.steps:
                if s.id in ids:
                    s.enabled = on

        self.edited.emit(change)

    def arrange(self, *_):
        """ล้างตำแหน่งที่วางเอง ผังจะจัดให้อัตโนมัติ"""
        def change(pipe):
            pipe.source_pos = None
            for s in pipe.steps:
                s.pos = None

        self.view.whole = False
        self.edited.emit(change)
        self.view.fit()

    def _make_final(self, step_id):
        def change(pipe):
            pipe.set_final(step_id)
            return step_id

        self.edited.emit(change)

    # ---------- เมนูคลิกขวา ----------
    def menu_at(self, pos: QPointF) -> QMenu:
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.setToolTipsVisible(True)
        node, wire = self.view.node_at(pos), self.view.wire_at(pos)
        key = wire.key if wire else None
        if node and node.block:
            if not node.isSelected():
                self.scene.clearSelection()
                node.setSelected(True)
            ids = self.chosen()
            on = not node.enabled
            menu.addAction("เปิดใช้" if on else "ปิดใช้", lambda: self.set_enabled(ids, on))
            if len(ids) == 1:
                final = menu.addAction("ใช้เป็นผลของงาน", lambda: self._make_final(ids[0]))
                reason = self.pipe.final_refusal(ids[0])
                final.setEnabled(not reason and self.pipe.steps[-1].id != ids[0])
                final.setToolTip(reason)
                step = next(s for s in self.pipe.steps if s.id == ids[0])
                for port in step.block.ports:
                    if port.default == "auto" and step.inputs[port.key] != "auto":
                        menu.addAction(f"{port.label}: กลับเป็นอัตโนมัติ", lambda k=port.key: self._connect(ids[0], k, "auto"))
            menu.addSeparator()
            menu.addActions(self.step_actions)
            return menu
        if not node:
            add = menu.addMenu("แทรกบนสายนี้" if wire else "เพิ่มขั้นตอนตรงนี้")
            add.setToolTipsVisible(True)
            for block in BLOCKS.values():
                corner = (snap(pos.x() - WIDTH / 2), snap(pos.y() - node_height(block) / 2))
                action = add.addAction(block.name, lambda b=block.id, c=corner: self.add_at(b, c, key))
                reason = self.pipe.insert_refusal(block.id, *wire.key) if wire else ""
                action.setEnabled(not reason)
                action.setToolTip(reason or block.help)
            menu.addSeparator()
        menu.addAction("จัดเรียง", self.arrange)
        menu.addAction("พอดีช่อง", self.view.show_all)
        return menu
