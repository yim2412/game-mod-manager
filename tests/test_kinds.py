"""모드 종류: 게임별 자동 분류(가짜 모드 파일)·직접 정한 것 저장·gm 명령. 창은 test_app_smoke."""

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gm  # noqa: E402
from adapters import civ6, rimworld, victoria3  # noqa: E402
from core import kinds  # noqa: E402
from core.adapter import GameAdapter, Mod  # noqa: E402
from test_civ6 import Civ6Base  # noqa: E402
from test_core import Tmp  # noqa: E402
from test_safety import Patch  # noqa: E402

ROW = "<Row {}/>"


class Civ6KindTest(Tmp):
    n = 0

    def kind(self, actions="", **files):
        """files: 이름(점은 __) → 내용. 전부 modinfo 의 <File> 로 부른다."""
        Civ6KindTest.n += 1
        d = self.root / f"m{self.n}"
        names = []
        for name, body in files.items():
            name = name.replace("__", ".")
            self.write(d / name, body)
            names.append(f"<File>{name}</File>")
        acts = "".join(f"<{a}>{''.join(names)}</{a}>" for a in (actions.split() or ["UpdateDatabase"]))
        self.write(d / "a.modinfo", f"<Mod id='x'><InGameActions>{acts}</InGameActions></Mod>")
        return civ6.kind_of_modinfo(d / "a.modinfo")

    def test_wonder_xml_attr_child_and_sql(self):
        self.assertEqual(self.kind(a__xml='<GameInfo><Buildings><Row BuildingType="B" IsWonder="true"/></Buildings></GameInfo>'), "불가사의")
        self.assertEqual(self.kind(a__xml="<GameInfo><Buildings>\n<Row><IsWonder>1</IsWonder></Row></Buildings></GameInfo>"), "불가사의")
        self.assertEqual(self.kind(a__sql="INSERT INTO Buildings (BuildingType, IsWonder) VALUES ('B', 1);"), "불가사의")
        self.assertEqual(self.kind(a__sql="insert or replace into 'Buildings' (BuildingType, IsWonder) VALUES ('B', 1);"), "불가사의")

    def test_not_a_wonder(self):
        self.assertEqual(self.kind(a__xml='<GameInfo><Buildings><Row BuildingType="B" IsWonder="false"/></Buildings></GameInfo>'), "건물·특수지구")
        # 불가사의를 '고치기만' 하는 모드, 주석 처리한 줄, modinfo 가 안 부르는 파일은 불가사의 모드가 아니다
        self.assertEqual(self.kind(a__sql="UPDATE Buildings SET Cost=1 WHERE IsWonder=1;"), "규칙 조정")
        self.assertEqual(self.kind(a__sql="-- INSERT INTO Buildings (IsWonder) VALUES (1);\nUPDATE X SET Y=1;"), "규칙 조정")
        self.assertEqual(self.kind(a__xml="<GameInfo><!--<Buildings><Row IsWonder='1'/></Buildings>--></GameInfo>"), "규칙 조정")
        # 다른 문장에 있는 IsWonder 가 옆 문장으로 새지 않는다
        self.assertEqual(self.kind(a__sql="INSERT INTO Buildings (BuildingType) VALUES ('B');\nUPDATE Buildings SET Cost=1 WHERE IsWonder=1;"),
                         "건물·특수지구")

    def test_main_content_wins(self):
        def table(*names):
            return "<GameInfo>" + "".join(f"<{n}><Row A='1'/></{n}>" for n in names) + "</GameInfo>"
        w = "<GameInfo><Buildings><Row IsWonder='1'/></Buildings></GameInfo>"
        self.assertEqual(self.kind("UpdateDatabase AddUserInterfaces", a__xml=w, b__xml=table("Units", "Leaders")), "불가사의")
        self.assertEqual(self.kind(a__xml=table("Civilizations", "Units", "Buildings")), "문명·지도자")
        self.assertEqual(self.kind(a__xml=table("Maps", "Features")), "지도")
        self.assertEqual(self.kind(a__xml="<G><Features><Row NaturalWonder='true'/></Features><Resources><Row A='1'/></Resources></G>"), "자연경관")
        self.assertEqual(self.kind(a__xml=table("Features", "Resources")), "자원·시설")
        self.assertEqual(self.kind(a__xml=table("Units", "Buildings")), "유닛")
        self.assertEqual(self.kind(a__xml=table("Improvements")), "자원·시설")

    def test_signals_add_up_over_files(self):
        """앞 파일에서 본 것을 뒤 파일이 지우지 않는다(파일 차례는 modinfo 마음이다)."""
        plain = "<G><Resources><Row A='1'/></Resources></G>"
        self.assertEqual(self.kind(a__xml="<G><Units><Row A='1'/></Units></G>", b__xml=plain), "유닛")
        self.assertEqual(self.kind(a__xml="<G><Features><Row NaturalWonder='1'/></Features></G>", b__xml=plain), "자연경관")
        self.assertEqual(self.kind(a__xml="<G><Buildings><Row IsWonder='1'/></Buildings></G>", b__xml=plain), "불가사의")

    def test_actions_when_no_new_content(self):
        for acts, want in (("AddUserInterfaces UpdateDatabase AddGameplayScripts", "화면·편의"), ("ReplaceUIScript", "화면·편의"),
                           ("ImportFiles UpdateDatabase", "화면·편의"), ("ImportFiles UpdateDatabase AddGameplayScripts", "규칙 조정"),
                           ("ImportFiles UpdateArt UpdateIcons", "그래픽·소리"), ("UpdateDatabase UpdateIcons", "규칙 조정"),
                           ("AddGameplayScripts", "규칙 조정"), ("UpdateText", "번역"), ("Other", None)):
            self.assertEqual(self.kind(acts, a__lua="x"), want, acts)

    def test_missing_file_is_skipped(self):
        self.write(self.root / "a.modinfo", "<Mod><UpdateDatabase><File>none.xml</File></UpdateDatabase></Mod>")
        self.assertEqual(civ6.kind_of_modinfo(self.root / "a.modinfo"), "규칙 조정")


class Civ6ResolveTest(Civ6Base):
    def test_official_by_path_unreadable_is_other(self):
        got = {k: v.name for k, v in kinds.resolve(self.ad, self.ad.list_mods()).items()}
        self.assertEqual(got["AAAA-DLC"], "확장팩")
        self.assertEqual(got["bbbb-tut"], "시나리오·게임 모드")
        self.assertEqual(got["cccc-ws1"], "기타")             # 파일이 없는 모드 — 하나 때문에 목록이 죽지 않는다
        for p, want in (("../DLC/ScoutCat/ScoutCat.modinfo", "유닛"), ("../DLC/Babylon/Babylon.modinfo", "문명·지도자"),
                        ("../DLC/BarbarianClansMode/B.modinfo", "시나리오·게임 모드")):
            self.assertEqual(self.ad.auto_kind(Mod("x", "x", "official", Path(p))), want)

    def test_manual_wins_and_back_to_auto(self):
        mods = self.ad.list_mods()
        self.assertEqual(kinds.set_kinds(self.ad, {"AAAA-DLC": "지도", "cccc-ws1": "불가사의"}), 2)
        self.assertEqual(kinds.set_kinds(self.ad, {"AAAA-DLC": "지도"}), 0)
        got = kinds.resolve(self.ad, mods)
        self.assertEqual((got["AAAA-DLC"], got["cccc-ws1"]), (kinds.Kind("지도", True), kinds.Kind("불가사의", True)))
        self.assertFalse(got["bbbb-tut"].manual)
        self.assertEqual(kinds.set_kinds(self.ad, {"AAAA-DLC": None}), 1)
        got = kinds.resolve(self.ad, mods)
        self.assertEqual(got["AAAA-DLC"], kinds.Kind("확장팩"))
        self.assertTrue(got["cccc-ws1"].manual)               # 다른 모드의 기록은 남는다

    def test_unknown_kind_refused_and_old_name_ignored(self):
        with self.assertRaises(kinds.KindError) as cm:
            kinds.set_kinds(self.ad, {"AAAA-DLC": "없는종류"})
        self.assertIn("불가사의", str(cm.exception))
        self.assertFalse(kinds.path(self.ad.slug).exists())
        self.write(kinds.path(self.ad.slug), json.dumps({"kinds": {"AAAA-DLC": "옛 이름"}}))
        self.assertEqual(kinds.resolve(self.ad, self.ad.list_mods())["AAAA-DLC"], kinds.Kind("확장팩"))

    def test_broken_file_kept_before_overwrite(self):
        p = kinds.path(self.ad.slug)
        for broken in ("{깨짐", "[]", '{"kinds": 3}'):
            self.write(p, broken)
            self.assertEqual(kinds.load(self.ad.slug), {})
            kinds.set_kinds(self.ad, {"AAAA-DLC": "지도"})
            self.assertEqual(p.with_suffix(".json.broken").read_text(encoding="utf-8"), broken)
            self.assertEqual(kinds.load(self.ad.slug), {"AAAA-DLC": "지도"})

    def test_counts_in_adapter_order(self):
        got = {"a": kinds.Kind("화면·편의"), "b": kinds.Kind("불가사의"), "c": kinds.Kind("화면·편의")}
        self.assertEqual(kinds.counts(self.ad, got), [("불가사의", 1), ("화면·편의", 2)])

    def gm(self, *args):
        out = io.StringIO()
        with Patch(gm, "_game", lambda slug: self.game), contextlib.redirect_stdout(out):
            rc = gm.main([args[0], "test-civ", *args[1:]])
        return rc, out.getvalue()

    def test_gm_commands(self):
        self.assertEqual(self.gm("kind-set", "불가사의", "222")[0], 0)    # 창작마당 항목 하나에 모드 둘
        rc, out = self.gm("kinds")
        self.assertIn("2  불가사의", out)
        self.assertIn("직접 정한 것 2", out)
        rc, out = self.gm("kinds", "불가사의")
        self.assertIn("Two B", out)
        self.assertNotIn("하나", out)
        self.gm("kind-set", "자동", "dddd-ws2")
        self.assertEqual(kinds.load("test-civ"), {"ffff-ws2b": "불가사의"})
        f = self.root / "k.json"
        self.write(f, json.dumps({"111": "유닛", "AAAA-DLC": "지도"}))
        self.assertIn("2개", self.gm("kinds-import", str(f))[1])
        self.assertEqual(kinds.load("test-civ")["cccc-ws1"], "유닛")
        self.assertEqual(self.gm("kind-set", "없는종류", "111")[0], 1)
        for bad in (("kinds", "없는종류"), ("kind-set", "유닛", "99999")):
            with self.assertRaises(SystemExit):
                self.gm(*bad)


class Vic3KindTest(Tmp):
    def kind(self, dirs, title="", tags=None):
        d = self.root / f"v{len(list(self.root.iterdir()))}"
        for x in dirs.split():
            (d / x).mkdir(parents=True)
        d.mkdir(exist_ok=True)
        if tags is not None:
            self.write(d / ".metadata" / "metadata.json", tags if isinstance(tags, str) else json.dumps({"tags": tags}))
        return victoria3.kind_of_folder(d, title)

    def test_tags_first_known_then_folders(self):
        self.assertEqual(self.kind("common/buildings", tags=["1.15", "Balance", "Warfare", "Economy And Buildings"]), "전쟁·외교")
        self.assertEqual(self.kind("common/buildings", tags=["Gameplay"]), "경제·건설")     # 뜻이 넓은 태그는 무시
        self.assertEqual(self.kind("common/buildings", tags="{깨짐"), "경제·건설")
        self.assertEqual(self.kind("Common/buildings", tags="[]"), "경제·건설")

    def test_folders(self):
        for dirs, want in (("localization .git", "번역"), ("gui localization", "화면"), ("map_data common/buildings", "지도·역사"),
                           ("common/strait_definitions", "지도·역사"), ("common/cultures", "인구·문화"),
                           ("common/mobilization_options", "전쟁·외교"), ("common/scripted_buttons common/buildings", "자동화·편의"),
                           ("gui common/production_methods", "경제·건설"), ("common/defines", None), ("", None)):
            self.assertEqual(self.kind(dirs), want, dirs)

    def test_title(self):
        self.assertEqual(self.kind("gui common/defines", "GORA UI"), "화면")
        self.assertEqual(self.kind("common/defines", "Save your CPU"), "성능")
        self.assertIsNone(self.kind("common/defines", "Guild"))


class RimKindTest(Tmp):
    def kind(self, dirs, title="x"):
        d = self.root / f"r{len(list(self.root.iterdir()))}"
        for x in dirs.split():
            (d / x).mkdir(parents=True)
        return rimworld.kind_of_mod(d, title)

    def test_folders(self):
        self.assertEqual(self.kind("About Languages"), "번역")
        self.assertEqual(self.kind("About Textures Sounds"), "그래픽·소리")
        self.assertEqual(self.kind("About 1.6/Textures"), "그래픽·소리")
        self.assertIsNone(self.kind("About Textures 1.6/Assemblies"))          # 판 폴더에 코드가 있으면 그림 모드가 아니다
        self.assertIsNone(self.kind("About Assemblies 1.6/Textures"))          # 바깥에 있어도 마찬가지
        self.assertIsNone(self.kind("About"))

    def test_title_words_in_order(self):
        for title, want in (("Harmony", "기반(라이브러리)"), ("Performance Optimizer", "성능"), ("Melee Animation", "그래픽·소리"),
                            ("RimHUD", "화면·정보"), ("Nice Bill Tab", "화면·정보"), ("Smarter Construction", "자동화·편의"),
                            ("Search and Destroy", "전투"), ("Silent Doors", "건설·물건"), ("Animals Logic", "정착민·생활"),
                            ("Stable", None)):                                 # 낱말 단위로만 맞춘다(Stable 의 tab)
            self.assertEqual(self.kind("Assemblies", title), want, title)

    def test_official(self):
        ad = rimworld.RimWorldAdapter.__new__(rimworld.RimWorldAdapter)
        self.assertEqual(ad.auto_kind(Mod("ludeon.rimworld", "본편", "official", Path("x"))), "본편·DLC")


class AllAdaptersTest(unittest.TestCase):
    def test_every_rule_points_to_a_listed_kind(self):
        """규칙이 KINDS 에 없는 이름을 돌려주면 말없이 기타가 된다."""
        for mod, used in ((civ6, [k for _, k in civ6.OFFICIAL_KINDS]),
                          (victoria3, [*victoria3.TAG_KINDS.values(), *(k for _, k in victoria3.COMMON_KINDS + victoria3.TITLE_KINDS)]),
                          (rimworld, [k for _, k in rimworld.NAME_KINDS])):
            self.assertLessEqual(set(used), set(mod.KINDS), mod.__name__)
        for ad in (GameAdapter, civ6.Civ6Adapter, victoria3.Victoria3Adapter, rimworld.RimWorldAdapter):
            self.assertEqual(ad.KINDS[-1], "기타")
            self.assertEqual(len(set(ad.KINDS)), len(ad.KINDS))


if __name__ == "__main__":
    unittest.main()
