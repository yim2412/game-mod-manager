"""가짜 VDF·가짜 모드 폴더로 파서를 잰다. 실제 Steam 폴더를 보지 않는다.

    python -m unittest discover -s tests
"""

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import scan_games  # noqa: E402
import vdf  # noqa: E402

LIBRARYFOLDERS = r'''
"libraryfolders"
{
	"0"
	{
		"path"		"C:\\Program Files (x86)\\Steam"
		"apps" { "294100" "123" }
	}
	// 주석
	"1"
	{
		"path"		"D:\\SteamLibrary"
	}
}
'''


class VdfTest(unittest.TestCase):
    def test_nested_and_escapes(self):
        d = vdf.loads(LIBRARYFOLDERS)["libraryfolders"]
        self.assertEqual(d["0"]["path"], r"C:\Program Files (x86)\Steam")
        self.assertEqual(d["1"]["path"], r"D:\SteamLibrary")
        self.assertEqual(d["0"]["apps"], {"294100": "123"})

    def test_unquoted_tokens(self):
        self.assertEqual(vdf.loads("a b\nc { d e }"), {"a": "b", "c": {"d": "e"}})

    def test_unbalanced_raises(self):
        with self.assertRaises(ValueError):
            vdf.loads('"a" { "b" "c"')
        with self.assertRaises(ValueError):
            vdf.loads('"a" "b" }')


class TitleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def test_rimworld(self):
        self.write("m/About/About.xml", "<ModMetaData><name>Allow Tool</name></ModMetaData>")
        self.assertEqual(scan_games.mod_title(self.root / "m", "rimworld"), "Allow Tool")

    def test_zomboid_nested_b42(self):
        self.write("m/mods/X/42/mod.info", "id=x\nname=Cheat Menu\n")
        self.assertEqual(scan_games.mod_title(self.root / "m", "zomboid"), "Cheat Menu")

    def test_dst_quotes(self):
        self.write("m/modinfo.lua", "-- c\nname = 'Minimap HUD'\nauthor = \"x\"\n")
        self.assertEqual(scan_games.mod_title(self.root / "m", "klei_dst"), "Minimap HUD")

    def test_bom_is_ignored(self):
        p = self.root / "m" / "About" / "About.xml"
        p.parent.mkdir(parents=True)
        p.write_bytes("\ufeff<name>한글 모드</name>".encode("utf-8"))
        self.assertEqual(scan_games.mod_title(self.root / "m", "rimworld"), "한글 모드")

    def test_klei_legacy_zip(self):
        (self.root / "m").mkdir()
        with zipfile.ZipFile(self.root / "m" / "1_legacy.bin", "w") as z:
            z.writestr("sub/modinfo.lua", 'name = "Zipped Mod"')
        self.assertEqual(scan_games.mod_title(self.root / "m", "klei_dst"), "Zipped Mod")

    def test_unknown_is_none(self):
        (self.root / "m").mkdir()
        self.assertIsNone(scan_games.mod_title(self.root / "m", "rimworld"))

    def test_workshop_items_merge_acf_and_disk(self):
        lib = self.root / "lib"
        ws = lib / "steamapps" / "workshop"
        self.write("lib/steamapps/workshop/appworkshop_1.acf",
                   '"AppWorkshop" { "WorkshopItemsInstalled" { "10" { "size" "1048576" "timeupdated" "0" } "20" { "size" "1" } } }')
        self.write("lib/steamapps/workshop/content/1/10/About/About.xml", "<name>Ten</name>")
        (ws / "content" / "1" / "30").mkdir(parents=True)  # 디스크에만 있는 항목
        items = {i["id"]: i for i in scan_games.workshop_items(lib, "1", "rimworld")}
        self.assertEqual(set(items), {"10", "20", "30"})
        self.assertEqual(items["10"]["title"], "Ten")
        self.assertEqual(items["10"]["size_mb"], 1.0)
        self.assertFalse(items["20"]["on_disk"])
        self.assertTrue(items["30"]["on_disk"])


class InventoryTest(unittest.TestCase):
    """가짜 Steam·Epic·카탈로그로 목록 조립을 잰다."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.steam = self.root / "Steam"
        self.lib2 = self.root / "Lib2"
        self._saved = (scan_games.CATALOG, scan_games.EPIC_MANIFESTS, scan_games.steam_path, scan_games.DEV_ROOT)
        scan_games.DEV_ROOT = self.root / "dev"

    def tearDown(self):
        scan_games.CATALOG, scan_games.EPIC_MANIFESTS, scan_games.steam_path, scan_games.DEV_ROOT = self._saved
        self.tmp.cleanup()

    def write(self, p: Path, text: str):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def manifest(self, lib: Path, appid: str, name: str):
        self.write(lib / "steamapps" / f"appmanifest_{appid}.acf",
                   f'"AppState" {{ "appid" "{appid}" "name" "{name}" "installdir" "{name}" "SizeOnDisk" "0" }}')

    def make_steam(self):
        s = str(self.steam).replace("\\", "\\\\")
        l2 = str(self.lib2).replace("\\", "\\\\")
        self.write(self.steam / "steamapps" / "libraryfolders.vdf",
                   f'"libraryfolders" {{ "contentstatsid" "123" "0" {{ "path" "{s}" }} '
                   f'"1" {{ "label" "" }} "2" {{ "path" "{l2}" }} }}')
        self.manifest(self.steam, "294100", "RimWorld")
        self.manifest(self.steam, "228980", "Steamworks Common Redistributables")
        self.manifest(self.lib2, "999", "Other")

    def test_libraries_dedup_and_skip_pathless(self):
        self.make_steam()
        self.assertEqual(scan_games.steam_libraries(self.steam), [self.steam, self.lib2])

    def test_libraries_without_vdf(self):
        self.steam.mkdir()
        self.assertEqual(scan_games.steam_libraries(self.steam), [self.steam])

    def test_games_skip_redistributables(self):
        self.make_steam()
        ids = sorted(g["appid"] for g in scan_games.steam_games(self.steam))
        self.assertEqual(ids, ["294100", "999"])

    def test_epic_missing_and_present(self):
        scan_games.EPIC_MANIFESTS = self.root / "nope"
        self.assertEqual(scan_games.epic_games(), [])
        scan_games.EPIC_MANIFESTS = self.root / "epic"
        self.write(scan_games.EPIC_MANIFESTS / "a.item",
                   '{"AppName": "fm", "DisplayName": "FM", "InstallLocation": "C:\\\\FM"}')
        self.assertEqual(scan_games.epic_games(), [
            {"platform": "epic", "appid": "fm", "name": "FM", "install_dir": "C:\\FM"}])

    def test_local_mods_skips_missing_dir(self):
        d = self.root / "mods"
        self.write(d / "A" / "About" / "About.xml", "<name>A mod</name>")
        self.write(d / "readme.txt", "파일은 모드가 아니다")
        out = scan_games.local_mods([self.root / "nope", d], "rimworld")
        self.assertEqual([(m["folder"], m["title"]) for m in out], [("A", "A mod")])

    def test_scan_attaches_catalog_only_to_known(self):
        self.make_steam()
        self.write(self.steam / "steamapps" / "workshop" / "content" / "294100" / "5" / "About" / "About.xml",
                   "<name>Five</name>")
        scan_games.EPIC_MANIFESTS = self.root / "epic"
        self.write(scan_games.EPIC_MANIFESTS / "a.item", '{"AppName": "294100", "DisplayName": "같은 id"}')
        scan_games.CATALOG = self.root / "catalog.json"
        self.write(scan_games.CATALOG, '{"anticheat_no_mods": {"_설명": "x", "999": "Other"}, '
                   '"games": {"294100": {"slug": "rimworld", "meta": "rimworld", "local_mod_dirs": []}}}')
        scan_games.steam_path = lambda: self.steam
        games = {(g["platform"], g["appid"]): g for g in scan_games.scan()["games"]}
        rim = games[("steam", "294100")]
        self.assertEqual(rim["slug"], "rimworld")
        self.assertEqual([w["title"] for w in rim["workshop"]], ["Five"])
        self.assertFalse(rim["anticheat_no_mods"])
        other = games[("steam", "999")]
        self.assertNotIn("slug", other)
        self.assertTrue(other["anticheat_no_mods"])
        # Epic 항목은 Steam 라이브러리가 없으므로 창작마당을 붙이지 않는다
        epic = games[("epic", "294100")]
        self.assertNotIn("workshop", epic)
        self.assertEqual(epic["local_mods"], [])


if __name__ == "__main__":
    unittest.main()
