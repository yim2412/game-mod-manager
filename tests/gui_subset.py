"""창 코드를 쓰는 테스트만, 빠른 것부터, 첫 실패에서 멈춘다. 창 코드 변이 측정용(전체 약 21초 → 약 10초).

    .venv\\Scripts\\python.exe tests\\gui_subset.py        저장소 루트에서
"""
import sys
import unittest

sys.path.insert(0, "tests")
NAMES = ["test_theme", "test_notice", "test_updatecheck", "test_app_main", "test_app_model", "test_order", "test_gameart", "test_details",
         "test_app_translation", "test_release", "test_app_smoke"]
MIN_TESTS = 100   # PySide6 가 없어 건너뛰거나 못 불러오면 초록으로 읽지 않게

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromNames(NAMES)
    r = unittest.TextTestRunner(verbosity=0, failfast=True).run(suite)
    ran = r.testsRun - len(r.skipped)
    sys.exit(0 if r.wasSuccessful() and ran > MIN_TESTS else 1)
