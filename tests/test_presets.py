"""프리셋 저장소: 저장·덮어쓰기·삭제·이름 규칙·다른 게임 코드 거절·깨진 파일."""

import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from core import presets, share  # noqa: E402
from test_core import Tmp  # noqa: E402
from test_share import mk  # noqa: E402

T1 = time.strptime("2026-11-29 10:00", "%Y-%m-%d %H:%M")
T2 = time.strptime("2026-11-30 09:30", "%Y-%m-%d %H:%M")


def code(*wids, slug="g"):
    return share.encode(slug, [mk(f"m{w}", str(w)) for w in wids])


class PresetsTest(Tmp):
    def test_save_load_overwrite_delete(self):
        self.assertEqual(presets.load("g"), [])
        presets.save("g", "  경제   세트 ", code(1, 2), now=lambda: T1)
        presets.save("g", "바닐라", code(), now=lambda: T1)
        got = presets.load("g")
        self.assertEqual([p.name for p in got], ["경제 세트", "바닐라"])     # 이름 공백은 하나로
        self.assertEqual((got[0].count(), got[0].saved), (2, "2026-11-29 10:00"))
        presets.save("g", "경제 세트", code(1, 2, 3), now=lambda: T2)        # 같은 이름은 덮어쓴다
        p = presets.get("g", "경제 세트")
        self.assertEqual((p.count(), p.saved, len(presets.load("g"))), (3, "2026-11-30 09:30", 2))
        self.assertTrue(presets.delete("g", "바닐라"))
        self.assertFalse(presets.delete("g", "바닐라"))
        self.assertEqual([p.name for p in presets.load("g")], ["경제 세트"])
        self.assertEqual(presets.load("other"), [])                          # 게임마다 따로

    def test_code_is_trimmed_and_checked(self):
        p = presets.save("g", "a", "이거 써 봐 " + code(5) + " 고마워")
        self.assertTrue(p.code.startswith("GMM1-g.") and p.code.endswith(code(5)[-6:]))
        with self.assertRaises(share.ShareError):
            presets.save("g", "b", "아무 글")
        with self.assertRaises(presets.PresetError) as cm:
            presets.save("g", "c", code(1, slug="other"))
        self.assertIn("다른 게임", str(cm.exception))
        for bad in ("", "   ", "가" * 41):
            with self.assertRaises(presets.PresetError):
                presets.save("g", bad, code(1))
        presets.save("g", "가" * 40, code(1))                                # 상한까지는 된다
        self.assertEqual([p.name for p in presets.load("g")], ["a", "가" * 40])

    def test_broken_file_is_kept_before_overwrite(self):
        f = presets.path("g")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("{깨짐", encoding="utf-8")
        self.assertEqual(presets.load("g"), [])                              # 죽지 않고 빈 목록
        presets.save("g", "새것", code(1))
        self.assertEqual(f.with_suffix(".json.broken").read_text(encoding="utf-8"), "{깨짐")   # 말없이 날리지 않는다
        self.assertEqual(json.loads(f.read_text(encoding="utf-8"))["presets"][0]["name"], "새것")
        f.write_text(json.dumps({"presets": [{"name": "x"}]}), encoding="utf-8")   # 칸이 빠진 파일도
        self.assertEqual(presets.load("g"), [])

    def test_count_of_broken_code_is_zero(self):
        self.assertEqual(presets.Preset("x", "GMM1-g.깨짐", "").count(), 0)


if __name__ == "__main__":
    unittest.main()
