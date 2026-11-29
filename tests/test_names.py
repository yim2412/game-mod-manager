"""모드 이름을 한국어로 보기(사용자가 원한 것): 이름 고르기·공식 이름·번역 기억·이름 번역 작업·목록 표시."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))
from core import catalog  # noqa: E402
from translate import names  # noqa: E402
from translate.memory import Memory  # noqa: E402
from translate.providers import FakeProvider  # noqa: E402
from test_core import Tmp  # noqa: E402
from test_safety import Patch  # noqa: E402


def mod(i, title, tag=None):
    extra = {"enabled": True}
    if tag:
        extra["name_tag"] = tag
    return SimpleNamespace(id=i, title=title, path=Path("x"), extra=extra)


class NamesTest(Tmp):
    def setUp(self):
        super().setUp()
        self.game = catalog.Game(appid="1", slug="test-g", raw={})

    def test_entries_rules(self):
        mods = [mod("a", "Better Trade Screen"), mod("b", "이미 한국어 이름"), mod("c", "Gathering Storm", "LOC_EXP2"),
                mod("d", "Workshop Tag Name", "LOC_THEIRS"), mod("e", ""), mod("f", "  ")]
        es = names.entries(mods, {"LOC_EXP2": "확장팩: 몰려드는 폭풍"})
        # 막지 않았다면(처음 판): 태그 이름이면 다 뺐다 → 공식에 없는 창작마당 태그 이름(d)이 영어로 남았다(실측 70개)
        self.assertEqual(sorted(es), ["a", "d"])
        self.assertEqual(es["a"].text, "Better Trade Screen")

    def test_korean_names_official_then_memory_and_stale_on_rename(self):
        m1, m2, m3 = mod("a", "Better Trade Screen"), mod("c", "Gathering Storm", "LOC_EXP2"), mod("z", "Untranslated")
        mem = names.memory(self.game)
        mem.put("a", "Better Trade Screen", "더 나은 교역 화면", "fake", "f")
        mem.save()
        ko = names.korean_names(self.game, [m1, m2, m3], {"LOC_EXP2": "확장팩: 몰려드는 폭풍"})
        self.assertEqual(ko, {"a": "더 나은 교역 화면", "c": "확장팩: 몰려드는 폭풍"})
        renamed = mod("a", "Better Trade Screen 2")                          # 모드가 이름을 바꾸면
        self.assertEqual(names.korean_names(self.game, [renamed], {}), {})   # 옛 번역을 쓰지 않고 다시 번역 대상
        self.assertEqual([it.key for it in names.plan(self.game, [renamed]).items], ["a"])

    def test_plan_keeps_version_tags(self):
        p = names.plan(self.game, [mod("v", "[1.15] Tech & Res")])
        self.assertEqual(p.items[0].toks, ["[1.15]"])
        self.assertEqual(p.items[0].protected, "⟦0⟧ Tech & Res")

    def test_official_tags_only_for_civ6(self):
        self.assertEqual(names.official_tags(self.game), {})
        g = catalog.Game(appid="1", slug="test-civ", raw={"text_format": "civ6", "localization_dir": "{steam_common}/Civ"})
        civ = self.root / "Lib" / "steamapps" / "common" / "Civ"
        self.write(civ / "DLC" / "E" / "Text" / "t.xml",
                   '<GameData><LocalizedText><Replace Tag="LOC_EXP2_TITLE" Language="ko_KR"><Text>확장팩: 몰려드는 폭풍</Text>'
                   '</Replace><Replace Tag="LOC_OTHER_DESCRIPTION" Language="ko_KR"><Text>설명</Text></Replace>'
                   '</LocalizedText></GameData>')
        from core import paths
        with Patch(paths, "steam_library_of", lambda appid, steam=None: self.root / "Lib"):
            self.assertEqual(names.official_tags(g), {"LOC_EXP2_TITLE": "확장팩: 몰려드는 폭풍"})   # 이름 태그만

    def test_names_job(self):
        import translation
        mods = [mod("a", "Better Trade Screen"), mod("b", "이미 한국어")]
        job = translation.NamesJob(self.game, mods)
        self.assertIn("1개", job.summary())
        r = job.run(FakeProvider(lambda s: "한국어 " + s), sleep=lambda s: None)
        self.assertEqual((r.ok, r.out_dir, r.total_translated), (1, None, 1))
        self.assertEqual(names.korean_names(self.game, mods, {}), {"a": "한국어 Better Trade Screen"})
        self.assertEqual(len(translation.NamesJob(self.game, mods).plan.items), 0)   # 두 번째에는 보낼 것이 없다


class Civ6AdapterTagTest(Tmp):
    def test_loc_name_sets_name_tag(self):
        from test_civ6 import make_civ_db
        from adapters import civ6
        db = make_civ_db(self.root / "Mods.sqlite")
        ms = {m.id: m for m in civ6.Civ6Adapter(catalog.Game(appid="1", slug="x", config_files=[db])).list_mods()}
        self.assertEqual(ms["AAAA-DLC"].extra.get("name_tag"), "LOC_EXPANSION1_MOD_TITLE")
        self.assertIsNone(ms["bbbb-tut"].extra.get("name_tag"))          # 그냥 글자 이름


if __name__ == "__main__":
    unittest.main()
