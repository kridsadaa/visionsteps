# VisionSteps

[![CI/CD](https://github.com/kridsadaa/visionsteps/actions/workflows/ci.yml/badge.svg)](https://github.com/kridsadaa/visionsteps/actions/workflows/ci.yml)

โปรแกรมฝึกประมวลผลภาพทีละขั้น ปรับค่าแล้วเห็นผลทันที จากนั้นส่งออกเป็นโค้ด Python (OpenCV) ที่ให้ผลเหมือนกัน

*A small Windows app for learning image processing step by step. Build a pipeline, see each step before and after, then export it as a standalone OpenCV script. The interface is in Thai.*

![หน้าจอ VisionSteps](docs/screenshot.png)

## ดาวน์โหลด

1. ดาวน์โหลด zip จาก [Releases](https://github.com/kridsadaa/visionsteps/releases/latest)
2. แตก zip **ทั้งโฟลเดอร์** แล้วเปิด `VisionSteps.exe`

ใช้กับ Windows 10/11 64-bit ไม่ต้องติดตั้ง Python หรือ OpenCV และใช้งานได้โดยไม่มีอินเทอร์เน็ต โปรแกรมยังไม่มีลายเซ็นดิจิทัล Windows หรือโปรแกรมป้องกันไวรัสจึงอาจเตือนว่าเป็นโปรแกรมที่ไม่รู้จัก เครื่องขององค์กรให้ฝ่าย IT ตรวจและอนุญาตก่อน ค่า SHA-256 ของ zip และ `.exe` อยู่ในหน้า release

ตรวจว่าไฟล์สร้างจาก repo นี้จริง: `gh attestation verify VisionSteps-<เวอร์ชัน>-windows-x64.zip --repo kridsadaa/visionsteps`

## เริ่มใช้

1. เมนู **ตัวอย่าง → งานสำเร็จรูป** จะได้งานนับแหวน 8 วงที่ตัดสินเป็น NG เพราะมีหนึ่งวงเล็กกว่าเกณฑ์
2. คลิกแต่ละขั้นทางซ้ายเพื่อดูภาพก่อนและหลัง แล้วปรับค่าทางขวา
3. กด **Export .py** จะได้ไฟล์โค้ดพร้อมภาพที่ใช้อยู่ กด **F5** เพื่อเลือกไฟล์มารันในโปรแกรม

ที่ขั้น "แยกสี (HSV)" คลิกสีบนภาพก่อนขั้นนี้เพื่อตั้งช่วงสีให้อัตโนมัติ

ถ้าจะรันไฟล์ `.py` นอกโปรแกรม ต้องมี Python และ `pip install opencv-python numpy` ไฟล์ `.py` ทำได้ทุกอย่างที่บัญชีผู้ใช้ทำได้ จึงควรรันเฉพาะไฟล์ที่เชื่อถือ

## ข้อจำกัด

- ใช้เพื่อการเรียนและทดลอง ยังไม่ได้ทดสอบสำหรับตัดสินชิ้นงานจริงในไลน์ผลิต
- ขนาดที่วัดเป็นพิกเซล ยังไม่แปลงเป็นมิลลิเมตร
- ยังไม่รองรับกล้องอุตสาหกรรม, PLC, ไฟล์วิดีโอ และโมเดล AI

## พัฒนาต่อ

```powershell
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m visionsteps
.venv\Scripts\python -m pytest
```

วิธีเพิ่ม block และออกรุ่นใหม่อยู่ใน [CONTRIBUTING.md](CONTRIBUTING.md)

## ที่มาและคำขอบคุณ

แนวคิดเริ่มต้นได้แรงบันดาลใจจาก [FrameLab by IRiSH](https://github.com/kandismixer-lang/MachineVision) เครื่องมือสอนประมวลผลภาพที่มีความสามารถมากกว่า VisionSteps เป็นโปรเจกต์แยกที่เขียนโค้ดขึ้นใหม่ และไม่มีส่วนเกี่ยวข้องอย่างเป็นทางการกับ FrameLab

## สัญญาอนุญาต

[MIT](LICENSE) ซอฟต์แวร์อื่นที่แพ็กมาด้วยดูที่ [THIRD_PARTY.md](THIRD_PARTY.md)
