"""ตารางคีย์ลัดทั้งโปรแกรม เมนู คำแนะนำบนปุ่ม และหน้าต่าง F1 อ่านจากที่นี่ที่เดียว

where บอกว่าปุ่มทำงานเมื่อโฟกัสอยู่ที่ใด ปุ่มที่ช่องตัวเลขหรือภาพใช้เองมาก่อนคีย์ลัดของหน้าต่างเสมอ
แถวที่ native เป็น True คือปุ่มที่ส่วนนั้นจัดการเอง ไม่ได้เป็นคำสั่งในเมนู
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QKeySequence

Std = QKeySequence.StandardKey

WINDOW = "ทุกที่"
STEPS = "ผังหรือรายการ"  # กล่องซ้ายทั้งกล่อง
NODES = "ขั้นในผังหรือรายการ"  # ตัวผังหรือตัวรายการเท่านั้น เพราะ Space ใช้กดปุ่มด้วย
STEPS_PANEL = "ผัง รายการ หรือแผงปรับค่า"
CANVAS, IMAGE, FRAME, FIELD, CODE = "ผัง", "ช่องภาพ", "ช่องภาพของขั้น ROI", "ช่องตัวเลข", "โค้ดและตารางผล"
RUNNING = "โหมดตรวจงาน ยกเว้นช่องตัวเลข"


@dataclass(frozen=True)
class Shortcut:
    id: str
    group: str
    label: str  # ชื่อในเมนูและในหน้าต่าง F1
    keys: tuple  # ตัวแรกแสดงในเมนู
    where: str = WINDOW
    help: str = ""
    repeat: bool = False  # กดค้างแล้วทำซ้ำ
    native: bool = False

    def sequences(self) -> list[QKeySequence]:
        """ปุ่มทั้งหมด รวมปุ่มสำรองของ Windows เช่น Shift+Ins"""
        found = []
        for key in self.keys:
            for s in QKeySequence.keyBindings(key) if isinstance(key, Std) else [QKeySequence(key)]:
                if s not in found:
                    found.append(s)
        return found

    def text(self) -> str:
        """ปุ่มที่ควรจำ ไม่รวมปุ่มสำรอง"""
        names = []
        for key in self.keys:
            name = key if self.native else QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
            if name not in names:
                names.append(name)
        return " หรือ ".join(names)


FILE, EDIT, STEP, VIEW, RUN, TOOL, TYPING = "ไฟล์", "แก้ไข", "ขั้นตอน", "มุมมอง", "กล้อง Python และช่วยเหลือ", "บนภาพและบนผัง", "ช่องตัวเลข โค้ด และตาราง"

TABLE = (
    Shortcut("open_image", FILE, "เปิดภาพ", ("Ctrl+I",), help="หรือลากไฟล์ภาพมาวางบนหน้าต่าง"),
    Shortcut("new_job", FILE, "งานใหม่", (Std.New,)),
    Shortcut("open_job", FILE, "เปิดงาน", (Std.Open,), help="หรือลากไฟล์ .vsteps มาวางบนหน้าต่าง"),
    Shortcut("save_job", FILE, "บันทึกงาน", (Std.Save,), help="เก็บขั้นตอนและค่าที่ตั้ง ไม่เก็บภาพ"),
    Shortcut("save_job_as", FILE, "บันทึกงานเป็นชื่ออื่น", ("Ctrl+Shift+S",)),

    Shortcut("undo", EDIT, "เลิกทำ", (Std.Undo,), repeat=True),
    Shortcut("redo", EDIT, "ทำซ้ำ", (Std.Redo, "Ctrl+Shift+Z"), repeat=True),
    Shortcut("cut", EDIT, "ตัดขั้นตอน", (Std.Cut,), STEPS),
    Shortcut("copy", EDIT, "คัดลอกขั้นตอน", (Std.Copy,), STEPS_PANEL, "วางในหน้าต่าง VisionSteps อื่นได้"),
    Shortcut("paste", EDIT, "วางขั้นตอน", (Std.Paste,), help="วางต่อจากขั้นที่เลือก"),
    Shortcut("duplicate", EDIT, "ทำสำเนาขั้นตอน", ("Ctrl+D",)),
    Shortcut("select_all", EDIT, "เลือกทุกขั้นตอน", (Std.SelectAll,), STEPS),

    Shortcut("add_step", STEP, "เพิ่มขั้นตอนโดยพิมพ์ชื่อ", ("Ctrl+K",), help="พิมพ์ไทยหรืออังกฤษ แล้วกด Enter"),
    Shortcut("toggle_step", STEP, "เปิดหรือปิดใช้ขั้นตอน", ("Space",), NODES),
    Shortcut("step_up", STEP, "เลื่อนขั้นตอนขึ้น", ("Alt+Up",), STEPS, "ทำก่อนขั้นก่อนหน้า", repeat=True),
    Shortcut("step_down", STEP, "เลื่อนขั้นตอนลง", ("Alt+Down",), STEPS, "ทำหลังขั้นถัดไป", repeat=True),
    Shortcut("delete_step", STEP, "ลบขั้นตอน", ("Del", "Backspace"), STEPS),

    Shortcut("switch_view", VIEW, "สลับผังกับรายการ", ("Ctrl+T",)),
    Shortcut("zoom_in", VIEW, "ซูมเข้า", (Std.ZoomIn, "Ctrl+="), help="ใช้กับภาพหรือผังที่มีกรอบสีฟ้า", repeat=True),
    Shortcut("zoom_out", VIEW, "ซูมออก", (Std.ZoomOut,), help="ใช้กับภาพหรือผังที่มีกรอบสีฟ้า", repeat=True),
    Shortcut("zoom_fit", VIEW, "พอดีช่อง", ("Ctrl+0",), help="ใช้กับภาพหรือผังที่มีกรอบสีฟ้า"),
    Shortcut("zoom_full", VIEW, "ขนาดจริง 100%", ("Ctrl+1",), help="1 พิกเซลของภาพเท่ากับ 1 พิกเซลของจอ"),

    Shortcut("camera", RUN, "กล้องสด", ("Ctrl+L",), help="กดอีกครั้งเพื่อหยุดที่ภาพล่าสุด"),
    Shortcut("run_mode", RUN, "โหมดตรวจงาน", ("Ctrl+R",), help="ล็อกงาน แล้วกดตรวจทีละครั้งหรือตั้งเวลา นับ OK/NG\nกดอีกครั้งเพื่อออก"),
    Shortcut("inspect_now", RUN, "ตรวจหนึ่งครั้ง", ("Space",), RUNNING, "ภาพนิ่งตรวจภาพที่เปิดอยู่ กล้องตรวจภาพถัดไปหลังกด", native=True),
    Shortcut("export", RUN, "Export .py", ("Ctrl+E",), help="บันทึกโค้ด Python พร้อมภาพที่ใช้อยู่"),
    Shortcut("run_script", RUN, "รันไฟล์ .py", ("F5",), help="เลือกไฟล์ .py ที่เชื่อถือได้มารัน"),
    Shortcut("shortcuts", RUN, "คีย์ลัด", (Std.HelpContents,)),

    Shortcut("image_copy", TOOL, "คัดลอกภาพ", ("Ctrl+C",), IMAGE, native=True),
    Shortcut("image_pan", TOOL, "เลื่อนภาพ", ("Space+ลาก", "ลากปุ่มกลาง"), IMAGE, native=True),
    Shortcut("frame_move", TOOL, "ขยับกรอบ 1 px", ("ลูกศร",), FRAME, "กด Shift ด้วย: 10 px", native=True),
    Shortcut("drag_cancel", TOOL, "ยกเลิกการลาก", ("Esc",), "ช่องภาพหรือผัง", native=True),
    Shortcut("node_walk", TOOL, "เลือกขั้นข้างเคียง", ("ลูกศร",), CANVAS, native=True),
    Shortcut("node_band", TOOL, "เลือกหลายขั้น", ("Shift+ลาก", "Ctrl+คลิก"), CANVAS, native=True),

    Shortcut("field_step", TYPING, "เพิ่มหรือลดทีละขั้น", ("ลูกศรขึ้น/ลง",), FIELD, native=True),
    Shortcut("field_done", TYPING, "ใช้ค่าที่พิมพ์", ("Enter",), FIELD, native=True),
    Shortcut("field_edit", TYPING, "ตัด คัดลอก วาง เลือกข้อความ", ("Ctrl+X, C, V, A",), FIELD, "Ctrl+Z ขณะพิมพ์ค้างอยู่ จะเลิกทำเฉพาะที่พิมพ์", native=True),
    Shortcut("text_copy", TYPING, "คัดลอกที่เลือก", ("Ctrl+C",), CODE, native=True),
    Shortcut("text_all", TYPING, "เลือกทั้งหมด", ("Ctrl+A",), CODE, native=True),
)
BY_ID = {s.id: s for s in TABLE}
# ปุ่ม = และ - บนแป้นไทยเป็น ช และ ข Qt จึงจับคู่กับคีย์ลัดไม่ได้ (ตัวอักษรและตัวเลขจับคู่ได้เอง) ดูจากรหัสปุ่มของ Windows แทน
WINDOWS_KEYS = {0xBB: "zoom_in", 0xBD: "zoom_out"}


def tip(shortcut_id: str, text: str = "") -> str:
    """คำแนะนำบนปุ่ม พร้อมคีย์ลัดท้ายบรรทัดแรก"""
    s = BY_ID[shortcut_id]
    first, _, rest = (text or s.label + (f"\n{s.help}" if s.help else "")).partition("\n")
    return f"{first} ({s.text()})" + (f"\n{rest}" if rest else "")


def search(text: str) -> list[Shortcut]:
    """ทุกคำที่พิมพ์ต้องอยู่ในชื่อ ปุ่ม หรือหมวด ไม่สนตัวพิมพ์ใหญ่เล็กและเครื่องหมาย + ตัวอังกฤษตัวเดียวคือปุ่ม"""
    words = text.lower().replace("+", " ").split()
    extra = {"Del": "delete", "Space": "spacebar เว้นวรรค"}

    def matches(s):
        keys = s.text()
        about = " ".join((s.label, keys, s.group, s.where, s.help, *(v for k, v in extra.items() if k in keys))).lower()
        names = keys.lower().replace("+", " ").replace(",", " ").split()
        return all(w in names if len(w) == 1 and w.isascii() else w in about for w in words)

    return [s for s in TABLE if matches(s)]
