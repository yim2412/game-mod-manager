"""배포에 필요한 고지: 라이선스 원문이 실제로 실리는지, 처음 실행 안내가 한 번만 뜨는지, 버전이 한 곳에서 나오는지."""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))
import notice  # noqa: E402
import version  # noqa: E402
from test_core import Tmp  # noqa: E402


class LicenseTest(unittest.TestCase):
    def test_lgpl_text_is_really_there(self):
        files = notice.license_files()
        by_name = {}
        for name, p in files:
            by_name.setdefault(name, []).append(p)
        for name in ("PySide6", "shiboken6"):
            texts = [p.read_text(encoding="utf-8", errors="replace") for p in by_name.get(name, [])]
            # 이름만 보고 집으면 상용 안내문으로도 통과한다 — 내용으로 본다
            for marker in notice.LGPL_MARKERS:
                self.assertTrue(any(marker in t for t in texts), f"{name}: {marker} 없음")
        self.assertTrue(all(p.is_file() for _, p in files))
        self.assertEqual({n for n, _ in files} >= {"PySide6", "shiboken6"}, True)

    def test_python_license_included_when_present(self):
        names = [n for n, _ in notice.license_files()]
        self.assertEqual("Python" in names, (Path(sys.base_prefix) / "LICENSE.txt").is_file())

    def test_unknown_package_source_is_an_error(self):
        orig = notice.THIRD_PARTY
        notice.THIRD_PARTY = orig + [("새패키지", "MIT", "newpkg")]
        try:
            with self.assertRaises(ValueError):   # 라이선스를 빼먹은 채 조용히 빌드되지 않게
                notice.license_files()
        finally:
            notice.THIRD_PARTY = orig

    def test_repo_license_is_mit(self):
        self.assertTrue((ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License"))

    def test_about_mentions_version_repo_and_every_package(self):
        html = notice.about_html()
        self.assertIn(version.VERSION, html)
        self.assertIn(version.REPO_URL, html)
        for name, _lic, _d in notice.THIRD_PARTY:
            self.assertIn(name, html)

    def test_version_format_and_changelog(self):
        self.assertRegex(version.VERSION, r"^\d+\.\d+\.\d+$")
        cl = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f"## {version.VERSION}", cl)  # 올린 버전의 바뀐 점이 적혀 있어야 한다
        self.assertTrue(re.fullmatch(r"[A-Za-z0-9-]+", version.ASSET_PREFIX))  # GitHub 가 한글 첨부 이름을 지운다


class SeenTest(Tmp):
    def test_seen_once_and_broken_file(self):
        self.assertFalse(notice.seen())
        notice.mark_seen()
        self.assertTrue(notice.seen())
        p = notice._notice_path()
        self.assertEqual(json.loads(p.read_text(encoding="utf-8"))["version"], version.VERSION)
        p.write_text("{깨짐", encoding="utf-8")
        self.assertFalse(notice.seen())  # 깨지면 한 번 더 보여 줄 뿐


if __name__ == "__main__":
    unittest.main()
