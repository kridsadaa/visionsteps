# VisionSteps

[![CI/CD](https://github.com/kridsadaa/visionsteps/actions/workflows/ci.yml/badge.svg)](https://github.com/kridsadaa/visionsteps/actions/workflows/ci.yml)

โปรแกรมฝึกประมวลผลภาพทีละขั้น ปรับค่าแล้วเห็นผลทันที จากนั้นส่งออกเป็นโค้ด Python (OpenCV) ที่ให้ผลเหมือนกัน

*A small Windows app for learning image processing step by step. Build a pipeline, see each step before and after, then export it as a standalone OpenCV script. The interface is in Thai.*

![หน้าจอ VisionSteps](docs/screenshot.png)

## ดาวน์โหลด

1. ดาวน์โหลด zip จาก [Releases](https://github.com/kridsadaa/visionsteps/releases/latest)
2. แตก zip **ทั้งโฟลเดอร์** แล้วเปิด `VisionSteps.exe`

ใช้กับ Windows 10/11 64-bit ไม่ต้องติดตั้ง Python หรือ OpenCV และใช้งานได้โดยไม่มีอินเทอร์เน็ต โปรแกรมยังไม่มีลายเซ็นดิจิทัล Windows หรือโปรแกรมป้องกันไวรัสจึงอาจเตือนว่าเป็นโปรแกรมที่ไม่รู้จัก เครื่องขององค์กรให้ฝ่าย IT ตรวจและอนุญาตก่อน ค่า SHA-256 ของ zip และ `.exe` อยู่ในหน้า release

สมัครขอลายเซ็นจาก SignPath Foundation แล้ว กำลังรอผล ดู [Code signing policy](#code-signing-policy)

ตรวจว่าไฟล์สร้างจาก repo นี้จริง: `gh attestation verify VisionSteps-<เวอร์ชัน>-windows-x64.zip --repo kridsadaa/visionsteps`

## เริ่มใช้

1. เมนู **ตัวอย่าง → งานสำเร็จรูป** จะได้งานนับแหวน 8 วงที่ตัดสินเป็น NG เพราะมีหนึ่งวงเล็กกว่าเกณฑ์
2. คลิกแต่ละขั้นบนผังทางซ้ายเพื่อดูภาพก่อนและหลัง แล้วปรับค่าทางขวา
3. กด **Export .py** จะได้ไฟล์โค้ดพร้อมภาพที่ใช้อยู่ กด **F5** เพื่อเลือกไฟล์มารันในโปรแกรม

เริ่มงานของตัวเอง: ลากไฟล์ภาพมาวางบนหน้าต่าง แล้วลากขั้นตอนจากรายชื่อทางซ้ายมาวางบนผัง หรือดับเบิลคลิกที่ชื่อ

- **ผัง / รายการ** เป็นสองมุมมองของงานเดียวกัน บนผังลากจากจุดใต้กล่องไปยังจุดบนกล่องอื่นเพื่อต่อสาย
- **บนภาพก่อนขั้นนี้** ลากเพื่อวาดกรอบที่ขั้น ROI คลิกสีที่ขั้นแยกสี (HSV) หรือคลิกชิ้นงานที่ขั้นหาและวัดวัตถุ โปรแกรมจะตั้งค่าให้
- **กล้อง** เลือกกล้อง USB ที่ลูกศรข้างปุ่มกล้องสด และปรับค่าที่เมนู กล้อง → ตั้งค่ากล้อง

คีย์ลัดที่ใช้บ่อย: `Ctrl+K` เพิ่มขั้นตอนโดยพิมพ์ชื่อ, `Space` เปิดหรือปิดใช้ขั้นที่เลือก, `Ctrl+C` / `Ctrl+V` คัดลอกขั้นตอนไปวางได้แม้คนละหน้าต่าง, `Ctrl+Z` เลิกทำ กด **F1** เพื่อค้นหาคีย์ลัดทั้งหมด

ถ้าจะรันไฟล์ `.py` นอกโปรแกรม ต้องมี Python และ `pip install opencv-python numpy` ไฟล์ `.py` ทำได้ทุกอย่างที่บัญชีผู้ใช้ทำได้ จึงควรรันเฉพาะไฟล์ที่เชื่อถือ

## ข้อจำกัด

- ใช้เพื่อการเรียนและทดลอง ยังไม่ได้ทดสอบสำหรับตัดสินชิ้นงานจริงในไลน์ผลิต
- การวัดเป็นมิลลิเมตร (รุ่นทดลอง 0.3.0) ใช้มาตราส่วนเดียวทั้งภาพ ไม่แก้ความบิดเบี้ยวของเลนส์ รุ่น 0.2.0 วัดเป็นพิกเซลเท่านั้น
- ยังไม่รองรับกล้องอุตสาหกรรม, PLC, ไฟล์วิดีโอ และโมเดล AI

## Code signing policy

**สถานะ: สมัครกับ SignPath Foundation แล้ว กำลังรอผล ไฟล์ที่แจกตอนนี้ยังไม่มีลายเซ็น** หากได้รับอนุมัติ รุ่นที่เซ็นแล้วจะใช้นโยบายต่อไปนี้

*Status: we have applied to SignPath Foundation and are waiting for the result. Current releases are not signed. If the project is accepted, signed releases will follow this policy:*

- Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).
- Committers and reviewers: [kridsadaa](https://github.com/kridsadaa). Changes proposed by anyone else are reviewed before they are merged.
- Approver: [kridsadaa](https://github.com/kridsadaa). Every release is approved by hand before it is signed.
- Only files built from this repository by [GitHub Actions](.github/workflows/ci.yml) are signed.

### Privacy policy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it. Images and camera video are processed on your computer. Job files, exported scripts, images and inspection logs are saved only where you choose. Window and camera settings are kept in `%APPDATA%\VisionSteps`, and running a script writes a temporary log to your Windows temp folder.

### Uninstall

There is no installer. Delete the extracted folder, and `%APPDATA%\VisionSteps` if you also want to remove the settings.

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
