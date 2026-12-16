"""ค้นหา block ทุกไฟล์ในโฟลเดอร์นี้อัตโนมัติ"""

import importlib
import pkgutil

from .base import Block


def _load() -> dict[str, Block]:
    found: dict[str, Block] = {}
    for info in pkgutil.iter_modules(__path__):
        if info.name == "base":
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        for cls in list(vars(module).values()):
            if isinstance(cls, type) and issubclass(cls, Block) and cls.__module__ == module.__name__:
                if not cls.id or cls.id in found:
                    raise RuntimeError(f"block id ว่างหรือซ้ำ: {cls.id!r} ใน {info.name}")
                found[cls.id] = cls()
    return dict(sorted(found.items(), key=lambda kv: kv[1].order))


BLOCKS = _load()
