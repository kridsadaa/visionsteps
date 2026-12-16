# ซอฟต์แวร์อื่นที่แพ็กมาด้วย / Third-party software

VisionSteps เองใช้สัญญา MIT ส่วนไฟล์แจกมีซอฟต์แวร์ต่อไปนี้ ซึ่งใช้สัญญาของตัวเอง

| ซอฟต์แวร์ | สัญญา | ซอร์ส |
|---|---|---|
| Qt 6, PySide6, Shiboken6 | LGPL-3.0 | https://download.qt.io/official_releases/ · https://code.qt.io/cgit/pyside/pyside-setup.git/ |
| OpenCV (opencv-python) | Apache-2.0 และ MIT | https://github.com/opencv/opencv-python |
| NumPy | BSD-3-Clause | https://github.com/numpy/numpy |
| cv2-enumerate-cameras | MIT | https://github.com/lukehugh/cv2_enumerate_cameras |
| Python | PSF License | https://www.python.org/downloads/source/ |
| PyInstaller bootloader | GPL-2.0 พร้อมข้อยกเว้นให้แจกโปรแกรมที่แพ็กได้ | https://github.com/pyinstaller/pyinstaller |

Qt และ PySide6 อยู่เป็นไฟล์ DLL แยกในโฟลเดอร์ `_internal/PySide6` ไม่ได้แก้ไขจากต้นฉบับ ผู้ใช้เปลี่ยนเป็นรุ่นที่เข้ากันได้ของตัวเองได้ตาม LGPL-3.0
ข้อความสัญญาฉบับเต็มอยู่ในโฟลเดอร์ `licenses` ของไฟล์แจก รุ่นที่ใช้อยู่ใน `packaging/requirements.txt`
