"""모드 공유 코드: 만들기·읽기·계획(없는 모드는 받을 목록, 코드에 없는 모드는 끄기)·실제 쓰기(가짜 DB)."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from core import share  # noqa: E402
from core.adapter import Mod  # noqa: E402
from test_civ6 import Civ6Base, group_rows  # noqa: E402
from test_victoria3 import Vic3Base, playset  # noqa: E402


def mk(i, wid=None, on=True, source="workshop", pos=None):
    return Mod(id=i, title=i, source=source, path=Path("x"), workshop_id=wid, extra={"enabled": on, "position": pos})


def ids(ms):
    return sorted(m.id for m in ms)


class CodeTest(unittest.TestCase):
    def test_round_trip_unordered_and_plan_rules(self):
        sender = [mk("dlc-a", source="official"), mk("dlc-b", on=False, source="official"),
                  mk("w1", "111"), mk("w2", "222"), mk("loc", None, source="local"), mk("off", "999", on=False)]
        code = share.encode("g", sender)
        self.assertTrue(code.startswith("GMM1-g."))
        me = [mk("dlc-a", on=False, source="official"), mk("dlc-b", source="official"), mk("dlc-none", on=None, source="official"),
              mk("w1", "111", on=False), mk("mine", "555"), mk("off", "999"), mk("loc", None, on=False, source="local")]
        p = share.plan(share.decode(code), "g", me)
        self.assertEqual(ids(p.enable), ["dlc-a", "loc", "w1"])
        self.assertEqual(ids(p.disable), ["dlc-b", "mine", "off"])     # 코드에 없는 모드는 끈다(사용자 요청)
        self.assertEqual(p.missing_workshop, ["222"])                   # 없는 모드는 받을 목록으로
        self.assertNotIn("dlc-none", p.active)                          # 미정 공식(없는 DLC)은 켜지 않는다

    def test_code_survives_pasting_noise(self):
        code = share.encode("g", [mk("w1", "111")])
        wrapped = f"이거 넣어 봐\n  {code[:20]}\n{code[20:]}  고마워"
        self.assertEqual(share.decode(wrapped).items, share.decode(code).items)

    def test_whole_item_is_one_number(self):
        # 항목 안 모드가 전부 켜졌으면 번호 하나로 담는다(짧다). 모드마다 "번호/식별자" 로 담으면 길이만 늘어난다
        items = share.decode(share.encode("g", [mk("a", "222"), mk("b", "222"), mk("loc", None, source="local")])).items
        self.assertEqual(items, [share.Item("222", None), share.Item(None, "loc")])

    def test_partial_item_is_encoded_per_mod(self):
        # 창작마당 항목 하나에 모드 둘, 하나만 켜짐 → 번호만 담으면 받는 쪽이 둘 다 켠다
        sender = [mk("a", "222"), mk("b", "222", on=False)]
        me = [mk("a", "222", on=False), mk("b", "222", on=False)]
        p = share.plan(share.decode(share.encode("g", sender)), "g", me)
        self.assertEqual(ids(p.enable), ["a"])
        p2 = share.plan(share.decode(share.encode("g", sender)), "g", [])
        self.assertEqual(p2.missing_workshop, ["222"])                  # 없으면 그 번호를 받는다

    def test_unordered_numbers_are_delta_coded_and_short(self):
        mods = [mk(f"w{i}", str(3000000000 + i * 7919)) for i in range(150)]
        code = share.encode("g", mods)
        self.assertLess(len(code), 1500)
        got = share.plan(share.decode(code), "g", mods)
        self.assertFalse(got.changes())
        self.assertEqual(got.missing_workshop, [])

    def test_order_is_kept_for_ordered_games(self):
        sender = [mk("c", "300", pos=0), mk("a", "100", pos=1), mk("b", "200", pos=2)]
        me = [mk("a", "100", pos=0), mk("b", "200", pos=1), mk("c", "300", pos=2)]
        self.assertEqual(share.plan(share.decode(share.encode("g", sender)), "g", me).active, ["c", "a", "b"])

    def test_errors_are_human(self):
        good = share.encode("g", [mk("w1", "111")])
        for bad, word in [("아무 글", "찾지 못했습니다"), (good[:-6], "깨졌습니다"), ("GMM9-g.abc", "모르는 형식")]:
            with self.assertRaises(share.ShareError) as cm:
                share.decode(bad)
            self.assertIn(word, str(cm.exception))
        with self.assertRaises(share.ShareError) as cm:
            share.plan(share.decode(good), "other", [])
        self.assertIn("다른 게임", str(cm.exception))


class Civ6ApplyTest(Civ6Base):
    def test_apply_writes_through_write_state(self):
        mods = self.ad.list_mods()
        before = group_rows(self.db, 1)
        code = share.encode(self.game.slug, mods)
        self.assertFalse(share.plan(share.decode(code), self.game.slug, mods).changes())
        # 받는 쪽: 코드가 "111 만 켬, 222 의 ffff 끔" 이라고 한다
        sender = [m for m in mods]
        for m in sender:
            if m.id == "ffff-ws2b":
                m.extra["enabled"] = False
        p = share.plan(share.decode(share.encode(self.game.slug, sender)), self.game.slug, self.ad.list_mods())
        self.assertEqual(ids(p.disable), ["ffff-ws2b"])
        self.on = ["CivilizationVI.exe"]
        with self.assertRaises(Exception):                              # 게임이 켜져 있으면 쓰지 않는다
            share.apply(self.ad, self.ad.read_state(), p)
        self.assertEqual(group_rows(self.db, 1), before)
        self.on = []
        share.apply(self.ad, self.ad.read_state(), p)
        after = {m.id: m.extra["enabled"] for m in self.ad.list_mods()}
        self.assertFalse(after["ffff-ws2b"])
        self.assertTrue(after["cccc-ws1"])


class Vic3ApplyTest(Vic3Base):
    def test_apply_keeps_code_order_and_disables_others(self):
        mods = self.ad.list_mods()
        pos = {"m-d": 0, "m-a": 1, "m-c": 2}
        sender = [mk(m.id, m.workshop_id, on=m.id in pos, pos=pos.get(m.id, 9)) for m in mods]
        p = share.plan(share.decode(share.encode(self.game.slug, sender)), self.game.slug, mods)
        share.apply(self.ad, self.ad.read_state(), p)
        self.assertEqual([m for m, e in playset(self.db) if e], ["m-d", "m-a", "m-c"])
        self.assertEqual(self.ad.read_state().active, ["m-d", "m-a", "m-c"])


if __name__ == "__main__":
    unittest.main()
