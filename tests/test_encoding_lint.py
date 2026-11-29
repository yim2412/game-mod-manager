"""encoding 없는 텍스트 입출력을 찾아 실패시킨다.

이 PC 는 UTF-8 로캘이라 encoding 을 빠뜨려도 여기서는 안 깨진다. 남의 PC(CP949)에서만 깨지므로
사람이 보고 잡을 수 없다 — 장치로 막는다.
"""

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUBPROCESS_TEXT = {"run", "Popen", "check_output", "call", "check_call"}


def _kw(call: ast.Call, name: str):
    return next((k.value for k in call.keywords if k.arg == name), None)


def _true(node) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


def _mode(call: ast.Call, pos: int):
    m = _kw(call, "mode")
    if m is None and len(call.args) > pos:
        m = call.args[pos]
    return m


def _binary(mode) -> bool:
    return isinstance(mode, ast.Constant) and isinstance(mode.value, str) and "b" in mode.value


def problems(source: str, name: str = "<src>") -> list[str]:
    out = []
    for n in ast.walk(ast.parse(source)):
        if not isinstance(n, ast.Call) or _kw(n, "encoding") is not None:
            continue
        f = n.func
        attr = f.attr if isinstance(f, ast.Attribute) else None
        base = f.value.id if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) else None
        where = f"{name}:{n.lineno}"
        if isinstance(f, ast.Name) and f.id == "open" and not _binary(_mode(n, 1)):
            out.append(f"{where} open() 에 encoding 없음")
        elif attr == "fdopen" and base == "os" and not _binary(_mode(n, 1)):
            out.append(f"{where} os.fdopen() 에 encoding 없음")
        elif attr == "open" and base not in ("os", "sqlite3") and not _binary(_mode(n, 0)):
            out.append(f"{where} .open() 에 encoding 없음")
        elif attr in ("read_text", "write_text"):
            out.append(f"{where} .{attr}() 에 encoding 없음")
        elif attr in SUBPROCESS_TEXT and base == "subprocess" and (_true(_kw(n, "text")) or _true(_kw(n, "universal_newlines"))):
            out.append(f"{where} subprocess.{attr}(text=True) 에 encoding 없음")
        elif attr == "FileHandler":
            out.append(f"{where} FileHandler 에 encoding 없음")
    return out


class LintSelfTest(unittest.TestCase):
    """검사기가 정말 잡는지 먼저 본다. 여기가 비면 아래 '0건'은 아무 뜻이 없다."""

    BAD = [
        "open(p)", "open(p, 'w')", "open(p, mode='r')", "Path(p).open()", "p.open('w')",
        "p.read_text()", "p.write_text(s)", "os.fdopen(fd, 'w')",
        "subprocess.run(a, text=True)", "subprocess.check_output(a, universal_newlines=True)",
        "logging.FileHandler(p)",
    ]
    GOOD = [
        "open(p, 'rb')", "open(p, encoding='utf-8')", "open(p, 'wb')", "p.open('rb')",
        "p.read_text(encoding='utf-8')", "os.fdopen(fd, 'wb')", "os.open(p, os.O_RDONLY)",
        "sqlite3.connect(p)", "subprocess.run(a, capture_output=True)",
        "subprocess.run(a, text=True, encoding='oem')", "p.read_bytes()",
    ]

    def test_bad_are_caught(self):
        for s in self.BAD:
            self.assertEqual(len(problems(s)), 1, s)

    def test_good_pass(self):
        for s in self.GOOD:
            self.assertEqual(problems(s), [], s)


class RepoTest(unittest.TestCase):
    def test_no_unencoded_text_io(self):
        files = sorted(list((ROOT / "tools").rglob("*.py")) + list((ROOT / "apps").rglob("*.py")) + list((ROOT / "tests").glob("*.py")))
        self.assertGreater(len(files), 10)  # 목록이 비면 문제도 0건이 된다
        found = []
        for f in files:
            src = f.read_text(encoding="utf-8")
            self.assertFalse(src.startswith("﻿"), f"BOM: {f}")
            found += problems(src, str(f.relative_to(ROOT)))
        self.assertEqual(found, [], "\n" + "\n".join(found))


if __name__ == "__main__":
    sys.exit(unittest.main())
