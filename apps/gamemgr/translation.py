"""번역 화면의 논리(화면 없음). 창은 이것만 부른다 — 읽기·번역·쓰기는 tools/translate 에 있다.

- statuses(): 모드마다 "번역 필요(영어)" · "새 문구 N개" · "번역됨" · "필요 없음" · "번역 모드".
- Job: 모드 하나 번역. 미리 계산(summary) → run(번역기, 진행, 멈춤) → 번역된 만큼 번역 모드를 쓴다(멈춰도).
- 게임마다 다른 것은 translate.games 표 한 곳(명령 gm.py tr-* 도 같은 표).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import model  # noqa: F401  (tools 경로)
from core import catalog
from translate import engine, games
from translate.games import GAMES, GameText, loc_dir  # noqa: F401  (예전 이름으로 부르는 곳을 위해)
from translate.memory import Memory

SUPPORTED = set(GAMES)
LANG_KO = {"english": "영어", "simp_chinese": "중국어", "german": "독일어", "french": "프랑스어", "russian": "러시아어",
           "polish": "폴란드어", "turkish": "터키어", "spanish": "스페인어", "braz_por": "포르투갈어", "japanese": "일본어",
           "en_US": "영어", "zh_Hans_CN": "중국어", "zh_Hant_HK": "중국어(번체)", "ja_JP": "일본어", "de_DE": "독일어",
           "fr_FR": "프랑스어", "ru_RU": "러시아어", "es_ES": "스페인어", "it_IT": "이탈리아어", "pl_PL": "폴란드어",
           "pt_BR": "포르투갈어"}
NEEDED, PARTIAL, DONE, NONE, SELF, NA, ERROR = "needed", "partial", "done", "none", "self", "n/a", "error"
COVERED = "covered"   # 켜져 있는 다른 모드(창작마당 한국어 번역 모드)가 이미 번역해 준다
TRANSLATABLE = {NEEDED, PARTIAL}


@dataclass
class ModTr:
    state: str
    label: str
    todo: int = 0


def _is_own(gt, path: Path) -> bool:
    return any(part.startswith(gt.module.PREFIX) for part in path.parts[-2:])


def covered_keys(game: catalog.Game, mods) -> dict[str, str]:
    """켜져 있는 모드가 진짜 한국어로 주는 키 → 그 모드 이름.

    실측(2026-11-29): 사용자는 창작마당 한국어 번역 모드('… 한국어 번역 모드')를 이미 켜 두고 있었고, 프로그램은 그 원본을
    '번역 필요' 로 봤다 — 두 번 번역할 뻔했다. 우리가 만든 번역 모드는 빼야 원본이 '번역됨' 으로 보인다.
    """
    gt = games.for_game(game)
    out: dict[str, str] = {}
    for m in mods:
        path = Path(m.path)
        if (getattr(m, "extra", None) or {}).get("enabled") is not True or _is_own(gt, path) or not gt.is_mod_path(path):
            continue
        try:
            for k in gt.module.korean_keys(path):
                out.setdefault(k, m.title or path.name)
        except Exception:   # 모드 하나가 깨져도 나머지는 센다
            continue
    return out


def _todo(gt, mt, covered: dict[str, str] | None) -> dict:
    todo = gt.module.to_translate(mt)
    return {k: e for k, e in todo.items() if k not in covered} if covered else todo


def status_of(game: catalog.Game, mod, covered: dict[str, str] | None = None) -> ModTr:
    gt = games.for_game(game)
    path = Path(mod.path)
    if _is_own(gt, path):
        return ModTr(SELF, "번역 모드")
    if not gt.is_mod_path(path):
        return ModTr(NA, "")
    mt = gt.module.read_mod(path, mod.title)
    whole = gt.module.to_translate(mt)
    todo = _todo(gt, mt, covered)
    if mt.src_lang and whole and not todo:
        by = Counter(covered[k] for k in whole).most_common()   # 가장 많이 번역해 주는 모드 이름을 보인다
        return ModTr(COVERED, f"번역 모드 있음({by[0][0]}{' 외' if len(by) > 1 else ''})")
    if not mt.src_lang or not todo:
        return ModTr(NONE, "필요 없음")
    mem = Memory(game.slug, mt.mod_key)
    plan = engine.make_plan(mt.src_lang, todo, mem, pattern=gt.pattern)
    done = engine.translated(todo, mem)
    if not plan.items:
        # 보낼 것이 없다: 번역한 게 있으면 "번역됨", 문구가 전부 기호뿐이면 "필요 없음"(처음 판은 이것도 "번역됨" 이었다)
        return ModTr(DONE, "번역됨") if done else ModTr(NONE, "필요 없음")
    if done:
        return ModTr(PARTIAL, f"새 문구 {len(plan.items)}개", len(plan.items))
    return ModTr(NEEDED, f"번역 필요({LANG_KO.get(mt.src_lang, mt.src_lang)})", len(plan.items))


def statuses(game: catalog.Game, mods, covered: dict[str, str] | None = None) -> dict[str, ModTr]:
    if game.slug not in SUPPORTED:
        return {}
    covered = covered_keys(game, mods) if covered is None else covered
    out = {}
    for m in mods:
        try:
            out[m.id] = status_of(game, m, covered)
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


class NamesJob:
    """목록에 보일 모드 이름을 한국어로(사용자가 원한 것). Job 과 같은 모양이라 같은 번역 창을 쓴다."""

    names = True

    def __init__(self, game: catalog.Game, mods):
        from translate import names as tn
        self._tn = tn
        self.game, self.mods = game, list(mods)
        self.title = "모드 이름"
        self.plan = tn.plan(game, self.mods)

    def summary(self) -> str:
        p = self.plan
        return f"번역할 모드 이름 {len(p.items)}개 · 요청 {p.requests}번 (이미 한국어이거나 번역해 둔 이름은 빼고)"

    def run(self, provider, progress=None, stop=None, sleep=None) -> JobResult:
        gl = games.glossary_for(self.game, "en_US" if self.game.slug == "civ6" else "english")
        kw = {} if sleep is None else {"sleep": sleep}
        r = engine.run(self.plan, provider, self._tn.memory(self.game), gl, progress=progress, stop=stop, **kw)
        return JobResult(r.ok, r.failed, r.stopped, None, len(self._tn.korean_names(self.game, self.mods)))


class Job:
    def __init__(self, game: catalog.Game, mod, covered: dict[str, str] | None = None):
        self.game = game
        self.gt = games.for_game(game)
        self.title = mod.title or Path(mod.path).name
        self.mt = self.gt.module.read_mod(Path(mod.path), mod.title)
        self.todo = _todo(self.gt, self.mt, covered)   # 다른 번역 모드가 주는 키는 빼고
        self.memory = Memory(game.slug, self.mt.mod_key)
        self.plan = engine.make_plan(self.mt.src_lang, self.todo, self.memory, len(self.mt.korean_done), pattern=self.gt.pattern)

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

    def write_mod(self) -> tuple[Path | None, int]:
        """번역 기억에 있는 만큼 번역 모드를 쓴다(없으면 None)."""
        done = engine.translated(self.todo, self.memory)
        return (self.gt.module.write_translation_mod(self.mt, done, self.mods_root()) if done else None), len(done)

    def run(self, provider, progress=None, stop=None, sleep=None) -> JobResult:
        gl = games.glossary_for(self.game, self.mt.src_lang)
        kw = {} if sleep is None else {"sleep": sleep}
        r = engine.run(self.plan, provider, self.memory, gl, progress=progress, stop=stop, **kw)
        # 멈춰도 번역된 만큼은 쓴다 — 다음에 이어서 하면 덮어쓴다
        out, total = self.write_mod()
        return JobResult(r.ok, r.failed, r.stopped, out, total)
