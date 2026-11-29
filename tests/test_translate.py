"""번역 1단계(빅토리아 3): 문구 읽기·쓰기, 기호 보호, 번역 기억, 용어집, 번역 모드, 진행(가짜 번역기).

모드 파일 모양은 실측(창작마당 44개, 2026-11-29)을 본떴다. 내용은 지어냈다.
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from core import settings  # noqa: E402
from translate import engine, glossary, paradox_yml, tokens, victoria3  # noqa: E402
from translate.memory import FAILED, OK, Memory  # noqa: E402
from translate.providers import AuthError, FakeProvider, ProviderError, QuotaExceeded, parse_reply, build_prompt  # noqa: E402
from test_core import Tmp  # noqa: E402
from test_safety import Patch  # noqa: E402

BOM = "﻿"


def yml(lang, lines):
    return BOM + f"l_{lang}:\n" + "\n".join(lines) + "\n"


class YmlTest(unittest.TestCase):
    def test_parse_real_shapes(self):
        text = yml("english", [' a:0 "Plain"', ' b: "No version"', ' c:1 "He said "hi" ok" # note',
                               ' broken: no quotes', '# comment', '', ' d:0 "x\\"y\\" z"'])
        lang, es, skipped = paradox_yml.parse(text)
        self.assertEqual(lang, "english")             # BOM 이 있어도 헤더를 읽는다
        self.assertEqual([(e.key, e.version, e.text) for e in es],
                         [("a", "0", "Plain"), ("b", "", "No version"), ("c", "1", 'He said "hi" ok'), ("d", "0", 'x\\"y\\" z')])
        self.assertEqual(skipped, 1)

    def test_bom_header_would_be_missed_without_strip(self):
        # 막지 않았다면: BOM 이 붙은 첫 줄은 헤더 정규식에 안 맞는다
        self.assertIsNone(paradox_yml.HEADER_RE.match(BOM + "l_english:"))
        self.assertEqual(paradox_yml.parse(BOM + "l_english:\n a:0 \"x\"\n")[0], "english")

    def test_dump_roundtrip_and_escapes_new_quotes(self):
        es = [paradox_yml.Entry("k", "0", '그는 "안녕" 이라고'), paradox_yml.Entry("j", "", 'a\\"b')]
        out = paradox_yml.dump("korean", es)
        self.assertTrue(out.startswith(BOM + "l_korean:\n"))
        lang, back, sk = paradox_yml.parse(out)
        self.assertEqual((lang, sk), ("korean", 0))
        self.assertEqual([e.text for e in back], ['그는 \\"안녕\\" 이라고', 'a\\"b'])

    def test_file_lang(self):
        self.assertEqual(paradox_yml.file_lang("x_l_simp_chinese.yml"), "simp_chinese")
        self.assertIsNone(paradox_yml.file_lang("readme.yml"))


class TokenTest(unittest.TestCase):
    S = 'Pay #v @money!$COST|D$#! for [Goods.GetName]\\nNext "x"'

    def test_roundtrip_and_reorder(self):
        p, toks = tokens.protect(self.S)
        self.assertEqual(toks, ["#v ", "@money!", "$COST|D$", "#!", "[Goods.GetName]", "\\n"])
        self.assertEqual(tokens.restore(p, toks), self.S)
        self.assertEqual(tokens.restore("⟦4⟧ 에 ⟦0⟧⟦1⟧⟦2⟧⟦3⟧ 지불⟦5⟧다음", toks),
                         "[Goods.GetName] 에 #v @money!$COST|D$#! 지불\\n다음")

    def test_missing_or_extra_marker_is_rejected(self):
        p, toks = tokens.protect(self.S)
        # 막지 않았다면: 빠진 표시는 조용히 사라진다 — $COST|D$ 없이 "지불" 만 남는다
        naive = tokens.MARK_RE.sub(lambda m: toks[int(m.group(1))], "⟦0⟧⟦1⟧⟦3⟧ 지불 ⟦4⟧⟦5⟧")
        self.assertNotIn("$COST|D$", naive)
        for bad in ("⟦0⟧⟦1⟧⟦3⟧ 지불 ⟦4⟧⟦5⟧",            # 빠짐
                    "⟦0⟧⟦1⟧⟦2⟧⟦2⟧⟦3⟧ ⟦4⟧⟦5⟧",          # 겹침
                    "⟦0⟧⟦1⟧⟦2⟧⟦3⟧⟦4⟧⟦5⟧⟦9⟧",           # 없는 번호
                    "⟦0⟧⟦1⟧⟦2⟧⟦3⟧⟦4⟧⟦5⟧ ⟦ 깨짐"):       # 깨진 표시
            with self.assertRaises(tokens.TokenMismatch, msg=bad):
                tokens.restore(bad, toks)

    def test_source_with_marker_chars_refused(self):
        with self.assertRaises(tokens.TokenMismatch):
            tokens.protect("이미 ⟦0⟧ 가 있다")

    def test_only_tokens(self):
        self.assertTrue(tokens.only_tokens("@icon! $X$ [Get]"))
        self.assertTrue(tokens.only_tokens("  "))
        self.assertFalse(tokens.only_tokens("Gain $X$ gold"))
        self.assertFalse(tokens.only_tokens("生产 $X$"))


class MemoryTest(Tmp):
    def test_done_put_fail_and_changed_source(self):
        m = Memory("test-g", "mod1")
        m.put("k", "Hello", "안녕", "fake", "f1")
        m.fail("j", "Bye", "기호 빠짐")
        m.save()
        m2 = Memory("test-g", "mod1")
        self.assertEqual(m2.done("k", "Hello"), "안녕")
        self.assertIsNone(m2.done("k", "Hello!"))       # 원문이 바뀌면 다시 번역
        self.assertIsNone(m2.done("j", "Bye"))          # 실패는 번역으로 치지 않는다
        self.assertEqual(m2.failed(), {"j": "기호 빠짐"})
        self.assertEqual((m2.entries["k"]["status"], m2.entries["j"]["status"]), (OK, FAILED))

    def test_broken_file_is_set_aside(self):
        p = Memory("test-g", "mod2").path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("{깨짐", encoding="utf-8")
        m = Memory("test-g", "mod2")
        self.assertEqual(m.entries, {})
        self.assertTrue(p.with_suffix(".broken.json").exists())


class GlossaryTest(Tmp):
    def loc(self):
        d = self.root / "loc"
        self.write(d / "english" / "a_l_english.yml", yml("english", [
            ' t1:0 "Prestige"', ' t2:0 "Great Britain"', ' t3:0 "and"', ' t4:0 "Britain"', ' t5:0 "Prestige"',
            ' long:0 "This is a whole sentence of text"', ' tok:0 "$X$ gold"', ' p3:0 "Prestige"']))
        self.write(d / "korean" / "a_l_korean.yml", yml("korean", [
            ' t1:0 "위신"', ' t2:0 "대영제국"', ' t3:0 "및"', ' t4:0 "브리튼"', ' t5:0 "위신"',
            ' long:0 "긴 문장"', ' tok:0 "$X$ 금"', ' p3:0 "명성"']))
        self.write(d / "simp_chinese" / "a_l_simp_chinese.yml", yml("simp_chinese", [' t1:0 "威望"', ' t2:0 "大不列颠"']))
        return d

    def test_build_votes_and_filters(self):
        g = glossary.build_paradox(self.loc())
        self.assertEqual(g["prestige"], "위신")          # 2:1 로 많이 쓴 쪽
        self.assertEqual(g["great britain"], "대영제국")
        self.assertNotIn("and", g)                       # 기능어는 잡음이라 뺀다
        self.assertNotIn("this is a whole sentence of text", g)
        self.assertFalse(any("$" in k for k in g))

    def test_pick_longest_first_and_cjk(self):
        g = glossary.build_paradox(self.loc())
        picked = glossary.pick(g, ["Prestige for Great Britain and $X$"])
        self.assertEqual(picked[0], ("great britain", "대영제국"))
        self.assertIn(("britain", "브리튼"), picked)
        zh = glossary.build_paradox(self.loc(), "simp_chinese")
        self.assertEqual(glossary.pick(zh, ["提升威望给大不列颠"], lang="simp_chinese"),
                         [("大不列颠", "대영제국"), ("威望", "위신")])

    def test_cache_and_signature(self):
        d = self.loc()
        g1 = glossary.load_paradox("test-g", d)
        self.assertIn("prestige", g1)
        with Patch(glossary, "build_paradox", lambda *a: (_ for _ in ()).throw(AssertionError("다시 만들었다"))):
            self.assertEqual(glossary.load_paradox("test-g", d), g1)   # 그대로면 캐시
        import os
        f = d / "korean" / "a_l_korean.yml"
        os.utime(f, ns=(f.stat().st_atime_ns, f.stat().st_mtime_ns + 10_000_000_000))
        with Patch(glossary, "build_paradox", lambda *a: {"new": "새"}):
            self.assertEqual(glossary.load_paradox("test-g", d), {"new": "새"})  # 게임이 바뀌면 새로
        self.assertEqual(glossary.load_paradox("test-g", self.root / "없음"), {})


class Vic3ModTest(Tmp):
    def mod(self, name="111", meta=True):
        d = self.root / "ws" / name
        if meta:
            self.write(d / ".metadata" / "metadata.json", json.dumps({"name": "Test Mod", "supported_game_version": "1.13.*"}))
        self.write(d / "localization" / "english" / "m_l_english.yml",
                   yml("english", [' a:0 "Gain gold"', ' b:0 "Lose $X$"', ' c:0 "@icon!"', ' d:0 "Old"']))
        self.write(d / "localization" / "english" / "replace" / "r_l_english.yml", yml("english", [' d:0 "New"']))
        # 이름만 한국어인 파일(내용 영어) + 진짜 한국어 키 하나
        self.write(d / "localization" / "korean" / "m_l_korean.yml", yml("korean", [' a:0 "Gain gold"', ' b:0 "$X$ 잃음"']))
        return d

    def test_read_mod(self):
        mt = victoria3.read_mod(self.mod())
        self.assertEqual((mt.title, mt.src_lang, mt.supported_version), ("Test Mod", "english", "1.13.*"))
        self.assertEqual(mt.entries["d"].text, "New")                 # replace/ 가 덮는다
        self.assertEqual(mt.korean_done, {"b"})                       # 'a' 는 한국어 파일이지만 내용이 영어
        self.assertEqual(set(victoria3.to_translate(mt)), {"a", "c", "d"})

    def test_korean_with_many_tokens_is_still_korean(self):
        text = "[Country.GetNameNoFormatting] #bold $VALUE|+=$#! 금 획득"
        # 막지 않았다면: 기호 속 영문자까지 세면 한글이 30% 에 못 미쳐 이미 한국어인 문구를 다시 번역한다
        import re
        letters = re.findall(r"[^\W\d_]", text)
        self.assertLess(len(re.findall(r"[가-힣]", text)) / len(letters), settings.HANGUL_MIN_RATIO)
        self.assertTrue(victoria3.is_korean(text))
        self.assertFalse(victoria3.is_korean("[GetName] Gain gold"))

    def test_non_english_source(self):
        d = self.root / "ws" / "zh"
        self.write(d / "localization" / "simp_chinese" / "z_l_simp_chinese.yml", yml("simp_chinese", [' a:0 "金币"', ' b:0 "威望"']))
        self.write(d / "localization" / "german" / "z_l_german.yml", yml("german", [' a:0 "Gold"']))
        mt = victoria3.read_mod(d)
        self.assertEqual((mt.src_lang, len(mt.entries), mt.title), ("simp_chinese", 2, "zh"))   # 문구가 많은 쪽

    def test_no_localization(self):
        d = self.root / "ws" / "empty"
        d.mkdir(parents=True)
        mt = victoria3.read_mod(d)
        self.assertIsNone(mt.src_lang)
        self.assertEqual(mt.entries, {})

    def test_write_translation_mod(self):
        mt = victoria3.read_mod(self.mod())
        out = victoria3.write_translation_mod(mt, {"a": "금 획득", "d": "새것"}, self.root / "mods")
        self.assertEqual(out.name, "gamemgr_ko_111")
        meta = json.loads((out / ".metadata" / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual((meta["name"], meta["supported_game_version"]), ("[한국어] Test Mod", "1.13.*"))
        self.assertFalse(meta["game_custom_data"]["multiplayer_synchronized"])
        f = out / "localization" / "korean" / "replace" / "gamemgr_ko_111_l_korean.yml"
        raw = f.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))              # BOM 없으면 게임이 못 읽는다
        lang, es, sk = paradox_yml.parse(raw.decode("utf-8"))
        self.assertEqual((lang, [(e.key, e.text) for e in es], sk), ("korean", [("a", "금 획득"), ("d", "새것")], 0))
        self.assertIsNone(victoria3.write_translation_mod(mt, {}, self.root / "mods2"))
        self.assertFalse((self.root / "mods2").exists())


class ProviderShapeTest(unittest.TestCase):
    def test_parse_reply(self):
        self.assertEqual(parse_reply('```json\n["가", "나"]\n```', 2), ["가", "나"])
        self.assertEqual(parse_reply('Here: ["가"] done', 1), ["가"])
        for bad, n in (('["가"]', 2), ("없음", 1), ('["가", 3]', 2), ("[깨짐", 1)):
            with self.assertRaises(ProviderError):
                parse_reply(bad, n)

    def test_prompt_has_rules_glossary_and_items(self):
        p = build_prompt(["⟦0⟧ gold"], "simp_chinese", [("威望", "위신")])
        self.assertIn("Simplified Chinese", p)
        self.assertIn("威望 => 위신", p)
        self.assertIn('["⟦0⟧ gold"]', p)
        self.assertIn("exactly once", p)


class Entry:
    def __init__(self, text):
        self.text = text


class EngineTest(Tmp):
    def entries(self, n=5):
        return {f"k{i}": Entry(f"Gain $X{i}$ gold number {i}") for i in range(n)}

    def test_plan_skips_memory_and_tokens_only(self):
        m = Memory("test-g", "m")
        es = self.entries(3) | {"icon": Entry("@icon!")}
        m.put("k0", es["k0"].text, "기억", "fake", "f")
        p = engine.make_plan("english", es, m, korean_done=4)
        self.assertEqual(([it.key for it in p.items], p.reused, p.tokens_only, p.korean_done), (["k1", "k2"], 1, 1, 4))
        self.assertEqual(p.requests, 1)

    def test_batches_by_items_and_chars(self):
        m = Memory("test-g", "m")
        with Patch(settings, "TRANSLATE_BATCH_ITEMS", 2):
            self.assertEqual([len(b) for b in engine.make_plan("english", self.entries(5), m).batches], [2, 2, 1])
        with Patch(settings, "TRANSLATE_BATCH_CHARS", 40):
            self.assertTrue(all(len(b) == 1 for b in engine.make_plan("english", self.entries(3), m).batches))

    def test_run_translates_validates_and_resumes(self):
        m = Memory("test-g", "m")
        es = self.entries(4)
        # k2 의 답은 기호를 빠뜨린다 → 그 문구만 실패, 나머지는 쓴다
        fake = FakeProvider(lambda s: s.replace("⟦0⟧", "") if "number 2" in s else "번역 " + s)
        prog = []
        r = engine.run(engine.make_plan("english", es, m), fake, m, {}, progress=lambda *a: prog.append(a), sleep=lambda s: None)
        self.assertEqual((r.ok, r.failed, r.stopped), (3, 1, None))
        self.assertEqual(engine.translated(es, m)["k0"], "번역 Gain $X0$ gold number 0")
        self.assertNotIn("k2", engine.translated(es, m))
        self.assertIn("빠짐", Memory("test-g", "m").failed()["k2"])    # 저장됐다
        self.assertEqual(prog[-1], (1, 1, 3, 1))
        again = engine.make_plan("english", es, Memory("test-g", "m"))
        self.assertEqual([it.key for it in again.items], ["k2"])          # 실패한 것만 다시

    def test_daily_quota_stops_and_next_run_continues(self):
        m = Memory("test-g", "m")
        es = self.entries(4)
        calls = []

        def fn(s):
            calls.append(s)
            if len(calls) > 2:
                raise QuotaExceeded("오늘 한도에 닿았습니다. 내일 이어서 합니다.", daily=True)
            return "번역 " + s

        class P(FakeProvider):
            def translate(self, items, lang, gl):
                return [fn(s) for s in items]

        with Patch(settings, "TRANSLATE_BATCH_ITEMS", 1):
            r = engine.run(engine.make_plan("english", es, m), P(), m, {}, sleep=lambda s: None)
            self.assertEqual((r.ok, r.batches_done), (2, 2))
            self.assertIn("내일", r.stopped)
            rest = engine.make_plan("english", es, Memory("test-g", "m"))
            self.assertEqual(len(rest.items), 2)                          # 한 것은 남았다

    def test_short_quota_waits_and_retries(self):
        m = Memory("test-g", "m")
        n = {"c": 0}
        waits = []

        class P(FakeProvider):
            def translate(self, items, lang, gl):
                n["c"] += 1
                if n["c"] == 1:
                    raise QuotaExceeded("분당 한도", daily=False, retry_after=7)
                return ["번역 " + s for s in items]

        r = engine.run(engine.make_plan("english", self.entries(2), m), P(), m, {}, sleep=waits.append)
        self.assertEqual((r.ok, r.stopped, waits), (2, None, [7]))

    def test_retries_exhausted_stops(self):
        m = Memory("test-g", "m")
        waits = []

        class P(FakeProvider):
            def translate(self, items, lang, gl):
                raise ProviderError("서버 오류 500")

        r = engine.run(engine.make_plan("english", self.entries(2), m), P(), m, {}, sleep=waits.append)
        self.assertIn("서버 오류", r.stopped)
        self.assertEqual(len(waits), settings.TRANSLATE_RETRIES)
        self.assertEqual(r.ok, 0)

    def test_auth_error_raises_after_saving_done_batches(self):
        m = Memory("test-g", "m")
        n = {"c": 0}

        class P(FakeProvider):
            def translate(self, items, lang, gl):
                n["c"] += 1
                if n["c"] == 2:
                    raise AuthError("키가 맞지 않습니다")
                return ["번역 " + s for s in items]

        with Patch(settings, "TRANSLATE_BATCH_ITEMS", 1):
            with self.assertRaises(AuthError):
                engine.run(engine.make_plan("english", self.entries(3), m), P(), m, {}, sleep=lambda s: None)
        self.assertEqual(len(engine.translated(self.entries(3), Memory("test-g", "m"))), 1)

    def test_stop_button(self):
        m = Memory("test-g", "m")
        done = []
        with Patch(settings, "TRANSLATE_BATCH_ITEMS", 1):
            # 첫 묶음이 끝난 뒤 멈춤을 누른다
            r = engine.run(engine.make_plan("english", self.entries(3), m), FakeProvider(), m, {},
                           stop=lambda: len(done) >= 1, progress=lambda *a: done.append(a), sleep=lambda s: None)
        self.assertEqual(r.ok, 1)
        self.assertIn("멈춤", r.stopped)

    def test_glossary_is_sent_per_batch(self):
        m = Memory("test-g", "m")
        fake = FakeProvider()
        engine.run(engine.make_plan("english", {"a": Entry("Raise Prestige now")}, m), fake, m, {"prestige": "위신"},
                   sleep=lambda s: None)
        self.assertEqual(fake.calls[0][1], [("prestige", "위신")])


class ManualTest(Tmp):
    """대화로 번역하기(내보내기 → 번역 → 가져오기). 가져올 때도 engine 과 같은 기호 검사를 지난다."""

    def entries(self):
        return {"x": Entry("Fleet [crew] need exceeds [Concept('sailor','Sailor')] capacity"),
                "y": Entry("[Concept('sailor','Sailor')] capacity meets fleet [crew] need"),
                "z": Entry("Gain gold")}

    def test_export_has_per_item_token_map(self):
        from translate import manual
        es = self.entries()
        plan = engine.make_plan("english", es, Memory("test-g", "m"))
        path, n = manual.export(plan.items, "english", "T", {"fleet": "함대"}, self.root / "todo.json")
        d = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(n, 3)
        # 같은 ⟦0⟧ 이라도 문구마다 다른 기호다 — 표가 없으면 x 와 y 를 같은 뜻으로 옮기게 된다(첫 실전에서 그랬다)
        self.assertEqual(d["items"]["x"]["tokens"]["⟦0⟧"], "[crew]")
        self.assertEqual(d["items"]["y"]["tokens"]["⟦0⟧"], "[Concept('sailor','Sailor')]")
        self.assertEqual(d["items"]["z"], {"text": "Gain gold", "tokens": {}})
        self.assertIn(["fleet", "함대"], d["glossary"])
        self.assertIn("문구마다", d["rules"])
        _p, n2 = manual.export(plan.items, "english", "T", {}, self.root / "t2.json", limit=1, offset=1)
        self.assertEqual((n2, list(json.loads((self.root / "t2.json").read_text(encoding="utf-8"))["items"])), (1, ["y"]))

    def test_import_checks_tokens_and_allows_correction(self):
        from translate import manual
        es = self.entries()
        m = Memory("test-g", "m")
        ok, failed, unknown = manual.import_answers(
            {"x": "함대의 ⟦0⟧ 필요량이 ⟦1⟧ 최대치를 넘음", "y": "⟦0⟧ 최대치", "z": "  ", "없는키": "?"}, es, m)
        self.assertEqual(ok, 1)
        self.assertEqual(sorted(failed), ["y", "z"])                     # y 는 ⟦1⟧ 이 빠졌다 · z 는 빈 번역
        self.assertEqual(unknown, ["없는키"])
        self.assertEqual(engine.translated(es, Memory("test-g", "m"))["x"],
                         "함대의 [crew] 필요량이 [Concept('sailor','Sailor')] 최대치를 넘음")
        # 이미 번역한 키도 다시 넣으면 고쳐진다
        manual.import_answers({"x": "고친 ⟦1⟧ ⟦0⟧"}, es, m)
        self.assertEqual(engine.translated(es, Memory("test-g", "m"))["x"], "고친 [Concept('sailor','Sailor')] [crew]")
        self.assertEqual(Memory("test-g", "m").entries["x"]["provider"], manual.PROVIDER)


if __name__ == "__main__":
    unittest.main()
