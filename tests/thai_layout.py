"""กดคีย์ลัดทุกตัวผ่านผังแป้นไทยเกษมณีของ Windows เรียกจาก test_shortcuts.py ในโปรเซสแยก

ส่งข้อความ WM_KEYDOWN ให้หน้าต่างของตัวเองเท่านั้น ไม่ได้จำลองการกดแป้นของเครื่อง
"""

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QEvent, QObject, QSettings, Qt
from PySide6.QtWidgets import QApplication

from visionsteps.window import MainWindow

THAI = 0x41E
KEYS = {"Space": 0x20, "Del": 0x2E, "Up": 0x26, "Down": 0x28, "F1": 0x70, "F5": 0x74, "Backspace": 0x08, "=": 0xBB, "-": 0xBD, "+": 0x6B}
MODIFIERS = {"Ctrl": (0x11, 0xA2), "Shift": (0x10, 0xA0), "Alt": (0x12, 0xA4)}

user32 = ctypes.WinDLL("user32")
user32.LoadKeyboardLayoutW.restype, user32.LoadKeyboardLayoutW.argtypes = ctypes.c_void_p, (wintypes.LPCWSTR, wintypes.UINT)
user32.ActivateKeyboardLayout.restype, user32.ActivateKeyboardLayout.argtypes = ctypes.c_void_p, (ctypes.c_void_p, wintypes.UINT)
user32.GetKeyboardLayout.restype, user32.GetKeyboardLayout.argtypes = ctypes.c_void_p, (wintypes.DWORD,)
user32.SendMessageW.restype, user32.SendMessageW.argtypes = ctypes.c_ssize_t, (wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)


class Watch(QObject):
    def __init__(self):
        super().__init__()
        self.hits = []

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Shortcut:
            self.hits.append((watched.objectName(), event.isAmbiguous()))
            return True
        return False


def split(text):
    """"Ctrl++" -> (["Ctrl"], "+")"""
    parts = text[:-1].split("+") if text.endswith("+") else text.split("+")
    return [m for m in parts[:-1] if m], text[-1] if text.endswith("+") else parts[-1]


def press(app, window, modifiers, vk, extended):
    state = (ctypes.c_ubyte * 256)()
    for m in modifiers:
        for code in MODIFIERS[m]:
            state[code] = 0x80
    alt = "Alt" in modifiers
    low = 1 | user32.MapVirtualKeyW(vk, 0) << 16 | extended << 24 | alt << 29
    user32.SetKeyboardState(state)
    user32.SendMessageW(int(window.winId()), 0x104 if alt else 0x100, vk, low)
    app.processEvents()
    user32.SendMessageW(int(window.winId()), 0x105 if alt else 0x101, vk, low | 1 << 30)
    user32.SetKeyboardState((ctypes.c_ubyte * 256)())
    app.processEvents()


def main():
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, sys.argv[1])
    app = QApplication([])
    window = MainWindow()
    window.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
    window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    window.move(-4000, -4000)
    window.show()
    QApplication.setActiveWindow(window)  # ในสายตาของ Qt เท่านั้น
    before = user32.GetKeyboardLayout(0)
    layout = user32.LoadKeyboardLayoutW("0000041E", 0x80)  # KLF_NOTELLSHELL
    if not layout or layout & 0xFFFF != THAI:
        print("NO THAI LAYOUT")
        return window.close()
    user32.ActivateKeyboardLayout(layout, 0)
    app.processEvents()
    window.add_step("grayscale")
    watch, bad, tried = Watch(), [], 0
    app.installEventFilter(watch)
    for name, action in window.actions_by_id.items():
        action.setEnabled(True)
        action.triggered.connect(lambda *_, n=name: watch.hits.append((n, False)))  # ทางสำรองใน keyPressEvent
        for sequence in action.shortcuts():
            modifiers, key = split(sequence.toString())
            if len(key) > 1 and key not in KEYS:
                continue  # ปุ่มมัลติมีเดียและปุ่มสำรอง ไม่ขึ้นกับผังแป้น
            window.canvas.view.setFocus()
            watch.hits.clear()
            press(app, window, modifiers, KEYS.get(key) or ord(key), key in ("Del", "Up", "Down"))
            tried += 1
            if watch.hits != [(name, False)]:
                bad.append((name, sequence.toString(), list(watch.hits)))
    app.removeEventFilter(watch)
    user32.ActivateKeyboardLayout(before, 0)
    print("BAD" if bad or tried < len(window.actions_by_id) else "OK", tried, ascii(bad))
    window._saved = window._snapshot()
    window.close()


if __name__ == "__main__":
    main()
