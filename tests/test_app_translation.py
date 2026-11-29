"""번역 화면(3단계): 번역 상태 계산·번역 작업(translation.py)과 설정 창·번역 창(translate_ui.py). 인터넷 없이."""

import json
import os
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))

import translation  # noqa: E402
from core import catalog, paths, secret, settings  # noqa: E402
from translate import config, victoria3  # noqa: E402
from translate.memory import Memory  # noqa: E402
from translate.providers import AuthError, FakeProvider  # noqa: E402
from test_core import Tmp  # noqa: E402
from test_gemini import KEY, FakeNet, ok_reply  # noqa: E402
from test_safety import Patch  # noqa: E402

try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None

BOM = "﻿"


def yml(lang, lines):
    return BOM + f"l_{lang}:\n" + "\n".join(lines) + "\n"


class Base(Tmp):
    def setUp(self):
        super().setUp()
        self._s = Patch(translation, "SUPPORTED", {"test-vic"})
        self._s.__enter__()
        self.mods_root = self.root / "Documents" / "mod"
        self.game = catalog.Game(appid="1", slug="test-vic", local_mod_dirs=[self.mods_root], raw={})

    def tearDown(self):
        self._s.__exit__()
        super().tearDown()

    def mod(self, name, english, korean=None, title=None):
        d = self.root / "ws" / name
        self.write(d / "localization" / "english" / f"{name}_l_english.yml", yml("english", english))
        if korean:
            self.write(d / "localization" / "korean" / f"{name}_l_korean.yml", yml("korean", korean))
        return SimpleNamespace(id=f"id-{name}", title=title or name, path=d)


class StatusTest(Base):
    def test_states(self):
        need = self.mod("need", [' a:0 "Gain gold"', ' b:0 "Lose $X$ prestige"'])
        icons = self.mod("icons", [' a:0 "@icon!"'])                        # 기호뿐 → 필요 없음
        korean = self.mod("ko", [' a:0 "Gold"'], korean=[' a:0 "금"'])       # 원본에 진짜 한국어
        own = SimpleNamespace(id="id-own", title="t", path=self.mods_root / f"{victoria3.PREFIX}123")
        gone = SimpleNamespace(id="id-gone", title="t", path=self.root / "없음")
        st = translation.statuses(self.game, [need, icons, korean, own, gone])
        self.assertEqual({k: (v.state, v.label) for k, v in st.items()}, {
            "id-need": (translation.NEEDED, "번역 필요(영어)"),
            "id-icons": (translation.NONE, "필요 없음"),
            "id-ko": (translation.NONE, "필요 없음"),
            "id-own": (translation.SELF, "번역 모드"),
            "id-gone": (translation.NA, ""),
        })
        self.assertEqual(st["id-need"].todo, 2)

    def test_other_translation_mod_covers(self):
        orig = self.mod("orig", [' a:0 "Gain gold"', ' b:0 "Lose gold"', ' c:0 "Third"'], title="Original")
        orig.extra = {"enabled": True}
        ws_ko = self.root / "ws" / "ko_mod"
        self.write(ws_ko / "localization" / "korean" / "replace" / "x_l_korean.yml",
                   yml("korean", [' a:0 "금 획득"', ' b:0 "금 잃음"']))
        community = SimpleNamespace(id="id-ko", title="원본 한국어 번역 모드", path=ws_ko, extra={"enabled": True})
        off = SimpleNamespace(id="id-off", title="꺼진 번역", path=ws_ko, extra={"enabled": False})
        # 막지 않았다면: 다른 모드가 이미 번역해 주는 a, b 까지 번역 대상이다
        self.assertEqual(translation.status_of(self.game, orig).todo, 3)
        cov = translation.covered_keys(self.game, [orig, community])
        self.assertEqual(cov, {"a": "원본 한국어 번역 모드", "b": "원본 한국어 번역 모드"})
        self.assertEqual(translation.covered_keys(self.game, [orig, off]), {})          # 꺼진 번역 모드는 안 친다
        self.assertEqual(translation.status_of(self.game, orig, cov).todo, 1)            # c 만 남는다
        job = translation.Job(self.game, orig, cov)
        self.assertEqual([it.key for it in job.plan.items], ["c"])
        full = {**cov, "c": "다른 번역"}
        st = translation.status_of(self.game, orig, full)
        self.assertEqual(st.state, translation.COVERED)
        self.assertIn("원본 한국어 번역 모드 외", st.label)

    def test_own_translation_mod_does_not_cover(self):
        orig = self.mod("own", [' a:0 "Gain gold"'])
        orig.extra = {"enabled": True}
        mine = SimpleNamespace(id="mine", title="[한국어] own", path=self.mods_root / f"{victoria3.PREFIX}own", extra={"enabled": True})
        self.write(mine.path / "localization" / "korean" / "replace" / "y_l_korean.yml", yml("korean", [' a:0 "금 획득"']))
        # 우리가 만든 번역 모드까지 세면 원본이 '번역됨' 이 아니라 '번역 모드 있음' 으로 보인다
        self.assertEqual(translation.covered_keys(self.game, [orig, mine]), {})

    def test_partial_and_done(self):
        m = self.mod("p", [' a:0 "Gain gold"', ' b:0 "Lose gold"'])
        mem = Memory("test-vic", "p")
        mem.put("a", "Gain gold", "금 획득", "fake", "f")
        mem.save()
        self.assertEqual(translation.status_of(self.game, m).label, "새 문구 1개")
        mem.put("b", "Lose gold", "금 잃음", "fake", "f")
        mem.save()
        self.assertEqual(translation.status_of(self.game, m).state, translation.DONE)

    def test_unsupported_game_and_broken_mod(self):
        with Patch(translation, "SUPPORTED", set()):
            self.assertEqual(translation.statuses(self.game, [self.mod("x", [' a:0 "A"'])]), {})
        with Patch(translation, "status_of", lambda g, m: (_ for _ in ()).throw(OSError("깨짐"))):
            st = translation.statuses(self.game, [self.mod("y", [' a:0 "A"']), self.mod("z", [' a:0 "B"'])])
        self.assertEqual({v.state for v in st.values()}, {translation.ERROR})   # 하나가 깨져도 나머지는 나온다
        self.assertEqual(len(st), 2)

    def test_loc_dir(self):
        self.assertIsNone(translation.loc_dir(self.game))
        lib = self.root / "Lib"
        (lib / "steamapps" / "common" / "Game" / "loc").mkdir(parents=True)
        g = catalog.Game(appid="1", slug="test-vic", raw={"localization_dir": "{steam_common}/Game/loc"})
        with Patch(paths, "steam_library_of", lambda appid, steam=None: lib):
            self.assertEqual(translation.loc_dir(g), lib / "steamapps" / "common" / "Game" / "loc")
        with Patch(paths, "steam_library_of", lambda appid, steam=None: self.root / "다른곳"):
            self.assertIsNone(translation.loc_dir(g))          # 폴더가 없으면 None(용어집 없이 번역)


class JobTest(Base):
    def test_run_writes_mod_and_summary(self):
        m = self.mod("j", [' a:0 "Gain gold"', ' b:0 "Lose $X$"', ' c:0 "@i!"'], korean=[' a:0 "금 획득"'], title="Job Mod")
        job = translation.Job(self.game, m)
        s = job.summary()
        self.assertIn("영어", s)
        self.assertIn("보낼 문구 1개", s)
        self.assertIn("원본에 한국어 있음 1개", s)
        self.assertIn("기호뿐이라 그대로 1개", s)
        r = job.run(FakeProvider(lambda t: "번역 " + t), sleep=lambda s: None)
        self.assertEqual((r.ok, r.failed, r.stopped, r.total_translated), (1, 0, None, 1))
        self.assertEqual(r.out_dir, self.mods_root / f"{victoria3.PREFIX}j")
        text = next(r.out_dir.rglob("*_l_korean.yml")).read_text(encoding="utf-8-sig")
        self.assertIn('b:0 "번역 Lose $X$"', text)

    def test_stop_still_writes_what_was_done(self):
        m = self.mod("s", [f' k{i}:0 "Line {i}"' for i in range(3)])
        done = []
        with Patch(settings, "TRANSLATE_BATCH_ITEMS", 1):
            job = translation.Job(self.game, m)
            r = job.run(FakeProvider(), progress=lambda *a: done.append(a), stop=lambda: len(done) >= 1, sleep=lambda s: None)
        self.assertEqual((r.ok, r.total_translated), (1, 1))
        self.assertIn("멈춤", r.stopped)
        self.assertTrue(r.out_dir.is_dir())

    def test_nothing_translated_writes_nothing(self):
        r2 = translation.Job(self.game, self.mod("e", [' a:0 "Lose $X$"'])).run(
            FakeProvider(lambda t: "기호 없음"), sleep=lambda s: None)
        self.assertEqual((r2.failed, r2.out_dir), (1, None))   # 기호가 빠진 답뿐이면 번역 모드를 안 만든다
        self.assertFalse((self.mods_root / f"{victoria3.PREFIX}e").exists())

    def test_no_mod_dir_in_catalog(self):
        g = catalog.Game(appid="1", slug="test-vic", raw={})
        job = translation.Job(g, self.mod("x", [' a:0 "Gain gold"']))
        with self.assertRaises(ValueError):
            job.run(FakeProvider(), sleep=lambda s: None)


@unittest.skipIf(QApplication is None, "PySide6 없음")
class DialogTest(Base):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def wait(self, cond, timeout=10):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.app.processEvents()
            if cond():
                return
            time.sleep(0.02)
        self.fail("시간 안에 끝나지 않았다")

    def test_settings_check_and_save(self):
        import translate_ui
        net = FakeNet((200, {"models": [{"name": "models/g-2-flash", "supportedGenerationMethods": ["generateContent"]},
                                        {"name": "models/g-3-flash-lite", "supportedGenerationMethods": ["generateContent"]}]}))
        d = translate_ui.SettingsDialog(transport=net)
        d.save()
        self.assertIn("연결 확인", d.status.text())              # 모델 없이 저장 안 됨
        d.check()
        self.assertIn("키를 먼저", d.status.text())              # 키 없이 연결 안 함
        d.key.setText(KEY)
        d.check()
        self.wait(lambda: d.model.count() == 2)
        self.assertEqual(d.model.currentText(), "g-3-flash-lite")
        self.assertEqual(net.calls[0][2]["x-goog-api-key"], KEY)
        d.save()
        cfg = config.load()
        self.assertEqual((cfg.model, config.key_of(cfg)), ("g-3-flash-lite", KEY))
        self.assertNotIn(KEY.encode(), config._path().read_bytes())

    def test_settings_shows_saved_model_and_waits_on_close(self):
        import threading
        import translate_ui
        config.save(config.set_key(config.Config(model="saved-model"), KEY))
        gate = threading.Event()

        def slow(method, url, headers, body):
            gate.wait(5)
            return 200, {}, b'{"models": []}'

        d = translate_ui.SettingsDialog(transport=slow)
        self.assertEqual(d.model.currentText(), "saved-model")          # 다시 열면 저장한 모델이 보인다
        self.assertIn("저장된 키", d.key.placeholderText())
        d.check()                                                       # 저장된 키로 연결 확인
        self.assertTrue(d.call.isRunning())
        threading.Timer(0.3, gate.set).start()
        d.reject()                                                      # 통신 중에 닫으면 끝날 때까지 기다린다
        self.assertFalse(d.call.isRunning())

    def test_settings_bad_key_message(self):
        import translate_ui
        from test_gemini import err
        d = translate_ui.SettingsDialog(transport=FakeNet(err(403, "denied")))
        d.key.setText(KEY)
        d.check()
        self.wait(lambda: d.check_btn.isEnabled() and "키" in d.status.text() and "중" not in d.status.text())
        self.assertNotIn(KEY, d.status.text())

    def test_translate_dialog_runs_and_reports(self):
        import translate_ui
        job = translation.Job(self.game, self.mod("d", [' a:0 "Gain gold"', ' b:0 "Lose gold"'], title="Dlg"))
        d = translate_ui.TranslateDialog(job, provider_factory=lambda: FakeProvider(), sleep=lambda s: None)
        self.assertIn("보낼 문구 2개", d.summary.text())
        d.start()
        self.wait(lambda: d.result is not None)
        self.assertEqual(d.result.total_translated, 2)
        self.assertIn("번역 모드에 2개", d.status.text())
        self.assertIn("런처", d.status.text())
        self.assertFalse(d.start_btn.isEnabled())                  # 끝까지 했으면 이어서 할 것이 없다

    def test_translate_dialog_without_key_explains(self):
        import translate_ui
        job = translation.Job(self.game, self.mod("k", [' a:0 "Gain gold"']))

        def no_key():
            raise secret.SecretError("번역 키가 없습니다. 설정에서 키를 넣어 주세요")

        d = translate_ui.TranslateDialog(job, provider_factory=no_key)
        d.start()
        self.assertIn("번역 서비스", d.status.text())
        self.assertTrue(d.start_btn.isEnabled())

    def test_translate_dialog_auth_error_and_stop_resume(self):
        import translate_ui

        class Auth(FakeProvider):
            def translate(self, items, lang, gl):
                raise AuthError("Gemini 키가 맞지 않거나 이 키로 쓸 수 없습니다.")

        job = translation.Job(self.game, self.mod("a", [' a:0 "Gain gold"']))
        d = translate_ui.TranslateDialog(job, provider_factory=Auth, sleep=lambda s: None)
        d.start()
        self.wait(lambda: d.start_btn.isEnabled())
        self.assertIn("키가 맞지 않", d.status.text())
        self.assertNotIn("예상하지 못한", d.status.text())          # 번역 오류는 이미 사람 말 — 개발자용 문구로 감싸지 않는다

        with Patch(settings, "TRANSLATE_BATCH_ITEMS", 1):
            job = translation.Job(self.game, self.mod("r", [f' k{i}:0 "Line {i}"' for i in range(3)]))
        d = translate_ui.TranslateDialog(job, provider_factory=lambda: FakeProvider(), sleep=lambda s: None)
        d.stop_flag.set()                                          # 멈춤을 미리 걸어 둔 상태로 시작하면 바로 멈춘다
        d.start_btn.click()
        d.stop_flag.set()
        self.wait(lambda: d.result is not None)
        self.assertIsNotNone(d.result.stopped)
        self.assertEqual(d.start_btn.text(), "이어서")
        self.assertTrue(d.start_btn.isEnabled())

    def test_close_while_running_waits(self):
        import translate_ui
        import threading
        gate = threading.Event()
        entered = threading.Event()

        class Slow(FakeProvider):
            def translate(self, items, lang, gl):
                entered.set()
                gate.wait(5)
                return ["번역 " + s for s in items]

        job = translation.Job(self.game, self.mod("c", [' a:0 "Gain gold"']))
        d = translate_ui.TranslateDialog(job, provider_factory=Slow, sleep=lambda s: None)
        d.start()
        # 묶음을 보내는 중에 닫아야 이 테스트가 재려는 상황이다(그 전에 닫으면 아무것도 안 보내고 멈추는 게 맞다 — 처음엔 그 경쟁으로 가끔 실패했다)
        self.assertTrue(entered.wait(5))
        self.assertTrue(d.running())
        threading.Timer(0.3, gate.set).start()
        d.close()                                                  # 묶음이 끝날 때까지 기다렸다 닫는다
        self.assertFalse(d.running())
        self.assertEqual(Memory("test-vic", "c").done("a", "Gain gold"), "번역 Gain gold")


if __name__ == "__main__":
    unittest.main()
