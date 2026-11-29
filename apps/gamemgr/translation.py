"""번역 화면의 논리(화면 없음). 창은 이것만 부른다 — 읽기·번역·쓰기는 tools/translate 에 있다.

- statuses(): 모드마다 "번역 필요(영어)" · "새 문구 N개" · "번역됨" · "필요 없음" · "번역 모드".
- Job: 모드 하나 번역. 미리 계산(summary) → run(번역기, 진행, 멈춤) → 번역된 만큼 번역 모드를 쓴다(멈춰도).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import model  # noqa: F401  (tools 경로)
from core import catalog, paths
from translate import engine, glossary, victoria3
from translate.memory import Memory

SUPPORTED = {"victoria3"}
LANG_KO = {"english": "영어", "simp_chinese": "중국어", "german": "독일어", "french": "프랑스어", "russian": "러시아어",
           "polish": "폴란드어", "turkish": "터키어", "spanish": "스페인어", "braz_por": "포르투갈어", "japanese": "일본어"}
NEEDED, PARTIAL, DONE, NONE, SELF, NA, ERROR = "needed", "partial", "done", "none", "self", "n/a", "error"
TRANSLATABLE = {NEEDED, PARTIAL}


@dataclass
class ModTr:
    state: str
    label: str
    todo: int = 0


def loc_dir(game: catalog.Game) -> Path | None:
    """게임의 공식 번역 폴더(용어집 재료). 없으면 None — 용어집 없이도 번역은 된다."""
    t = game.raw.get("localization_dir")
    if not t:
        return None
    ph = paths.placeholders()
    lib = paths.steam_library_of(game.appid)
    if lib is not None:
        ph = {**ph, "steam_common": str(lib / "steamapps" / "common")}
    p = paths.expand(t, ph)
    return p if p.is_dir() else None


def status_of(game: catalog.Game, mod) -> ModTr:
    path = Path(mod.path)
    if path.name.startswith(victoria3.PREFIX):
        return ModTr(SELF, "번역 모드")
    if not path.is_dir():
        return ModTr(NA, "")
    mt = victoria3.read_mod(path, mod.title)
    todo = victoria3.to_translate(mt)
    if not mt.src_lang or not todo:
        return ModTr(NONE, "필요 없음")
    mem = Memory(game.slug, mt.mod_key)
    plan = engine.make_plan(mt.src_lang, todo, mem)
    done = engine.translated(todo, mem)
    if not plan.items:
        # 보낼 것이 없다: 번역한 게 있으면 "번역됨", 문구가 전부 기호뿐이면 "필요 없음"(처음 판은 이것도 "번역됨" 이었다)
        return ModTr(DONE, "번역됨") if done else ModTr(NONE, "필요 없음")
    if done:
        return ModTr(PARTIAL, f"새 문구 {len(plan.items)}개", len(plan.items))
    return ModTr(NEEDED, f"번역 필요({LANG_KO.get(mt.src_lang, mt.src_lang)})", len(plan.items))


def statuses(game: catalog.Game, mods) -> dict[str, ModTr]:
    if game.slug not in SUPPORTED:
        return {}
    out = {}
    for m in mods:
        try:
            out[m.id] = status_of(game, m)
        except Exception as e:   # 모드 하나가 깨져도 목록 전체가 비면 안 된다
            out[m.id] = ModTr(ERROR, f"읽기 실패({type(e).__name__})")
    return out


@dataclass
class JobResult:
    ok: int
    failed: int
    stopped: str | None
    out_dir: Path | None
    total_translated: int


class Job:
    def __init__(self, game: catalog.Game, mod):
        self.game = game
        self.title = mod.title or Path(mod.path).name
        self.mt = victoria3.read_mod(Path(mod.path), mod.title)
        self.todo = victoria3.to_translate(self.mt)
        self.memory = Memory(game.slug, self.mt.mod_key)
        self.plan = engine.make_plan(self.mt.src_lang, self.todo, self.memory, len(self.mt.korean_done))

    def summary(self) -> str:
        p = self.plan
        lang = LANG_KO.get(self.mt.src_lang or "", self.mt.src_lang or "?")
        lines = [f"원문: {lang} · 보낼 문구 {len(p.items)}개 · 약 {p.chars:,}자 · 요청 {p.requests}번"]
        extra = [f"이미 번역함 {p.reused}개" if p.reused else "", f"원본에 한국어 있음 {p.korean_done}개" if p.korean_done else "",
                 f"기호뿐이라 그대로 {p.tokens_only}개" if p.tokens_only else ""]
        if any(extra):
            lines.append(" · ".join(x for x in extra if x))
        return "\n".join(lines)

    def mods_root(self) -> Path:
        if not self.game.local_mod_dirs:
            raise ValueError(f"{self.game.slug} 의 로컬 모드 폴더가 catalog.json 에 없다")
        return self.game.local_mod_dirs[0]

    def run(self, provider, progress=None, stop=None, sleep=None) -> JobResult:
        d = loc_dir(self.game)
        gl = glossary.load_paradox(self.game.slug, d, self.mt.src_lang or "english") if d else {}
        kw = {} if sleep is None else {"sleep": sleep}
        r = engine.run(self.plan, provider, self.memory, gl, progress=progress, stop=stop, **kw)
        done = engine.translated(self.todo, self.memory)
        # 멈춰도 번역된 만큼은 쓴다 — 다음에 이어서 하면 덮어쓴다
        out = victoria3.write_translation_mod(self.mt, done, self.mods_root()) if done else None
        return JobResult(r.ok, r.failed, r.stopped, out, len(done))
