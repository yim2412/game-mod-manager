"""모드 상세: 게임별 자동 읽기(가짜 모드 파일)·써 넣은 설명 저장·gm 명령·상세 칸의 글. 이름은 지어낸 것."""

import contextlib
import io
import json
import os
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import adapters  # noqa: E402
import gm  # noqa: E402
from adapters import civ6_detail as cd  # noqa: E402
from adapters import victoria3_detail as vd  # noqa: E402
from core import catalog, details  # noqa: E402
from core.adapter import Mod  # noqa: E402
from test_civ6 import Civ6Base  # noqa: E402
from test_core import Tmp  # noqa: E402
from test_safety import Patch  # noqa: E402

BUILD = """-- INSERT INTO Buildings (BuildingType) VALUES ('BUILDING_COMMENTED');
INSERT INTO Buildings (BuildingType, Name, Cost, IsWonder) VALUES
 ('BUILDING_BIG', 'LOC_BUILDING_BIG_NAME', 100, 1),   -- 설명; 세미콜론
 ('WON_ODD', "LOC_ODD", 5, 0);
INSERT INTO Buildings (BuildingType, Name, IsWonder)
SELECT 'BUILDING_COPY', 'LOC_BUILDING_COPY_NAME', IsWonder FROM Buildings WHERE BuildingType='BUILDING_BIG_BEN';
INSERT INTO Projects (ProjectType) SELECT 'PROJECT_REMOVE_' || DistrictType FROM Districts;
UPDATE GlobalParameters SET Value=2 WHERE Name='X';
"""
UNITS = """<GameInfo><Units><Row UnitType="UNIT_FOX" Name="LOC_UNIT_FOX_NAME"/><Row><UnitType>UNIT_NO_TEXT</UnitType></Row></Units>
<Features><Row FeatureType="FEATURE_HILL" NaturalWonder="true"/></Features>
<Technologies><Update><Where TechnologyType="TECH_A"/><Set Cost="1"/></Update></Technologies></GameInfo>"""
TEXTS = """INSERT INTO LocalizedText (Tag, Language, Text) VALUES
 ("LOC_BUILDING_BIG_NAME", "en_US", "Big; ""Thing"" x"), ('LOC_BUILDING_BIG_NAME', 'ko_KR', '[ICON_X]큰 것'),
 ('LOC_BUILDING_COPY_NAME', 'en_US', 'It''s a Copy'), ('LOC_ODD', 'en_US', '큰 것'), ('LOC_UNIT_FOX_NAME', 'en_US', 'Fox');
"""
MODINFO = """<?xml version="1.0"?><Mod id="cccc-ws1" version="7"><Dependencies><Mod id="AAAA-DLC" title="확장팩"/></Dependencies>
<InGameActions><UpdateDatabase id="a"><File>a.sql</File><File>b.xml</File></UpdateDatabase><UpdateText id="t"><File>t.sql</File></UpdateText>
<AddUserInterfaces id="u"><File>x.xml</File><File>x.lua</File></AddUserInterfaces>
<ReplaceUIScript id="r"><Properties><LuaContext>CityPanel</LuaContext></Properties></ReplaceUIScript>
<AddGameplayScripts id="g"><File>g.lua</File></AddGameplayScripts></InGameActions></Mod>"""


class Civ6DetailTest(Civ6Base):
    def setUp(self):
        super().setUp()
        self.mi = self.root / "ws" / "content" / "289070" / "111" / "One.modinfo"
        for n, t in (("One.modinfo", MODINFO), ("a.sql", BUILD), ("b.xml", UNITS), ("t.sql", TEXTS)):
            self.write(self.mi.parent / n, t)
        c = sqlite3.connect(self.db)
        c.execute("insert into ModProperties values (3, 'Authors', '누군가, '), (3, 'Description', 'LOC_D'), (4, 'Description', 'LOC_NOPE_X')")
        c.execute("insert into LocalizedText values (3, 'LOC_D', 'en_US', 'Line1[NEWLINE][ICON_BULLET]Line2')")
        c.commit()
        c.close()
        self.m = Mod("cccc-ws1", "One", "workshop", self.mi, "111")

    def test_groups_names_and_notes(self):
        d = self.ad.details(self.m)
        g = {x.label: x.added for x in d.groups}
        self.assertEqual(g["불가사의"], ["큰 것", "It's a Copy"])       # 한국어 먼저 · 베낀 불가사의 · 주석 처리한 줄은 없음
        self.assertNotIn("건물", g)                                    # 불가사의와 같은 이름의 딸린 건물은 한 번만
        self.assertEqual(g["유닛"], ["Fox", "No Text"])                # 이름 글이 없으면 식별자를 다듬어
        self.assertEqual(g["자연경관"], ["Hill"])
        self.assertNotIn("프로젝트", g)                                 # 이어 붙여 만드는 이름은 알 수 없다
        self.assertEqual((d.author, d.version, d.original), ("누군가", "7", "Line1\n• Line2"))
        self.assertEqual(d.needs, [("AAAA-DLC", "확장팩")])
        self.assertIn("게임의 원래 규칙을 고침: 전체 규칙 수치, 기술", d.notes)
        self.assertIn("화면을 1개 추가함", d.notes)
        self.assertIn("게임 화면의 동작을 바꿈: CityPanel", d.notes)
        self.assertIn("게임이 도는 동안 실행되는 스크립트 1개", d.notes)

    def test_same_name_building_shown_when_no_wonder(self):
        self.write(self.mi.parent / "a.sql", BUILD.replace("100, 1)", "100, 0)"))
        g = {x.label: x.added for x in self.ad.details(self.m).groups}
        self.assertEqual(g["건물"], ["큰 것"])

    def test_missing_broken_and_unresolved(self):
        two = Mod("dddd-ws2", "Two", "workshop", self.root / "없음.modinfo", "222")
        self.assertEqual(self.ad.details(two).original, "")            # 못 푼 LOC_ 태그는 보여 주지 않는다
        self.assertEqual(self.ad.details(Mod("없는 id", None, "workshop", self.root / "x")).groups, [])
        self.write(self.mi, "<Mod><깨짐")
        d = self.ad.details(self.m)
        self.assertEqual(d.author, "누군가")
        self.assertIn("깨져", d.notes[0])


class SqlTest(unittest.TestCase):
    def test_tuples(self):
        self.assertEqual(cd._tuples("('a''b', 3, NULL), (\"c;d\", max(1,2), -1); ('뒤')"),
                         [["a'b", "3", "NULL"], ["c;d", "max(1,2)", "-1"]])
        self.assertEqual(cd._tuples("('a' -- ')'\n, 'b' /* , 'x' */)"), [["a", "b"]])
        self.assertEqual(cd._tuples("('안 닫힘"), [])


class Vic3DetailTest(Tmp):
    def setUp(self):
        super().setUp()
        vd._base_keys.cache_clear()
        vd._base_texts.cache_clear()
        self.base = self.root / "game"
        self.write(self.base / "common" / "laws" / "a.txt", "law_old = {\n inner = {\n }\n}\n")
        self.write(self.base / "gui" / "panel.gui", "x")
        self.write(self.base / "localization" / "korean" / "a_l_korean.yml", 'l_korean:\n law_old:0 "옛 법"\n')
        self.p = self.root / "mod"
        self.write(self.p / "common" / "laws" / "z.txt",
                   "REPLACE_OR_CREATE:law_old = {\n}\nlaw_new = # 설명\n{\n\tnested = {\n\t}\n}\nlaw_new2 = {\n}\n")
        self.write(self.p / "common" / "game_rules" / "r.txt", "my_rule = {\n}\n")
        self.write(self.p / "common" / "script_values" / "s.txt", "hidden_value = {\n}\n")
        self.write(self.p / "gui" / "panel.gui", "x")
        self.write(self.p / "gui" / "new.gui", "x")
        self.write(self.p / "localization" / "english" / "m_l_english.yml",
                   'l_english:\n law_new:0 "#bold New#! $law_old$ Law"\n law_new2:0 "New2"\n rule_my_rule:0 "My Rule"\n')
        self.write(self.p / ".metadata" / "metadata.json", json.dumps({
            "version": "1.2", "supported_game_version": "1.15.*", "short_description": "Desc",
            "relationships": [{"rel_type": "dependency", "id": "x.y", "display_name": "Frame"},
                              {"rel_type": "incompatible", "id": "z", "display_name": "Bad"}, "이상한 것"]}))
        self.game = catalog.Game(appid="1", slug="test-vic")
        self.loc = self.base / "localization"
        self._g = Patch(vd.games, "loc_dir", lambda g: self.loc)
        self._g.__enter__()

    def tearDown(self):
        self._g.__exit__()
        super().tearDown()

    def detail(self):
        return vd.detail(self.game, Mod("m", "모드", "workshop", self.p, "1"))

    def test_added_vs_changed_with_names(self):
        d = self.detail()
        g = {x.label: (x.added, x.changed) for x in d.groups}
        self.assertEqual(g["법률"], (["New 옛 법 Law", "New2"], ["옛 법"]))   # 본편에 있으면 '바꿈' · 이름은 한 번 따라간다
        self.assertEqual(g["게임 규칙(새 게임 설정)"], (["My Rule"], []))
        self.assertEqual(len(g), 2)                                        # 내부 부품은 늘어놓지 않는다
        self.assertEqual((d.version, d.game_version, d.original, d.needs), ("1.2", "1.15.*", "Desc", [("x.y", "Frame")]))
        self.assertIn("화면 파일 2개(그중 1개는 게임의 원래 화면을 갈아 끼움)", d.notes)

    def test_no_base_game_says_so(self):
        self.loc = None
        d = self.detail()
        self.assertTrue(any("가르지 못했습니다" in n for n in d.notes))
        self.assertEqual(next(x for x in d.groups if x.label == "법률").changed, [])

    def test_translation_only_and_empty(self):
        self.p = self.root / "tr"
        self.write(self.p / "localization" / "korean" / "m_l_korean.yml", 'l_korean:\n a:0 "가"\n b:0 "나"\n')
        self.assertEqual(self.detail().notes, ["한국어 문구 2개"])
        self.p = self.root / "empty"
        self.write(self.p / ".metadata" / "metadata.json", "깨짐")
        self.assertIn("내용이 비어 있음", self.detail().notes[0])
        self.write(self.p / ".metadata" / "common" / "ship_types" / "a.txt", "x = {\n}\n")
        self.assertIn(".metadata 폴더 안에", self.detail().notes[0])


class StoreTest(Tmp):
    def test_save_merge_broken_and_bad_item(self):
        self.assertEqual(details.load("g"), {})
        details.save("g", {"a": {"text": " 설명 ", "effects": ["하나", " "]}}, {"a": 10})
        details.save("g", {"b": {"text": "둘"}}, {})
        got = details.load("g")
        self.assertEqual((got["a"], got["b"].updated), (details.Info("설명", ("하나",), 10), None))
        before = details.path("g").read_bytes()
        for bad in ({"text": ""}, {"text": "x", "effects": "글"}, "글", {"effects": []}):
            with self.assertRaises(details.InfoError):
                details.save("g", {"c": {"text": "좋음"}, "d": bad}, {})
        self.assertEqual(details.path("g").read_bytes(), before)          # 하나라도 틀리면 아무것도 안 쓴다
        details.path("g").write_text("{깨짐", encoding="utf-8")
        self.assertEqual(details.load("g"), {})
        details.save("g", {"a": {"text": "새로"}}, {})
        self.assertEqual(details.path("g").with_suffix(".json.broken").read_text(encoding="utf-8"), "{깨짐")
        details.path("g").write_text(json.dumps({"mods": {"a": {"text": "좋음"}, "b": 3}}), encoding="utf-8")
        self.assertEqual(list(details.load("g")), ["a"])

    def test_workshop_time_and_stale(self):
        ws = self.root / "workshop"
        self.write(ws / "appworkshop_9.acf", '"AppWorkshop"\n{\n"WorkshopItemsInstalled"\n{\n"100"\n{\n"timeupdated" "50"\n}\n}\n}\n')
        mods = [Mod("a", "A", "workshop", ws / "content" / "9" / "100", "100"), Mod("b", "B", "workshop", ws / "content" / "9" / "200", "200"),
                Mod("c", "C", "local", self.root / "c")]
        self.assertEqual(details.workshop_updated(mods, "9"), {"a": 50})
        self.assertEqual(details.workshop_updated(mods, "8"), {})          # 기록 파일이 없을 때
        i = details.Info("x", (), 40)
        self.assertEqual([details.is_stale(i, t) for t in (50, 40, None)], [True, False, False])
        self.assertFalse(details.is_stale(details.Info("x"), 50))


class CommandTest(Civ6Base):
    def run_gm(self, *args):
        out = io.StringIO()
        with Patch(gm, "_game", lambda s: self.game), contextlib.redirect_stdout(out):
            rc = gm.main(list(args))
        return rc, out.getvalue()

    def test_import_todo_info(self):
        self.assertIn("설명 0/4 · 없음 4", self.run_gm("info-todo", "test-civ")[1])
        f = self.root / "i.json"
        f.write_text(json.dumps({"111": {"text": "하나를 더합니다", "effects": ["효과"]}}), encoding="utf-8")
        self.assertEqual(self.run_gm("info-import", "test-civ", str(f))[0], 0)
        self.assertIn("설명 1/4 · 없음 3", self.run_gm("info-todo", "test-civ")[1])
        out = self.run_gm("info", "test-civ", "111")[1]
        self.assertIn("하나를 더합니다", out)
        self.assertIn("- 효과", out)
        f.write_text(json.dumps({"222": {"text": "둘 중 무엇?"}}), encoding="utf-8")      # 한 항목에 모드가 둘
        with self.assertRaises(SystemExit):
            self.run_gm("info-import", "test-civ", str(f))


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))
try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    import detail_ui
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 없음")
class PaneTest(Tmp):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def show(self, pane, m, **k):
        a = dict(ko="한글 이름", kind="지도", state="켜짐", info=None, stale=False, detail=None, needs=[])
        pane.show_mod(m, **{**a, **k})

    def test_texts(self):
        p = detail_ui.DetailPane()
        self.assertFalse(p.page_btn.isEnabled() or p.folder_btn.isEnabled() or p.original_btn.isEnabled())
        m = Mod("a", "<b>Orig</b>", "workshop", self.root, "5", {"note": "조심"})
        self.show(p, m)
        self.assertEqual(p.original_name.text(), "원본 이름: <b>Orig</b>")
        self.assertEqual({x.textFormat() for x in (p.name, p.original_name, p.meta)}, {Qt.TextFormat.PlainText})
        self.assertIn("읽는 중", p.body.toPlainText())
        self.assertIn("아직 한국어 설명이 없습니다", p.body.toPlainText())
        self.assertIn("조심", p.body.toPlainText())
        d = details.Detail(author="나", original="<img src=x>원문", groups=[
            details.Group("건물", [f"b{i}" for i in range(14)], ["옛것"])], notes=["그림 1개"])
        self.show(p, m, info=details.Info("설명 <i>", ("효과1",)), stale=True, detail=d, needs=["틀"])
        t = p.body.toPlainText()
        for x in ("설명 <i>", "효과1", "업데이트됐습니다", "건물 14개", "b11 외 2개", "건물 1개: 옛것", "그림 1개", "틀"):
            self.assertIn(x, t)
        self.assertNotIn("b12", t)
        self.assertNotIn("원문", t)
        self.assertIn("만든이 나", p.meta.text())
        p.original_btn.setChecked(True)
        self.assertIn("<img src=x>원문", p.body.toPlainText())            # 남이 쓴 글은 글자 그대로
        self.assertTrue(p.page_btn.isEnabled() and p.folder_btn.isEnabled())
        self.show(p, m, error="못 읽음")
        self.assertIn("못 읽음", p.body.toPlainText())
        self.assertNotIn("읽는 중", p.body.toPlainText())

    def test_buttons_open_right_place(self):
        opened = []
        p = detail_ui.DetailPane()
        f = self.root / "m" / "x.modinfo"
        self.write(f, "x")
        with Patch(detail_ui.QDesktopServices, "openUrl", staticmethod(lambda u: opened.append(u.toString()))):
            self.show(p, Mod("a", "A", "workshop", f, "77"))
            p.open_page()
            p.open_folder()
            self.assertIn("77", opened[0])
            self.assertTrue(opened[1].endswith("/m"))
            self.show(p, Mod("o", "O", "official", Path("../../../DLC/x.modinfo")))
            self.assertFalse(p.page_btn.isEnabled() or p.folder_btn.isEnabled())
            p.open_page()
            p.open_folder()
        self.assertEqual(len(opened), 2)


if __name__ == "__main__":
    unittest.main()
