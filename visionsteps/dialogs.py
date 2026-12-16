"""หน้าต่างเล็ก: รายการคีย์ลัด และเพิ่มขั้นตอนโดยพิมพ์ชื่อ"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QDialog, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QTableWidget, QTableWidgetItem, QVBoxLayout

from .blocks import BLOCKS
from .shortcuts import search


class ShortcutWindow(QDialog):
    """เปิดค้างไว้ข้างหน้าต่างหลักได้"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("คีย์ลัด")
        self.box = QLineEdit(placeholderText="ค้นหา เช่น ซูม หรือ Ctrl+D", clearButtonEnabled=True)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["คำสั่ง", "ปุ่ม", "ใช้ได้เมื่ออยู่ที่"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.empty = QLabel("ไม่พบคีย์ลัดที่ตรงกับคำค้น ลองพิมพ์ให้สั้นลง")
        self.empty.setObjectName("hint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column = QVBoxLayout(self)
        column.addWidget(self.box)
        column.addWidget(self.table, 1)
        column.addWidget(self.empty, 1)
        self.box.textChanged.connect(self.show_matches)
        self.box.installEventFilter(self)
        self.show_matches("")
        room = self.screen().availableGeometry()
        self.resize(min(680, room.width() - 40), min(640, room.height() - 60))

    def open_at_search(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.box.setFocus()
        self.box.selectAll()

    def show_matches(self, text):
        found = search(text)
        self.table.clearSpans()
        self.table.setRowCount(0)
        group = None
        for s in found:
            if s.group != group:
                group = s.group
                row = self._row()
                item = QTableWidgetItem(group)
                bold = QFont(self.font())
                bold.setBold(True)
                item.setFont(bold)
                item.setBackground(self.palette().alternateBase())
                self.table.setItem(row, 0, item)
                self.table.setSpan(row, 0, 1, 3)
            row = self._row()
            for column, value in enumerate((s.label + (f"\n{s.help}" if s.help else ""), s.text(), s.where)):
                self.table.setItem(row, column, QTableWidgetItem(value))
        self.table.resizeRowsToContents()
        for row in range(self.table.rowCount()):
            self.table.setRowHeight(row, self.table.rowHeight(row) + 6)
        self.table.setVisible(bool(found))
        self.empty.setVisible(not found)

    def _row(self):
        row = self.table.rowCount()
        self.table.insertRow(row)
        return row

    def eventFilter(self, watched, event):
        # ลูกศรและ PageUp/Down เลื่อนตารางได้ทั้งที่ยังพิมพ์อยู่
        if event.type() == QEvent.Type.KeyPress:
            bar = self.table.verticalScrollBar()
            move = {Qt.Key.Key_Down: bar.singleStep(), Qt.Key.Key_Up: -bar.singleStep(), Qt.Key.Key_PageDown: bar.pageStep(), Qt.Key.Key_PageUp: -bar.pageStep()}.get(event.key())
            if move is not None:
                bar.setValue(bar.value() + move)
                return True
        return super().eventFilter(watched, event)


class AddStepBox(QDialog):
    """พิมพ์บางส่วนของชื่อ แล้วกด Enter"""

    chosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Popup)
        self.box = QLineEdit(placeholderText="พิมพ์ชื่อขั้นตอน เช่น แยก หรือ blur")
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.foot = QLabel()
        self.foot.setObjectName("hint")
        column = QVBoxLayout(self)
        for w in (self.box, self.list, self.foot):
            column.addWidget(w)
        self.box.textChanged.connect(self.show_matches)
        self.box.installEventFilter(self)
        self.list.itemClicked.connect(self._take)
        self.resize(340, 360)

    def ask(self, at):
        """at = มุมซ้ายบนบนจอ เลื่อนเข้ามาให้พ้นขอบจอ"""
        self.box.clear()
        self.show_matches("")
        room = self.parent().screen().availableGeometry()
        self.move(min(at.x(), room.right() - self.width()), min(at.y(), room.bottom() - self.height()))
        self.show()
        self.box.setFocus()

    def show_matches(self, text):
        words = text.lower().split()
        self.list.clear()
        for block in BLOCKS.values():
            if all(w in f"{block.name} {block.id}".lower() for w in words):
                item = QListWidgetItem(block.name)
                item.setData(Qt.ItemDataRole.UserRole, block.id)
                item.setToolTip(block.help)
                self.list.addItem(item)
        self.list.setCurrentRow(0)
        self.foot.setText("Enter: เพิ่มต่อจากขั้นที่เลือก   Esc: ปิด" if self.list.count() else "ไม่มีขั้นตอนชื่อนี้ ลองพิมพ์ให้สั้นลง")

    def _take(self, item):
        self.hide()
        self.chosen.emit(item.data(Qt.ItemDataRole.UserRole))

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.KeyPress:
            move = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1}.get(event.key())
            if move and self.list.count():
                self.list.setCurrentRow((self.list.currentRow() + move) % self.list.count())
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self.list.currentItem():
                    self._take(self.list.currentItem())
                return True
        return super().eventFilter(watched, event)
