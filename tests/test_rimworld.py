"""림월드 어댑터: 가짜 게임 폴더(본편·창작마당·로컬 About.xml)와 진짜와 같은 모양의 ModsConfig.xml(BOM·CRLF·끝 줄바꿈 없음).
ID·이름은 지어낸 것. 진짜 게임 파일은 건드리지 않는다."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import adapters  # noqa: E402
from adapters import rimworld as rw  # noqa: E402
from core import adapter, catalog, running, share  # noqa: E402
from test_core import Tmp  # noqa: E402
from test_safety import Patch  # noqa: E402

BOM = b"\xef\xbb\xbf"


def config_bytes(active, crlf=True, bom=True) -> bytes:
    nl = "\r\n" if crlf else "\n"
    lis = "".join(f"    <li>{a}</li>{nl}" for a in active)
    text = (f'<?xml version="1.0" encoding="utf-8"?>{nl}<ModsConfigData>{nl}  <version>1.6.4871 rev591</version>{nl}'
            f"  <activeMods>{nl}{lis}  </activeMods>{nl}  <knownExpansions />{nl}</ModsConfigData>")
    return (BOM if bom else b"") + text.encode("utf-8")


def about(pkg, name=None, versions=("1.6",), deps=(), after=(), before=(), incompatible=(), deps_v16=()):
    def lis(tag, xs):
        return f"<{tag}>" + "".join(f"<li>{x}</li>" for x in xs) + f"</{tag}>" if xs else ""
    dep = "".join(f"<li><packageId>{d}</packageId></li>" for d in deps)
    dep16 = "".join(f"<li><packageId>{d}</packageId></li>" for d in deps_v16)
    return (f"<?xml version=\"1.0\" encoding=\"utf-8\"?><ModMetaData>" + (f"<name>{name}</name>" if name else "") +
            f"<packageId>{pkg}</packageId>" + lis("supportedVersions", versions) +
            (f"<modDependencies>{dep}</modDependencies>" if dep else "") +
            (f"<modDependenciesByVersion><v1.6>{dep16}</v1.6></modDependenciesByVersion>" if dep16 else "") +
            lis("loadAfter", after) + lis("loadBefore", before) + lis("incompatibleWith", incompatible) + "</ModMetaData>")


class RimBase(Tmp):
    def setUp(self):
        super().setUp()
        game = self.root / "RimWorld"
        self.ws = self.root / "workshop" / "294100"
        self.local = game / "Mods"
        self.cfg = self.root / "Config" / "ModsConfig.xml"
        self.write(game / "Data" / "Core" / "About" / "About.xml", about("Ludeon.RimWorld", versions=()))
        mods = {
            "100": about("brrainz.harmony", "Harmony", before=["Ludeon.RimWorld"]),
            "200": about("UnlimitedHugs.HugsLib", "HugsLib", deps=["brrainz.harmony"], after=["brrainz.harmony"]),
            "300": about("Some.Tool", "도구 모드", deps=["UnlimitedHugs.HugsLib"], after=["UnlimitedHugs.HugsLib"]),
            "400": about("Old.Mod", "옛 모드", versions=("1.4", "1.5")),
            "500": about("Needs.Dlc", "DLC 필요", deps_v16=["ludeon.rimworld.ideology"]),
            "600": about("Fight.A", "싸움 A", incompatible=["fight.b"]),
            "700": about("Fight.B", "싸움 B"),
            "800": about("Dup.Mod", "같은 아이디(창작마당)"),
        }
        for wid, xml in mods.items():
            self.write(self.ws / wid / "About" / "About.xml", xml)
        self.write(self.ws / "900" / "About" / "About.xml", "<ModMetaData><name>깨짐")      # 못 읽는 About
        self.write(self.ws / "901" / "About" / "About.xml", "<ModMetaData><name>아이디 없음</name></ModMetaData>")
        self.write(self.local / "DupLocal" / "About" / "About.xml", about("Dup.Mod", "같은 아이디(로컬)"))
        self.cfg.parent.mkdir(parents=True)
        self.cfg.write_bytes(config_bytes(["ludeon.rimworld"]))
        self.game = catalog.Game(appid="294100", slug="test-rim", exe=["RimWorldWin64.exe"], local_mod_dirs=[self.local],
                                 config_files=[self.cfg.parent], save_dirs=[],
                                 dirs={"state": [self.cfg], "official": [game / "Data"], "workshop": [self.ws]})
        self.ad = rw.RimWorldAdapter(self.game)
        self.on = []
        self._p = Patch(running, "is_running", lambda exes, current=None: [e for e in exes if e in self.on])
        self._p.__enter__()

    def tearDown(self):
        self._p.__exit__()
        super().tearDown()

    def mods(self):
        return {m.id: m for m in self.ad.list_mods()}

    def change(self, enable=(), disable=()):
        cur = self.ad.read_state()
        return self.ad.write_state(self.ad.with_changes(cur, list(enable), list(disable)), "t", expected=cur)


class ReadTest(RimBase):
    def test_list(self):
        ms = self.mods()
        self.assertEqual(ms["ludeon.rimworld"].title, "RimWorld 본편")            # 본편 About 에는 name 이 없다
        self.assertEqual((ms["ludeon.rimworld"].source, ms["ludeon.rimworld"].extra["enabled"]), ("official", True))
        self.assertEqual((ms["brrainz.harmony"].workshop_id, ms["brrainz.harmony"].extra["enabled"]), ("100", False))
        self.assertEqual(ms["dup.mod"].source, "local")
        self.assertEqual((ms["dup.mod_steam"].source, ms["dup.mod_steam"].workshop_id), ("workshop", "800"))  # 게임과 같게
        self.assertNotIn("아이디 없음", [m.title for m in ms.values()])                # packageId 없는 옛 모드·깨진 About 은 뺀다
        self.assertEqual(len(ms), 10)

    def test_notes(self):
        self.cfg.write_bytes(config_bytes(["ludeon.rimworld", "some.tool", "fight.a", "fight.b", "brrainz.harmony"]))
        ms = self.mods()
        self.assertIn("필요한 모드 꺼짐: HugsLib", ms["some.tool"].extra["note"])
        self.assertIn("1.6 미지원", ms["old.mod"].extra["note"])                       # 꺼져 있어도 알린다
        self.assertIn("필요한 모드 없음: ludeon.rimworld.ideology", ms["needs.dlc"].extra["note"])   # 판별 의존도 읽는다
        self.assertIn("충돌: 싸움 B", ms["fight.a"].extra["note"])
        self.assertIn("이 앞에 와야 함: RimWorld 본편", ms["brrainz.harmony"].extra["note"])
        self.assertIsNone(ms["fight.b"].extra["note"])
        self.assertIsNone(ms["ludeon.rimworld"].extra["note"])                         # 본편은 판 표시가 없어도 미지원 아님
        self.cfg.write_bytes(config_bytes(["fight.b"]))
        self.assertIsNone(self.mods()["fight.a"].extra["note"])                        # 꺼진 모드끼리는 충돌을 안 띄운다

    def new_notes(self, enable=(), disable=()):
        cur, mods = self.ad.read_state(), self.ad.list_mods()
        return [(m.id, n) for m, n in self.ad.new_notes(mods, cur, self.ad.with_changes(cur, list(enable), list(disable)))]

    def test_new_notes_before_writing(self):
        self.assertIsNone(self.mods()["some.tool"].extra["note"])      # 저장된 상태만 보면 아무 말이 없다
        self.assertEqual(self.new_notes(["some.tool"]), [("some.tool", "필요한 모드 꺼짐: HugsLib")])
        self.assertEqual(self.new_notes(["some.tool", "unlimitedhugs.hugslib", "brrainz.harmony"]), [])
        self.assertEqual(self.new_notes(["fight.a", "fight.b"]), [("fight.a", "충돌: 싸움 B")])
        # 꺼져 있을 때부터 있던 주의도 켤 때는 다시 알린다
        self.assertEqual(self.new_notes(["old.mod"]), [("old.mod", "1.6 미지원(지원: 1.4, 1.5)")])

    def test_new_notes_when_turning_off_dependency(self):
        self.cfg.write_bytes(config_bytes(["brrainz.harmony", "ludeon.rimworld", "unlimitedhugs.hugslib", "old.mod"]))
        # 켜져 있던 옛 모드의 주의는 새로 생긴 것이 아니라 빠진다
        self.assertEqual(self.new_notes(disable=["brrainz.harmony"]),
                         [("unlimitedhugs.hugslib", "필요한 모드 꺼짐: Harmony")])

    def test_commands_and_view_show_new_notes(self):
        import contextlib
        import io
        import gm
        sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))
        import model
        want = "[주의] 도구 모드: 필요한 모드 꺼짐: HugsLib"
        before = self.cfg.read_bytes()
        with Patch(gm, "_game", lambda slug: self.game), Patch(adapters, "get", lambda g: self.ad):
            view = model.GameView(self.game)
            view.load()
            view.set("some.tool", True)
            self.assertEqual([(m.id, n) for m, n in view.warnings()], [("some.tool", "필요한 모드 꺼짐: HugsLib")])
            sender = self.ad.list_mods()
            for m in sender:
                m.extra["enabled"] = m.id in ("ludeon.rimworld", "some.tool")
            code = share.encode("test-rim", sender)
            view.discard()                                            # 체크와 상관없이 코드 계획으로 계산한다
            self.assertEqual([m.id for m, _ in view.warnings(view.share_plan(code))], ["some.tool"])
            for args in (["enable", "test-rim", "some.tool"], ["share-import", "test-rim", code]):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    gm.main(args)
                self.assertIn(want, buf.getvalue())
        self.assertEqual(self.cfg.read_bytes(), before)

    def test_state_and_missing_config(self):
        st = self.ad.read_state()
        self.assertEqual(st.active, ["ludeon.rimworld"])
        self.assertEqual(st.extra["version"], "1.6")
        self.assertIn("order", st.extra)                                               # 공유 코드가 순서대로 쓰게
        self.cfg.unlink()
        with self.assertRaises(adapter.MissingStateFile):
            self.ad.read_state()
        self.cfg.write_text("<ModsConfigData><activeMods>", encoding="utf-8")
        with self.assertRaises(rw.RimWorldError):
            self.ad.read_state()


class WriteTest(RimBase):
    def test_round_trip_keeps_bytes(self):
        before = self.cfg.read_bytes()
        self.change(enable=["unlimitedhugs.hugslib", "some.tool", "brrainz.harmony"])
        after = self.cfg.read_bytes()
        self.assertTrue(after.startswith(BOM))
        self.assertEqual(after.count(b"\r\n"), after.count(b"\n"))                     # CRLF 그대로
        self.assertFalse(after.endswith(b"\n"))
        self.assertIn(b"<knownExpansions />", after)                                   # 다른 칸은 그대로
        # 켠 순서와 상관없이 About 의 앞뒤를 지킨다: Harmony < 본편, Harmony < HugsLib < 도구
        self.assertEqual(self.ad.read_state().active, ["brrainz.harmony", "ludeon.rimworld", "unlimitedhugs.hugslib", "some.tool"])
        self.change(disable=["unlimitedhugs.hugslib", "some.tool", "brrainz.harmony"])
        self.assertEqual(self.cfg.read_bytes(), before)

    def test_format_variants(self):
        for crlf, bom in ((False, False), (True, False), (False, True)):
            self.cfg.write_bytes(config_bytes(["ludeon.rimworld"], crlf=crlf, bom=bom))
            self.change(enable=["fight.b"])
            b = self.cfg.read_bytes()
            self.assertEqual(b.startswith(BOM), bom)
            self.assertEqual(b"\r\n" in b, crlf)
            self.assertEqual(self.ad.read_state().active, ["ludeon.rimworld", "fight.b"])
        self.cfg.write_bytes(BOM + b'<?xml version="1.0"?>\r\n<ModsConfigData>\r\n  <activeMods />\r\n</ModsConfigData>')
        self.assertEqual(self.ad.read_state().active, [])
        cur = self.ad.read_state()
        self.ad.write_state(adapter.State(["ludeon.rimworld"], dict(cur.extra)), "t", expected=cur)   # 빈 칸에서도 쓴다
        self.assertIn(b"  <activeMods>\r\n    <li>ludeon.rimworld</li>\r\n  </activeMods>", self.cfg.read_bytes())

    def test_guards(self):
        before = self.cfg.read_bytes()
        with self.assertRaises(rw.RimWorldError):
            self.change(disable=["ludeon.rimworld"])                                    # 본편은 못 끈다
        cur = self.ad.read_state()
        with self.assertRaises(rw.RimWorldError):                                      # 다른 길로 와도 막는다
            self.ad.write_state(adapter.State([], dict(cur.extra)), "t", expected=cur)
        with self.assertRaises(rw.RimWorldError):
            self.ad.write_state(adapter.State(["ludeon.rimworld", "nope.mod"], dict(cur.extra)), "t", expected=cur)
        self.on = ["RimWorldWin64.exe"]
        with self.assertRaises(running.GameRunning):
            self.change(enable=["fight.b"])
        self.assertEqual(self.cfg.read_bytes(), before)
        self.on = []
        self.cfg.write_bytes(config_bytes(["ludeon.rimworld"]).replace(b"<activeMods>", b"<activeModz>").replace(b"</activeMods>", b"</activeModz>"))
        cur = self.ad.read_state()
        with self.assertRaises(rw.RimWorldError):                                      # 칸이 없으면 지어내지 않는다
            self.ad.write_state(adapter.State(["ludeon.rimworld", "fight.b"], dict(cur.extra)), "t", expected=cur)

    def test_game_newer_than_config(self):
        """게임이 오른 뒤 첫 실행이면 게임이 목록을 비운다(1.6 → 1.7 실측). 써 봐야 사라지므로 미리 막는다."""
        vt = self.root / "RimWorld" / "Version.txt"
        vt.write_text("1.6.5000 rev1", encoding="utf-8")                                # 같은 1.6 이면 빌드가 달라도 쓴다
        self.change(enable=["fight.b"])
        self.assertIn("fight.b", self.ad.read_state().active)
        self.assertIsNone(self.mods()["ludeon.rimworld"].extra["note"])

        vt.write_text("1.7.5041 rev1065", encoding="utf-8")
        before = self.cfg.read_bytes()
        with self.assertRaisesRegex(rw.RimWorldError, "1.7.*1.6"):
            self.change(disable=["fight.b"])
        self.assertEqual(self.cfg.read_bytes(), before)
        ms = self.mods()
        self.assertIn("목록을 비웁니다", ms["ludeon.rimworld"].extra["note"])
        self.assertIn("1.7 미지원", ms["fight.b"].extra["note"])                        # 지원 여부는 게임 쪽 판으로 본다
        self.on = ["RimWorldWin64.exe"]
        with self.assertRaises(running.GameRunning):                                    # 켜져 있으면 그 까닭이 먼저
            self.change(disable=["fight.b"])
        self.on = []

        self.cfg.write_bytes(before.replace(b"<version>1.6", b"<version>1.7"))          # 게임을 한 번 켜서 판이 맞으면 쓴다
        self.change(disable=["fight.b"])
        self.assertNotIn("fight.b", self.ad.read_state().active)
        vt.write_text("???", encoding="utf-8")                                          # 못 읽는 판이면 막지 않는다
        self.assertIsNone(self.ad.outdated())

    def test_catalog_exe_covers_both_engines(self):
        """1.7 부터 RimWorld.exe 다. 옛 이름만 있어 켜진 게임을 못 알아봤다(실측)."""
        exe = {e.lower() for e in catalog.game("rimworld").exe}
        self.assertLessEqual({"rimworld.exe", "rimworldwin64.exe"}, exe)

    def test_load_after_by_version(self):
        self.write(self.ws / "960" / "About" / "About.xml",
                   '<ModMetaData><name>판별 순서</name><packageId>By.Version</packageId><supportedVersions><li>1.6</li>'
                   '</supportedVersions><loadAfterByVersion><v1.6><li>fight.b</li></v1.6><v1.5><li>fight.a</li></v1.5>'
                   '</loadAfterByVersion></ModMetaData>')
        self.change(enable=["by.version"])
        self.change(enable=["fight.b"])
        self.assertEqual(self.ad.read_state().active, ["ludeon.rimworld", "fight.b", "by.version"])   # 1.6 규칙만 따른다

    def test_xml_escape(self):
        self.write(self.ws / "950" / "About" / "About.xml", about("A&amp;B.Mod", "앰퍼샌드"))
        self.change(enable=["a&b.mod"])
        self.assertIn(b"<li>a&amp;b.mod</li>", self.cfg.read_bytes())
        self.assertIn("a&b.mod", self.ad.read_state().active)

    def test_share_code_keeps_sender_order(self):
        sender = [m for m in self.ad.list_mods()]
        order = {"brrainz.harmony": 0, "ludeon.rimworld": 1, "fight.b": 2}
        for m in sender:
            m.extra["enabled"] = m.id in order
            m.extra["position"] = order.get(m.id)
        p = share.plan(share.decode(share.encode(self.game.slug, sender)), self.game.slug, self.ad.list_mods())
        share.apply(self.ad, self.ad.read_state(), p)
        self.assertEqual(self.ad.read_state().active, ["brrainz.harmony", "ludeon.rimworld", "fight.b"])


class SortTest(unittest.TestCase):
    def test_stable_and_rules(self):
        rules = {"b": (["a"], []), "c": ([], ["a"])}
        self.assertEqual(rw.sort_load_order(["a", "b", "c"], rules), ["c", "a", "b"])
        self.assertEqual(rw.sort_load_order(["x", "y", "z"], {}), ["x", "y", "z"])     # 규칙 없으면 그대로
        self.assertEqual(rw.sort_load_order(["a", "b"], {"a": (["zzz"], [])}), ["a", "b"])   # 꺼진 모드 규칙은 무시

    def test_waits_for_all_predecessors(self):
        # c 는 a 와 b 둘 다 뒤에 와야 한다 — 하나만 지나고 c 를 놓으면 b 보다 앞에 온다
        rules = {"c": (["a", "b"], [])}
        self.assertEqual(rw.sort_load_order(["c", "a", "b"], rules), ["a", "b", "c"])

    def test_cycle_keeps_everyone(self):
        rules = {"a": (["b"], []), "b": (["a"], []), "c": ([], [])}
        out = rw.sort_load_order(["a", "b", "c"], rules)
        self.assertEqual(sorted(out), ["a", "b", "c"])                                  # 멈추거나 빼지 않는다
        self.assertEqual(out[0], "c")


class RegistryTest(unittest.TestCase):
    def test_registered_and_catalog_dirs(self):
        self.assertIs(adapters.REGISTRY["rimworld"], rw.RimWorldAdapter)
        cat = {"games": {"1": {"slug": "x", "dirs": {"a": ["{steam_workshop}/m", "{documents}/b"]}}}}
        g = catalog.game("x", cat, ph={"documents": "D:/docs", "steam_common": "S"})
        self.assertEqual(g.dirs["a"], [Path("D:/docs/b")])                             # 못 펼치는 경로는 건너뛴다
        g = catalog.game("x", cat, ph={"documents": "D:/docs", "steam_workshop": "W"})
        self.assertEqual(g.dirs["a"], [Path("W/m"), Path("D:/docs/b")])


if __name__ == "__main__":
    unittest.main()
