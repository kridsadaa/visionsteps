# พัฒนา VisionSteps

## เพิ่ม block

สร้างไฟล์ใหม่ใน `visionsteps/blocks/` โปรแกรมจะค้นหาและสร้างแถบปรับค่าให้เอง ตัวอย่าง block กลับสีภาพ:

```python
import cv2

from .base import Block, Output


class Invert(Block):
    id = "invert"                 # ห้ามเปลี่ยนหลังออกรุ่นแล้ว ไฟล์งานเก่าอ้างชื่อนี้
    name = "กลับสีภาพ (Invert)"
    help = "ขาวเป็นดำ ดำเป็นขาว"
    order = 35                    # ตำแหน่งในเมนู

    def run(self, inputs, p):     # ใช้ในโปรแกรม ห้ามแก้ภาพใน inputs โดยตรง
        return Output(cv2.bitwise_not(inputs["image"]))

    def code(self, v, p):         # ใช้ตอน Export ต้องให้ผลเท่ากับ run()
        return [f"{v.out} = cv2.bitwise_not({v.inputs['image']})"]
```

- ค่าที่ปรับได้ประกาศใน `params` ด้วย `Number`, `Choice` หรือ `Switch` ดูตัวอย่างใน `threshold.py`
- block ที่อยากให้คลิกหรือลากบนภาพประกาศ `tool` เป็น `"area"` (ดู `hsv_range.py`) หรือ `"frame"` (ดู `roi.py`) โดยไม่ต้องใช้ Qt
- ข้อความบอกผลของขั้นใส่ใน `Output(..., note="...")`
- block ที่รับหลายภาพประกาศ `ports` ดูตัวอย่างใน `contours.py`
- `pytest` จะทดสอบ block ใหม่ให้เองทุกตัวเลือก รวมถึงค่าต่ำสุดและสูงสุด และเทียบผลในโปรแกรมกับโค้ดที่ export ทุกพิกเซล

## CI/CD

| เหตุการณ์ | สิ่งที่ทำ |
|---|---|
| push ไป `main` หรือเปิด pull request | ตรวจโค้ด ทดสอบกับ Python/OpenCV 3 ชุด แพ็ก `.exe` แล้วทดสอบตัวที่แพ็ก |
| push tag `v*` | ทำทั้งหมดข้างบน ตรวจว่า tag ตรงกับเวอร์ชัน แล้วสร้าง release พร้อม zip, SHA-256 และใบรับรองที่มา |

## ออกรุ่นใหม่

1. แก้ `__version__` ใน `visionsteps/__init__.py`
2. เพิ่มหัวข้อ `## <เวอร์ชัน>` ใน `CHANGELOG.md` เนื้อหานี้จะเป็นข้อความใน release
3. commit แล้วรอ CI ผ่าน
4. `git tag -a v0.2.0 -m "VisionSteps 0.2.0"` แล้ว `git push origin v0.2.0`

รุ่นทดลองใช้เลขอย่าง `0.2.0-beta.1` จะออกเป็น pre-release และลิงก์ดาวน์โหลดรุ่นล่าสุดยังชี้รุ่นเดิม
