"""공개 저장소라 키가 한 번 들어가면 되돌릴 수 없다(기록에 남는다). 추적 중인 파일에서 진짜 키 모양을 찾는다.

번역 키는 각자 넣고 %APPDATA% 에 암호문으로만 둔다(core.secret) — 저장소에 있을 이유가 없다.
"""

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = {
    "Google API 키": re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    "Anthropic 키": re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    "OpenAI 키": re.compile(r"\bsk-(?!ant-)(?:proj-)?[A-Za-z0-9_\-]{32,}"),   # sk-ant- 는 Anthropic(둘 다 걸렸었다)
}


def tracked() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [ROOT / p for p in out.decode("utf-8").split("\0") if p]


def find(text: str) -> list[str]:
    return [name for name, pat in PATTERNS.items() if pat.search(text)]


class NoSecretsTest(unittest.TestCase):
    def test_detector_catches_real_shapes(self):
        # 검사기가 진짜 모양을 잡는지 먼저 — 못 잡으면 아래 "0건" 은 아무 뜻이 없다
        self.assertEqual(find("key = 'AIza" + "B" * 35 + "'"), ["Google API 키"])
        self.assertEqual(find("sk-ant-" + "a" * 40), ["Anthropic 키"])
        self.assertEqual(find("sk-proj-" + "a" * 40), ["OpenAI 키"])
        self.assertEqual(find("AIzaTEST-secret-key-0123456789 sk-ant-short"), [])   # 테스트용 가짜는 걸리지 않는다

    def test_repo_has_no_keys(self):
        files = tracked()
        self.assertGreater(len(files), 30)
        hits = []
        for f in files:
            if f.suffix.lower() in {".ico", ".png", ".zip"} or not f.is_file():
                continue
            found = find(f.read_text(encoding="utf-8", errors="replace"))
            if found:
                hits.append(f"{f.relative_to(ROOT)}: {', '.join(found)}")
        self.assertEqual(hits, [], "\n".join(hits))


if __name__ == "__main__":
    unittest.main()
