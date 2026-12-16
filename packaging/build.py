"""แพ็กเป็นโฟลเดอร์ ทดสอบ .exe ที่ได้ แล้วบีบเป็น zip

รันจากโฟลเดอร์หลักของโปรเจกต์: python packaging/build.py
"""

import hashlib
import importlib.metadata as metadata
import shutil
import subprocess
import sys
import tempfile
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


def collect_licenses(target: Path) -> None:
    target.mkdir()
    shutil.copy(ROOT / "LICENSE", target / "VisionSteps-MIT.txt")
    shutil.copy(ROOT / "THIRD_PARTY.md", target)
    for f in (ROOT / "packaging/licenses").iterdir():
        shutil.copy(f, target)
    for package in ("numpy", "opencv-python", "pyinstaller"):
        for f in metadata.files(package):
            if ".dist-info" in str(f) and any(w in f.name.upper() for w in ("LICENSE", "COPYING")):
                shutil.copy(f.locate(), target / ("-".join([package, *f.parts[1:]])))
    python = Path(sys.base_prefix) / "LICENSE.txt"
    if not python.exists():
        raise SystemExit(f"ไม่พบ {python}")
    shutil.copy(python, target / "Python-LICENSE.txt")


def main() -> None:
    name = f"VisionSteps-{__version__}-windows-x64"
    dist, work = ROOT / "dist", ROOT / "build"
    for folder in (dist, work):
        shutil.rmtree(folder, ignore_errors=True)
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed", "--name", "VisionSteps",
         "--paths", ROOT, "--collect-submodules", "visionsteps", "--distpath", dist, "--workpath", work, "--specpath", work,
         *(x for m in ("tkinter", "pytest", "PySide6.QtNetwork") for x in ("--exclude-module", m)), ROOT / "packaging/launcher.py"],
        check=True, cwd=ROOT,
    )
    app = dist / name
    (dist / "VisionSteps").rename(app)
    for f in sorted((app / "_internal").rglob("*")):
        if f.is_file() and (f.name.startswith(UNUSED) or f.parent.name in UNUSED_PLUGINS or f.name.startswith("qsvg")):
            f.unlink()
    shutil.rmtree(app / "_internal/PySide6/translations", ignore_errors=True)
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
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (dist / f"{name}.zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii", newline="\n")
    size = sum(f.stat().st_size for f in app.rglob("*") if f.is_file())
    print(f"{archive.name}: zip {archive.stat().st_size / 1e6:.0f} MB, แตกแล้ว {size / 1e6:.0f} MB\nSHA-256 {digest}")


if __name__ == "__main__":
    main()
