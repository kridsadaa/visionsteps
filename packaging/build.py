"""แพ็กเป็นโฟลเดอร์ ทดสอบ .exe ที่ได้ แล้วบีบเป็น zip

รันจากโฟลเดอร์หลักของโปรเจกต์: python packaging/build.py
"""

import hashlib
import importlib.metadata as metadata
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from visionsteps import __version__  # noqa: E402

# ส่วนของ Qt ที่โปรแกรมไม่ได้ใช้ ตัดออกเพื่อให้ไฟล์เล็กลง
UNUSED = ("Qt6Pdf", "Qt6Qml", "Qt6Quick", "Qt6Network", "Qt6OpenGL", "Qt6VirtualKeyboard", "Qt6Svg", "opengl32sw", "opencv_videoio_ffmpeg")
UNUSED_PLUGINS = ("tls", "networkinformation", "platforminputcontexts", "iconengines", "generic")

README = f"""VisionSteps {__version__}

1. แตก zip ทั้งโฟลเดอร์ก่อน (อย่าเปิดโปรแกรมจากใน zip)
2. ดับเบิลคลิก VisionSteps.exe ไม่ต้องติดตั้ง Python หรือ OpenCV
3. เมนู ตัวอย่าง -> งานสำเร็จรูป เพื่อดูตัวอย่างการทำงาน

โปรแกรมไม่มีลายเซ็นดิจิทัล Windows จึงอาจเตือนครั้งแรก ตรวจไฟล์ได้ด้วย SHA-256 ในหน้า Releases
ซอร์สโค้ด: https://github.com/kridsadaa/visionsteps
"""


VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable("040904B0", [
      StringStruct("CompanyName", "kridsadaa (open source)"),
      StringStruct("ProductName", "VisionSteps"),
      StringStruct("FileDescription", "VisionSteps - learn image processing step by step"),
      StringStruct("FileVersion", "{version}"),
      StringStruct("ProductVersion", "{version}"),
      StringStruct("InternalName", "VisionSteps"),
      StringStruct("OriginalFilename", "VisionSteps.exe"),
      StringStruct("LegalCopyright", "Copyright (c) 2026 kridsadaa. MIT License."),
      StringStruct("Comments", "https://github.com/kridsadaa/visionsteps"),
    ])]),
    VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
  ],
)
"""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def collect_licenses(target: Path) -> None:
    target.mkdir()
    shutil.copy(ROOT / "LICENSE", target / "VisionSteps-MIT.txt")
    shutil.copy(ROOT / "THIRD_PARTY.md", target)
    for f in (ROOT / "packaging/licenses").iterdir():
        shutil.copy(f, target)
    for package in ("numpy", "opencv-python", "cv2-enumerate-cameras", "pyinstaller"):
        for f in metadata.files(package):
            if ".dist-info" in str(f) and any(w in f.name.upper() for w in ("LICENSE", "COPYING")):
                shutil.copy(f.locate(), target / ("-".join([package, *f.parts[1:]])))
    python = Path(sys.base_prefix) / "LICENSE.txt"
    if not python.exists():
        raise SystemExit(f"ไม่พบ {python}")
    shutil.copy(python, target / "Python-LICENSE.txt")


def camera_library() -> Path:
    """DLL ของ cv2-enumerate-cameras อยู่นอกโฟลเดอร์แพ็กเกจ PyInstaller จึงไม่เก็บมาให้ครบ"""
    return next(Path(f.locate()).resolve() for f in metadata.files("cv2-enumerate-cameras") if f.suffix == ".dll")


def main() -> None:
    name = f"VisionSteps-{__version__}-windows-x64"
    dist, work = ROOT / "dist", ROOT / "build"
    for folder in (dist, work):
        shutil.rmtree(folder, ignore_errors=True)
    work.mkdir()
    info = work / "version.txt"
    numbers = (*map(int, __version__.split("-")[0].split(".")), 0)
    info.write_text(VERSION_INFO.format(numbers=numbers, version=__version__), encoding="utf-8")
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed", "--name", "VisionSteps",
         "--paths", ROOT, "--collect-submodules", "visionsteps", "--icon", ROOT / "packaging/icon.ico", "--version-file", info,
         "--hidden-import", "cv2_enumerate_cameras._windows_backend", "--add-binary", f"{camera_library()}:cv2_enumerate_cameras.libs",
         "--add-data", f"{ROOT / 'visionsteps/icon.png'}:visionsteps", "--distpath", dist, "--workpath", work, "--specpath", work,
         *(x for m in ("tkinter", "pytest", "PySide6.QtNetwork") for x in ("--exclude-module", m)), ROOT / "packaging/launcher.py"],
        check=True, cwd=ROOT,
    )
    app = dist / name
    for attempt in range(20):  # โปรแกรมป้องกันไวรัสอาจกำลังสแกนไฟล์ที่เพิ่งสร้าง
        try:
            (dist / "VisionSteps").rename(app)
            break
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(1)
    for f in sorted((app / "_internal").rglob("*")):
        if f.is_file() and (f.name.startswith(UNUSED) or f.parent.name in UNUSED_PLUGINS or f.name.startswith("qsvg")):
            f.unlink()
    shutil.rmtree(app / "_internal/PySide6/translations", ignore_errors=True)
    # ถ้าขาดไฟล์นี้โปรแกรมยังเปิดได้แต่จะแสดงกล้องเป็นหมายเลข การทดสอบ .exe จึงจับไม่ได้
    for pattern in ("cv2_enumerate_cameras/_windows_backend*.pyd", "cv2_enumerate_cameras.libs/*.dll"):
        if not list((app / "_internal").glob(pattern)):
            raise SystemExit(f"ไม่พบ {pattern} ในโปรแกรมที่แพ็ก")
    collect_licenses(app / "licenses")
    (app / "อ่านก่อนใช้.txt").write_text(README, encoding="utf-8-sig")

    with tempfile.TemporaryDirectory() as temp:
        report = Path(temp) / "report.txt"
        code = subprocess.run([app / "VisionSteps.exe", "--self-test", report], timeout=180, cwd=temp).returncode
        text = report.read_text(encoding="utf-8") if report.exists() else "ไม่มีรายงาน"
        print(text)
        if code or not text.startswith("PASS"):
            raise SystemExit(f"ทดสอบ .exe ไม่ผ่าน (exit {code})")

    archive = Path(shutil.make_archive(str(dist / name), "zip", dist, name))
    digest, exe_digest = sha256(archive), sha256(app / "VisionSteps.exe")
    (dist / f"{name}.zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii", newline="\n")
    (dist / "VisionSteps.exe.sha256").write_text(f"{exe_digest}  VisionSteps.exe\n", encoding="ascii", newline="\n")
    size = sum(f.stat().st_size for f in app.rglob("*") if f.is_file())
    print(f"{archive.name}: zip {archive.stat().st_size / 1e6:.0f} MB, แตกแล้ว {size / 1e6:.0f} MB\nSHA-256 {digest}\nSHA-256 ของ .exe {exe_digest}")


if __name__ == "__main__":
    main()
