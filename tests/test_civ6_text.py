"""문명 6 번역: 문구 읽기(XML·SQL·modinfo)·기호·번역 모드 쓰기·공식 용어집. 실측 모양을 본뜬 가짜 파일."""

import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))
from translate import civ6, engine, glossary, tokens  # noqa: E402
from translate.memory import Memory  # noqa: E402
from translate.providers import FakeProvider  # noqa: E402
from core import catalog  # noqa: E402
from test_core import Tmp  # noqa: E402

XML_ROWS = """<?xml version="1.0" encoding="utf-8"?>
<GameData>
  <BaseGameText>
    <Row Tag="LOC_A"><Text>Gain [ICON_Gold] Gold</Text></Row>
    <Row Tag="LOC_B" Text="Plain attribute"/>
  </BaseGameText>
  <LocalizedText>
    <Replace Tag="LOC_A" Language="zh_Hans_CN"><Text>金币</Text></Replace>
    <Row><Tag>LOC_C</Tag><Language>en_US</Language><Text>Child form {1_Num}</Text></Row>
    <Replace Tag="LOC_A" Language="ko_KR"><Text>[ICON_Gold] 금 획득</Text></Replace>
  </LocalizedText>
</GameData>"""

SQL = """-- 주석
INSERT INTO LocalizedText (Language, Tag, Text) VALUES ('en_US', 'LOC_S1', 'It''s a test'),
  ('en_US','LOC_S2','Second [NEWLINE] line');
INSERT OR REPLACE INTO LocalizedText (Tag, Language, Text) VALUES ('LOC_S3', 'en_US', 'Order differs');
INSERT INTO Types (Type, Kind) VALUES ('X', 'KIND');
INSERT INTO LocalizedText (Language, Tag, Text) VALUES ('en_US', 'LOC_NULL', NULL);"""


class ParseTest(unittest.TestCase):
    def test_xml_forms(self):
        rows, bad = civ6.parse_xml("﻿" + XML_ROWS)
        self.assertEqual(bad, 0)
        self.assertEqual(rows, [("LOC_A", "en_US", "Gain [ICON_Gold] Gold"), ("LOC_B", "en_US", "Plain attribute"),
                                ("LOC_A", "zh_Hans_CN", "金币"), ("LOC_C", "en_US", "Child form {1_Num}"),
                                ("LOC_A", "ko_KR", "[ICON_Gold] 금 획득")])

    def test_broken_text_files_still_read(self):
        amp = '<GameData><LocalizedText><Row Tag="LOC_X" Language="en_US"><Text>Bee&Bloom Soap</Text></Row></LocalizedText></GameData>'
        # 막지 않았다면: 맨 & 하나로 파일 전체를 못 읽는다
        with self.assertRaises(ET.ParseError):
            ET.fromstring(amp)
        self.assertEqual(civ6.parse_xml(amp), ([("LOC_X", "en_US", "Bee&Bloom Soap")], 0))
        mismatched = ('<GameData><LocalizedText><Row Tag="LOC_Y" Language="en_US"><Text>Ok &amp; fine</Text></Row>'
                      '</BaseGameText></GameData>')
        self.assertEqual(civ6.parse_xml(mismatched), ([("LOC_Y", "en_US", "Ok & fine")], 0))

    def test_broken_non_text_file_is_not_a_failure(self):
        self.assertEqual(civ6.parse_xml('<Context><Container Offset="0,0 "Size="1"/></Context>'), ([], 0))
        self.assertEqual(civ6.parse_xml("<GameData><LocalizedText><<<"), ([], 1))   # 문구 표인데 아무것도 못 읽음

    def test_sql(self):
        self.assertEqual(civ6.parse_sql(SQL), [("LOC_S1", "en_US", "It's a test"), ("LOC_S2", "en_US", "Second [NEWLINE] line"),
                                               ("LOC_S3", "en_US", "Order differs")])


class ModTest(Tmp):
    def make(self):
        d = self.root / "ws" / "777"
        self.write(d / "Text" / "a.xml", XML_ROWS)
        self.write(d / "Text" / "b.sql", SQL)
        self.write(d / "Text" / "other_mod.xml", '<GameData><BaseGameText><Row Tag="LOC_OTHER" Text="Other"/></BaseGameText></GameData>')
        self.write(d / "UI" / "screen.xml", "<Context><broken")
        self.write(d / "First.modinfo", """<?xml version="1.0"?>
<Mod id="11111111-aaaa" version="1"><Properties><Name>First Mod</Name></Properties>
<InGameActions><UpdateText id="t"><File>Text/a.xml</File><File>Text\\b.sql</File></UpdateText>
<ImportFiles id="i"><File>UI/screen.xml</File></ImportFiles></InGameActions>
<Files><File>Text/a.xml</File></Files></Mod>""")
        self.write(d / "Second.modinfo", """<?xml version="1.0"?>
<Mod id="22222222-bbbb" version="1"><Properties><Name>Second</Name></Properties>
<Files><File>Text/other_mod.xml</File></Files></Mod>""")
        return d

    def test_modinfo_reads_only_its_own_files(self):
        d = self.make()
        mid, name, files = civ6.modinfo(d / "First.modinfo")
        self.assertEqual((mid, name), ("11111111-aaaa", "First Mod"))
        self.assertEqual([f.name for f in files], ["a.xml", "b.sql", "screen.xml"])   # 역슬래시 경로도
        mt = civ6.read_mod(d / "First.modinfo")
        self.assertNotIn("LOC_OTHER", mt.entries)                       # 같은 폴더의 다른 모드 문구는 안 읽는다
        self.assertEqual(mt.src_lang, "en_US")
        self.assertEqual(mt.korean_done, {"LOC_A"})
        self.assertEqual(set(civ6.to_translate(mt)), {"LOC_B", "LOC_C", "LOC_S1", "LOC_S2", "LOC_S3"})
        self.assertEqual(mt.skipped_lines, 0)                           # 깨진 화면 파일은 실패로 치지 않는다
        second = civ6.read_mod(d / "Second.modinfo")                    # 액션이 없으면 Files 목록
        self.assertEqual(set(second.entries), {"LOC_OTHER"})

    def test_non_english_source(self):
        d = self.root / "ws" / "zh"
        self.write(d / "t.xml", '<GameData><LocalizedText><Row Tag="L1" Language="zh_Hans_CN" Text="金币"/>'
                                '<Row Tag="L2" Language="zh_Hans_CN" Text="威望"/><Row Tag="L1" Language="de_DE" Text="Gold"/>'
                                '</LocalizedText></GameData>')
        self.write(d / "z.modinfo", '<Mod id="zz"><Files><File>t.xml</File></Files></Mod>')
        mt = civ6.read_mod(d / "z.modinfo")
        self.assertEqual((mt.src_lang, len(mt.entries), mt.title), ("zh_Hans_CN", 2, "z"))

    def test_translate_and_write_mod(self):
        d = self.make()
        mt = civ6.read_mod(d / "First.modinfo")
        todo = civ6.to_translate(mt)
        mem = Memory("test-civ", mt.mod_key)
        plan = engine.make_plan(mt.src_lang, todo, mem, pattern=civ6.TOKENS)
        r = engine.run(plan, FakeProvider(lambda s: "번역 <&> " + s), mem, {}, sleep=lambda s: None)
        self.assertEqual(r.failed, 0)
        out = civ6.write_translation_mod(mt, engine.translated(todo, mem), self.root / "Mods")
        self.assertEqual(out.name, "gamemgr_ko_11111111-aaaa")
        rows, bad = civ6.parse_xml((out / "Text" / "ko_KR.xml").read_text(encoding="utf-8"))
        self.assertEqual(bad, 0)
        got = {t: x for t, lg, x in rows if lg == "ko_KR"}
        self.assertEqual(got["LOC_C"], "번역 <&> Child form {1_Num}")      # 특수 문자는 이스케이프돼 다시 읽힌다
        self.assertEqual(got["LOC_S1"], "번역 <&> It's a test")
        info = ET.parse(next(out.glob("*.modinfo"))).getroot()
        self.assertEqual(info.get("id"), civ6.translation_mod_id("11111111-aaaa"))
        self.assertEqual(civ6.translation_mod_id("11111111-aaaa"), civ6.translation_mod_id("11111111-aaaa"))   # 늘 같은 id
        self.assertEqual(info.find("Properties/Name").text, "[한국어] First Mod")
        self.assertEqual(info.find("Properties/AffectsSavedGames").text, "0")
        self.assertEqual(info.find("InGameActions/UpdateText/Properties/LoadOrder").text, "10000")
        self.assertEqual(info.find("FrontEndActions/UpdateText/File").text, "Text/ko_KR.xml")
        self.assertIsNone(civ6.write_translation_mod(mt, {}, self.root / "Mods2"))


class TokenTest(unittest.TestCase):
    def test_civ6_tokens(self):
        s = "Gain {1_Num : number #} [ICON_Gold] [COLOR_Red]Gold[ENDCOLOR] {LOC_X}[NEWLINE]%s"
        p, toks = tokens.protect(s, tokens.CIV6)
        self.assertEqual(toks, ["{1_Num : number #}", "[ICON_Gold]", "[COLOR_Red]", "[ENDCOLOR]", "{LOC_X}", "[NEWLINE]", "%s"])
        self.assertEqual(tokens.restore(p, toks), s)
        self.assertTrue(tokens.only_tokens("[ICON_Gold] {1_Num}", tokens.CIV6))


class GlossaryTest(Tmp):
    def test_build_civ6(self):
        g = self.root / "Civ"
        self.write(g / "Base" / "Assets" / "Text" / "en_US" / "a.xml",
                   '<GameData><BaseGameText><Row Tag="LOC_AM" Text="Amenities"/><Row Tag="LOC_D" Text="District"/>'
                   '<Row Tag="LOC_LONG" Text="This is a long sentence of text"/><Row Tag="LOC_T" Text="[ICON_Gold] Gold"/>'
                   '</BaseGameText></GameData>')
        self.write(g / "Base" / "Assets" / "Text" / "Vanilla_ko_KR.xml",
                   '<GameData><LocalizedText><Replace Tag="LOC_AM" Language="ko_KR"><Text>쾌적도</Text></Replace>'
                   '<Replace Tag="LOC_LONG" Language="ko_KR"><Text>긴 문장</Text></Replace>'
                   '<Replace Tag="LOC_T" Language="ko_KR"><Text>[ICON_Gold] 금</Text></Replace></LocalizedText></GameData>')
        self.write(g / "DLC" / "X" / "Text" / "x.xml",
                   '<GameData><LocalizedText><Replace Tag="LOC_D" Language="ko_KR"><Text>특수지구</Text></Replace>'
                   '</LocalizedText></GameData>')
        self.assertEqual(glossary.build_civ6(g), {"amenities": "쾌적도", "district": "특수지구"})
        self.assertEqual(glossary.load_civ6("test-civ", g), {"amenities": "쾌적도", "district": "특수지구"})
        self.assertEqual(glossary.load_civ6("test-civ", self.root / "없음"), {})


class StatusTest(Tmp):
    def test_civ6_status_and_self(self):
        import translation
        d = ModTest.make(self)
        game = catalog.Game(appid="289070", slug="civ6", local_mod_dirs=[self.root / "Mods"], raw={})
        first = SimpleNamespace(id="11111111-aaaa", title="First", path=d / "First.modinfo")
        official = SimpleNamespace(id="DLC", title="DLC", path=Path("../../../DLC/X/X.modinfo"))
        own = SimpleNamespace(id="own", title="t", path=self.root / "Mods" / "gamemgr_ko_x" / "gamemgr_ko_x.modinfo")
        st = translation.statuses(game, [first, official, own])
        self.assertEqual((st["11111111-aaaa"].state, st["DLC"].state, st["own"].state),
                         (translation.NEEDED, translation.NA, translation.SELF))
        self.assertEqual(st["11111111-aaaa"].todo, 5)
        r = translation.Job(game, first).run(FakeProvider(), sleep=lambda s: None)
        self.assertEqual(r.out_dir, self.root / "Mods" / "gamemgr_ko_11111111-aaaa")
        self.assertEqual(translation.status_of(game, first).state, translation.DONE)


if __name__ == "__main__":
    unittest.main()
