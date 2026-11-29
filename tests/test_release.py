"""릴리스 도구의 검사기 자체를 잰다. 검사기가 관대해지면 개인정보가 섞인 zip 이 "0건"으로 나간다."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import release  # noqa: E402


class ScanTest(unittest.TestCase):
    def test_finds_path_in_every_encoding_and_in_binaries(self):
        needle = str(Path.home())
        with tempfile.TemporaryDirectory() as d:
            for i, enc in enumerate(release.ENCODINGS):
                (Path(d) / f"f{i}.pyc").write_bytes(b"\x00\x01" + needle.encode(enc) + b"\xff")
            (Path(d) / "clean.dll").write_bytes(b"\x00" * 100)
            got = release.scan_tree(Path(d), [needle])
        self.assertEqual(sorted(got), [f"f{i}.pyc" for i in range(len(release.ENCODINGS))])

    def test_self_check_passes_with_real_needles(self):
        self.assertTrue(release.self_check(release.secrets()))

    def test_needles_are_path_shaped_not_bare_username(self):
        # 사용자 이름 한 글자는 CP949 로 2바이트라 Qt DLL 에서 우연히 맞는다 — 경로 모양으로만 찾는다
        ns = release.secrets()
        self.assertNotIn(Path.home().name, ns)
        self.assertIn(str(Path.home()), ns)
        self.assertIn(str(ROOT), ns)

    def test_asset_name_is_ascii(self):
        self.assertTrue(release.ZIP.name.isascii())


class Patch:
    def __init__(self, obj, name, value):
        self.obj, self.name, self.value = obj, name, value

    def __enter__(self):
        self.old = getattr(self.obj, self.name)
        setattr(self.obj, self.name, self.value)

    def __exit__(self, *a):
        setattr(self.obj, self.name, self.old)


class MainGateTest(unittest.TestCase):
    """release.main 의 멈춤 장치. 하나라도 빠지면 개인정보·라이선스가 빠진 zip 이 나간다."""

    def setUp(self):
        import contextlib
        import io
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.dist = root / "dist" / "게임관리"
        lic = self.dist / "_internal" / "licenses"
        (lic / "PySide6").mkdir(parents=True)
        (lic / "PySide6" / "LGPL-3.0.txt").write_text("GNU LESSER GENERAL PUBLIC LICENSE", encoding="utf-8")
        (lic / "PySide6" / "GPL-3.0.txt").write_text("GNU GENERAL PUBLIC LICENSE", encoding="utf-8")
        (lic / "this-app").mkdir()
        (lic / "this-app" / "LICENSE").write_text("MIT", encoding="utf-8")
        (self.dist / "게임관리.exe").write_bytes(b"MZ clean")
        self.zip = root / "dist" / "Asset-v0-win64.zip"
        self.built = []
        self.patches = [Patch(release, "DIST", self.dist), Patch(release, "ZIP", self.zip),
                        Patch(release, "ROOT", root),
                        Patch(release.build_app, "build", lambda: self.built.append("b") or True),
                        Patch(release.build_app, "smoke", lambda: True)]
        (root / "CHANGELOG.md").write_text(f"# 바뀐 점\n\n## {release.VERSION}\n\n- 첫 판\n", encoding="utf-8")
        for p in self.patches:
            p.__enter__()
        self.buf = io.StringIO()
        self._out = contextlib.redirect_stdout(self.buf)
        self._out.__enter__()

    def tearDown(self):
        self._out.__exit__(None, None, None)
        for p in reversed(self.patches):
            p.__exit__()
        self.tmp.cleanup()

    def test_clean_build_makes_zip_with_files_only(self):
        self.assertEqual(release.main([]), 0, self.buf.getvalue())
        self.assertEqual(self.built, ["b"])
        import zipfile
        names = zipfile.ZipFile(self.zip).namelist()
        self.assertTrue(all(not n.endswith("/") for n in names))  # 폴더 항목 없이 파일만
        self.assertIn("게임관리/게임관리.exe", names)
        self.assertIn("gh release create", self.buf.getvalue())
        self.assertIn("첫 판", (self.zip.parent / "release-notes.md").read_text(encoding="utf-8"))

    def test_personal_path_in_build_stops(self):
        (self.dist / "_internal" / "x.pyc").write_bytes(str(Path.home()).encode("utf-8"))
        self.assertEqual(release.main([]), 1)
        self.assertFalse(self.zip.exists())
        self.assertIn("x.pyc", self.buf.getvalue())

    def test_missing_lgpl_text_stops(self):
        (self.dist / "_internal" / "licenses" / "PySide6" / "LGPL-3.0.txt").write_text("Qt commercial notice", encoding="utf-8")
        self.assertEqual(release.main([]), 1)
        self.assertFalse(self.zip.exists())

    def test_broken_scanner_stops(self):
        with Patch(release, "self_check", lambda needles: False):
            self.assertEqual(release.main([]), 1)
        self.assertFalse(self.zip.exists())
        self.assertIn("믿을 수 없다", self.buf.getvalue())

    def test_failed_build_stops_and_skip_build_needs_dist(self):
        with Patch(release.build_app, "build", lambda: False):
            self.assertEqual(release.main([]), 1)
        self.assertFalse(self.zip.exists())
        import shutil
        shutil.rmtree(self.dist)
        self.assertEqual(release.main(["--skip-build"]), 1)
        self.assertEqual(self.built, [])                      # --skip-build 는 빌드하지 않는다
        self.assertIn("dist 가 없다", self.buf.getvalue())


if __name__ == "__main__":
    unittest.main()
