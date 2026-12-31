"""게임관리 명령 입구.

    python tools/gm.py backup  <slug> [--reason 이유] [--keep]
    python tools/gm.py backups <slug>                 # 목록 + 검증
    python tools/gm.py restore <백업폴더> [--yes]      # 기본은 미리 보기
    python tools/gm.py prune   <slug> [--keep-n N]
    python tools/gm.py fork    <slug> <창작마당ID> [--name 이름]
    python tools/gm.py link    <slug> <dev 폴더 이름>
    python tools/gm.py unlink  <slug> <dev 폴더 이름>
    python tools/gm.py status  <slug>
    python tools/gm.py log     [slug] [-n 20]         # 최근 변경 기록
    python tools/gm.py mods    <slug> [--source workshop]
    python tools/gm.py kinds   <slug> [종류]              # 종류별 모드 수. 종류를 주면 그 모드들
    python tools/gm.py kind-set <slug> <종류|자동> <ID...>  # 종류를 직접 정한다
    python tools/gm.py kinds-import <slug> <종류.json>     # {모드 id 또는 창작마당 번호: 종류} 를 한 번에
    python tools/gm.py enable  <slug> <ID...> [--yes]  # 기본은 미리 보기. ID 는 게임 식별자 또는 창작마당 번호
    python tools/gm.py disable <slug> <ID...> [--yes]
    python tools/gm.py tr-list   <slug> [--all]           # 번역이 필요한 모드와 문구 수
    python tools/gm.py tr-export <slug> <ID> [--limit N] [--offset N]   # 대화로 번역할 문구를 파일로
    python tools/gm.py tr-import <slug> <ID> <번역.json>   # {키: 번역} 을 기호 검사 후 넣고 번역 모드를 쓴다
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scan_games  # noqa: E402
import adapters  # noqa: E402
from core import adapter, backup, catalog, fork, journal, kinds, lock, paths, running, safeio, settings  # noqa: E402


def _game(slug: str) -> catalog.Game:
    cat = catalog.load()
    # 안티치트 게임은 games 에 항목이 없으므로, 찾기 전에 먼저 거른다
    if slug in catalog.no_mods(cat):
        raise SystemExit(f"[FAIL] {slug} ({cat['anticheat_no_mods'][slug]}) 는 안티치트 목록에 있어 다루지 않는다")
    return catalog.game(slug, cat)


def _mod_dir(g: catalog.Game) -> Path:
    if not g.local_mod_dirs:
        raise SystemExit(f"[FAIL] {g.slug} 는 catalog.json 에 local_mod_dirs 가 없다")
    return g.local_mod_dirs[0]


def _find_workshop(appid: str, wid: str) -> tuple[Path, dict]:
    steam = paths.steam_path()
    if steam is None:
        raise SystemExit("[FAIL] Steam 경로를 못 찾았다")
    for lib in scan_games.steam_libraries(steam):
        d = lib / "steamapps" / "workshop" / "content" / appid / wid
        if d.is_dir():
            items = {w["id"]: w for w in scan_games.workshop_items(lib, appid, catalog.game(appid).meta)}
            return d, items.get(wid, {})
    raise SystemExit(f"[FAIL] 창작마당 항목이 없다: {appid}/{wid}")


def cmd_backup(a):
    g = _game(a.slug)
    on = running.is_running(g.exe)
    if on:
        print(f"[주의] 실행 중({', '.join(on)}). 백업은 하지만 쓰는 중인 파일이 섞일 수 있다")
    srcs = g.config_files + g.save_dirs
    if not srcs:
        raise SystemExit(f"[FAIL] {g.slug} 는 백업할 경로가 catalog.json 에 없다")
    d = backup.create(g.slug, srcs, a.reason or "수동", keep=a.keep)
    m = backup.read_manifest(d)
    n = sum(len(i.get("files", [])) for i in m["items"])
    missing = [i["src"] for i in m["items"] if i["kind"] == "missing"]
    print(f"[OK] 백업 {d} · 파일 {n}개")
    for s in missing:
        print(f"[정보] 없어서 건너뜀: {s}")
    return 0


def cmd_backups(a):
    ds = backup.list_backups(a.slug)
    if not ds:
        print("[정보] 백업 없음")
    ok = True
    for d in ds:
        try:
            m = backup.read_manifest(d)
        except (OSError, ValueError) as e:
            ok = False
            print(f"[FAIL] {d.name}  manifest 를 못 읽음({e}). 이 백업으로는 되돌릴 수 없다")
            continue
        probs = backup.verify(d)
        ok = ok and not probs
        mark = "[OK]  " if not probs else "[FAIL]"
        print(f"{mark} {d.name}  {'keep ' if m.get('keep') else ''}{m.get('reason')}" + (f"  문제 {len(probs)}건" if probs else ""))
    return 0 if ok else 1


def cmd_restore(a):
    d = Path(a.dir)
    m = backup.read_manifest(d)
    g = _game(m["slug"])
    r = backup.restore(d, yes=a.yes, exe=g.exe)  # 실행 중 거부·잠금은 core 가 한다
    for src, what in r["plan"]:
        print(f"  {src}\n    → {what}")
    if a.yes:
        print(f"[OK] 복원함. 복원 전 상태 백업: {r['pre_backup']}")
    else:
        print("[정보] 미리 보기만 했다. 실제로 하려면 --yes")
    return 0


def cmd_prune(a):
    removed = backup.prune(a.slug, a.keep_n)
    print(f"[OK] {len(removed)}개 지움, 남은 백업 {len(backup.list_backups(a.slug))}개")
    return 0


def cmd_fork(a):
    g = _game(a.slug)
    src, info = _find_workshop(g.appid, a.workshop_id)
    d = fork.fork(g.slug, src, a.workshop_id, info.get("title"), info.get("timeupdated"), name=a.name)
    print(f"[OK] 수정본 {d}")
    print("[정보] 게임에 넣으려면: gm.py link", g.slug, d.name)
    return 0


def cmd_link(a):
    g = _game(a.slug)
    d = paths.dev_root() / g.slug / a.name
    if not d.is_dir():  # 자작 모드는 FORK.json 이 없다
        raise SystemExit(f"[FAIL] dev 폴더가 없다: {d}")
    lnk = fork.link(d, _mod_dir(g), slug=g.slug)
    print(f"[OK] 링크 {lnk} → {d}")
    return 0


def cmd_unlink(a):
    g = _game(a.slug)
    fork.unlink(_mod_dir(g) / a.name, slug=g.slug)
    print("[OK] 링크만 지움. dev 폴더는 그대로다")
    return 0


def cmd_status(a):
    g = _game(a.slug)
    print(f"{g.slug} (appid {g.appid}) · 실행 중: {', '.join(running.is_running(g.exe)) or '아니오'}")
    for p in g.config_files + g.save_dirs:
        print(f"  {'있음' if p.exists() else '없음'}  {p}")
    print(f"  백업 {len(backup.list_backups(g.slug))}개 · 수정본 {len(fork.list_forks(g.slug))}개")
    return 0


MARK = {True: "[켜짐]", False: "[꺼짐]", None: "[꺼짐*]"}  # * 설정 기록 없음 — 게임은 꺼짐으로 다룬다(문명 6 실측)


def _label(m) -> str:
    return f"{m.title or '(이름 없음)'}  ({m.id}{', 창작마당 ' + m.workshop_id if m.workshop_id else ''})"


def cmd_mods(a):
    g = _game(a.slug)
    ad = adapters.get(g)
    mods = ad.list_mods()
    if a.source:
        mods = [m for m in mods if m.source == a.source]
    counts = {}
    notes = 0
    for m in mods:  # 순서는 어댑터가 정한다(로드 순서가 있는 게임은 그 순서)
        on = m.extra.get("enabled")
        counts[on] = counts.get(on, 0) + 1
        pos = m.extra.get("position")
        print(f"{MARK[on]} {'' if pos is None else f'{pos + 1:>3}. '}{m.source:<9} {_label(m)}")
        if m.extra.get("note"):
            notes += 1
            print(f"         [주의] {m.extra['note']}")
    print(f"[OK] {len(mods)}개 · 켜짐 {counts.get(True, 0)} · 꺼짐 {counts.get(False, 0)} · 기록 없음(꺼짐*) {counts.get(None, 0)}"
          + (f" · 주의 {notes}" if notes else ""))
    return 0


def _pick(ad, mods, token):
    found = ad.find(token, mods)
    if not found:
        raise SystemExit(f"[FAIL] 모드를 못 찾았다: {token}")
    return found


def cmd_kinds(a):
    ad = adapters.get(_game(a.slug))
    mods = ad.list_mods()
    got = kinds.resolve(ad, mods)
    if a.kind is None:
        for name, n in kinds.counts(ad, got):
            print(f"{n:>4}  {name}")
        print(f"[OK] {len(mods)}개 · 직접 정한 것 {sum(k.manual for k in got.values())}")
        return 0
    if a.kind not in ad.KINDS:
        raise SystemExit(f"[FAIL] 없는 종류다: {a.kind} (쓸 수 있는 것: {', '.join(ad.KINDS)})")
    show = [m for m in mods if got[m.id].name == a.kind]
    for m in show:
        print(f"{MARK[m.extra.get('enabled')]} {'직접 ' if got[m.id].manual else ''}{_label(m)}")
    print(f"[OK] {a.kind} {len(show)}개")
    return 0


def cmd_kind_set(a):
    ad = adapters.get(_game(a.slug))
    mods = ad.list_mods()
    want = None if a.kind == "자동" else a.kind
    n = kinds.set_kinds(ad, {m.id: want for t in a.ids for m in _pick(ad, mods, t)})
    print(f"[OK] 종류를 바꾼 모드 {n}개 → {a.kind}")
    return 0


def cmd_kinds_import(a):
    import json
    ad = adapters.get(_game(a.slug))
    mods = ad.list_mods()
    data = json.loads(Path(a.file).read_text(encoding="utf-8-sig"))
    n = kinds.set_kinds(ad, {m.id: v for t, v in data.items() for m in _pick(ad, mods, t)})
    print(f"[OK] 종류를 바꾼 모드 {n}개")
    return 0


def _print_new_notes(ad, mods, cur, new) -> None:
    for m, note in ad.new_notes(mods, cur, new):
        print(f"  [주의] {m.title or m.id}: {note}")


def _toggle(a, on: bool):
    g = _game(a.slug)
    ad = adapters.get(g)
    mods = ad.list_mods()
    picked = []
    for t in a.ids:
        found = ad.find(t, mods)
        if not found:
            raise SystemExit(f"[FAIL] 그런 모드가 없다: {t}  (gm.py mods {g.slug} 로 목록을 보세요)")
        picked += [m for m in found if m not in picked]
    cur = ad.read_state()
    ids = [m.id for m in picked]
    new = ad.with_changes(cur, enable=ids if on else [], disable=[] if on else ids)
    for m in picked:
        print(f"  {MARK[m.extra.get('enabled')]} → {MARK[on]}  {_label(m)}")
    if new == ad.normalize(cur):
        print("[정보] 이미 그 상태다. 바꿀 것이 없다")
        return 0
    _print_new_notes(ad, mods, cur, new)
    if not a.yes:
        print("[정보] 미리 보기만 했다. 실제로 하려면 --yes (게임을 끈 상태에서)")
        return 0
    reason = a.reason or f"{'켜기' if on else '끄기'}: " + ", ".join(m.title or m.id for m in picked)
    b = ad.write_state(new, reason, expected=cur)
    print(f"[OK] 바꿨다. 바꾸기 전 백업: {b}")
    return 0


def cmd_share_export(a):
    from core import share
    g = _game(a.slug)
    print(share.encode(g.slug, adapters.get(g).list_mods()))
    return 0


def cmd_share_import(a):
    from core import share
    g = _game(a.slug)
    ad = adapters.get(g)
    text = Path(a.code).read_text(encoding="utf-8-sig") if Path(a.code).is_file() else a.code
    try:
        mods = ad.list_mods()
        p = share.plan(share.decode(text), g.slug, mods)
    except share.ShareError as e:
        raise SystemExit(f"[FAIL] {e}")
    for m in p.enable:
        print(f"  켜기  {_label(m)}")
    for m in p.disable:
        print(f"  끄기  {_label(m)}")
    for w in p.missing_workshop:
        print(f"  없음  창작마당 {w}  {share.WORKSHOP_URL.format(w)}")
    for x in p.missing_other:
        print(f"  없음  {x}  (창작마당 모드가 아니라 받을 수 없다)")
    print(f"[정보] 켜기 {len(p.enable)} · 끄기 {len(p.disable)} · 없는 모드 {len(p.missing_workshop) + len(p.missing_other)}")
    if p.missing_workshop and a.subscribe:
        if not a.yes:
            print("[정보] 없는 모드를 구독하려면 --yes 도 주세요(Steam 계정에 구독이 남습니다)")
        else:
            _subscribe(g, p.missing_workshop)
            print("[정보] 받은 모드는 게임(런처)을 한 번 켰다 끈 뒤 코드를 다시 넣어야 켤 수 있다")
    if not p.changes():
        print("[정보] 이 PC 에 있는 모드는 이미 코드와 같다")
        return 0
    cur = ad.read_state()
    _print_new_notes(ad, mods, cur, share.new_state(ad, cur, p))
    if not a.yes:
        print("[정보] 미리 보기만 했다. 실제로 하려면 --yes (게임을 끈 상태에서)")
        return 0
    b = share.apply(ad, cur, p)
    print(f"[OK] 바꿨다. 바꾸기 전 백업: {b}")
    if p.missing_workshop:
        print("[정보] 없는 모드는 아직 켜지 않았다. 받은 뒤 게임(런처)을 한 번 켰다 끄고 코드를 다시 넣으세요")
    return 0


def cmd_preset_list(a):
    from core import presets
    g = _game(a.slug)
    items = presets.load(g.slug)
    for p in items:
        print(f"  {p.name}  ·  모드 {p.count()}개  ·  {p.saved}")
    print(f"[정보] 프리셋 {len(items)}개 ({presets.path(g.slug)})")
    return 0


def cmd_preset_save(a):
    from core import presets, share
    g = _game(a.slug)
    code = a.code or share.encode(g.slug, adapters.get(g).list_mods())
    try:
        p = presets.save(g.slug, a.name, code)
    except (presets.PresetError, share.ShareError) as e:
        raise SystemExit(f"[FAIL] {e}")
    print(f"[OK] 프리셋 저장: {p.name} (모드 {p.count()}개)")
    return 0


def cmd_preset_apply(a):
    from core import presets
    g = _game(a.slug)
    p = presets.get(g.slug, a.name)
    if p is None:
        raise SystemExit(f"[FAIL] 그런 프리셋이 없다: {a.name}  (gm.py preset-list {g.slug})")
    a.code = p.code
    return cmd_share_import(a)       # 적용은 공유 코드와 같은 길


def cmd_preset_delete(a):
    from core import presets
    g = _game(a.slug)
    if not presets.delete(g.slug, a.name):
        raise SystemExit(f"[FAIL] 그런 프리셋이 없다: {a.name}")
    print(f"[OK] 프리셋 지움: {a.name}")
    return 0


def _subscribe(g: catalog.Game, ids: list[str]) -> dict[str, str]:
    from core import steamugc

    def show(ev):
        if ev.get("event") == "progress" and ev.get("total"):
            print(f"  받는 중 {ev['id']}  {ev['got'] * 100 // ev['total']}%", flush=True)
        elif ev.get("event") in ("subscribed", steamugc.DONE, steamugc.STALLED, steamugc.TIMEOUT):
            print(f"  {ev['event']:10} {ev['id']}", flush=True)

    try:
        out = steamugc.subscribe(g.appid, ids, show)
    except steamugc.SteamError as e:
        raise SystemExit(f"[FAIL] {e}")
    ok = [i for i, s in out.items() if s == steamugc.DONE]
    bad = {i: s for i, s in out.items() if s != steamugc.DONE}
    print(f"[{'OK' if not bad else 'FAIL'}] 받음 {len(ok)} · 못 받음 {len(bad)}" +
          "".join(f"\n  {i} {s}  {share_url(i)}" for i, s in bad.items()))
    return out


def share_url(wid: str) -> str:
    from core import share
    return share.WORKSHOP_URL.format(wid)


def cmd_subscribe(a):
    g = _game(a.slug)
    print("구독할 창작마당 항목: " + ", ".join(a.ids))
    if not a.yes:
        print("[정보] 미리 보기만 했다. 실제로 구독하려면 --yes (Steam 계정에 구독이 남는다)")
        return 0
    out = _subscribe(g, a.ids)
    return 0 if all(s == "installed" for s in out.values()) else 1


def cmd_enable(a):
    return _toggle(a, True)


def cmd_disable(a):
    return _toggle(a, False)


def _tr():
    """번역 화면 논리(apps/gamemgr/translation.py)를 명령에서도 쓴다 — 화면과 명령이 같은 길을 지나게."""
    p = str(Path(__file__).resolve().parents[1] / "apps" / "gamemgr")
    if p not in sys.path:
        sys.path.insert(0, p)
    import translation
    return translation


def _tr_job(a):
    tr = _tr()
    g = _game(a.slug)
    if g.slug not in tr.SUPPORTED:
        raise SystemExit(f"[FAIL] {g.slug} 는 아직 번역을 지원하지 않는다(지원: {', '.join(sorted(tr.SUPPORTED))})")
    mods = adapters.get(g).list_mods()
    found = adapters.get(g).find(a.id, mods)
    if not found:
        raise SystemExit(f"[FAIL] 그런 모드가 없다: {a.id}  (gm.py tr-list {g.slug})")
    if len(found) > 1:
        raise SystemExit("[FAIL] 창작마당 항목 하나에 모드가 여럿이다. 식별자로 골라 주세요:\n" +
                         "\n".join(f"  {m.id}  {m.title}" for m in found))
    return tr, tr.Job(g, found[0], tr.covered_keys(g, mods))


def cmd_tr_list(a):
    tr = _tr()
    g = _game(a.slug)
    mods = adapters.get(g).list_mods()
    st = tr.statuses(g, mods)
    n = 0
    for m in mods:
        t = st.get(m.id)
        if t is None or (not a.all and t.state not in tr.TRANSLATABLE):
            continue
        n += 1
        print(f"{t.label:<16} 문구 {t.todo:>5}  {m.title}  ({m.id}{', 창작마당 ' + m.workshop_id if m.workshop_id else ''})")
    print(f"[OK] {'' if a.all else '번역이 필요한 '}모드 {n}개 · 보낼 문구 합계 {sum(t.todo for t in st.values())}")
    return 0


def cmd_tr_export(a):
    from translate import games, manual
    tr, job = _tr_job(a)
    out = Path(a.out) if a.out else job.memory.path.with_suffix(".todo.json")
    terms = games.glossary_for(job.game, job.mt.src_lang)
    items = job.plan.items
    if a.redo:   # 이미 번역한 것까지 다시(고치려고)
        from translate import engine
        from translate.memory import Memory
        blank = Memory(job.game.slug, "__redo_blank__")
        blank.data = {"version": 1, "entries": {}}
        items = engine.make_plan(job.mt.src_lang, job.todo, blank, pattern=job.gt.pattern).items
    path, n = manual.export(items, job.mt.src_lang, job.title, terms, out, a.limit, a.offset)
    left = len(items) - a.offset - n
    print(f"[OK] {job.title}: 문구 {n}개를 내보냈다 → {path}" + (f" (남은 것 {left}개: --offset {a.offset + n})" if left > 0 else ""))
    return 0


def cmd_tr_import(a):
    import json
    from translate import manual
    tr, job = _tr_job(a)
    data = json.loads(Path(a.answers).read_text(encoding="utf-8-sig"))
    answers = data.get("items", data) if isinstance(data, dict) else {}
    ok, failed, unknown = manual.import_answers(answers, job.todo, job.memory, job.gt.pattern)
    for k, why in list(failed.items())[:20]:
        print(f"  [FAIL] {k}: {why}")
    if unknown:
        print(f"  [주의] 계획에 없는 키 {len(unknown)}개는 넣지 않았다(원문이 바뀌었거나 오타): {', '.join(unknown[:5])}")
    out, total = job.write_mod()
    print(f"[{'OK' if not failed else '주의'}] {job.title}: 넣음 {ok} · 기호가 맞지 않아 뺌 {len(failed)}"
          + (f" · 번역 모드 {total}개 → {out}" if out else " · 번역 모드 없음"))
    return 0 if not failed else 1


def cmd_names_export(a):
    from translate import games, manual, names
    g = _game(a.slug)
    mods = adapters.get(g).list_mods()
    p = names.plan(g, mods)
    out = Path(a.out) if a.out else names.memory(g).path.with_suffix(".todo.json")
    terms = games.glossary_for(g, "english" if g.slug != "civ6" else "en_US")
    path, n = manual.export(p.items, names.SRC_LANG, f"{g.slug} 모드 이름", terms, out)
    print(f"[OK] 번역할 모드 이름 {n}개 → {path}")
    return 0


def cmd_names_import(a):
    import json
    from translate import games, manual, names
    g = _game(a.slug)
    mods = adapters.get(g).list_mods()
    data = json.loads(Path(a.answers).read_text(encoding="utf-8-sig"))
    ok, failed, unknown = manual.import_answers(data.get("items", data), names.entries(mods, names.official_tags(g)), names.memory(g),
                                                games.for_game(g).pattern)
    for k, why in list(failed.items())[:20]:
        print(f"  [FAIL] {k}: {why}")
    if unknown:
        print(f"  [주의] 지금 목록에 없는 모드 {len(unknown)}개는 넣지 않았다: {', '.join(unknown[:5])}")
    print(f"[{'OK' if not failed else '주의'}] 모드 이름 넣음 {ok} · 뺌 {len(failed)} · 한국어 이름 지금 {len(names.korean_names(g, mods))}/{len(mods)}")
    return 0 if not failed else 1


def _infos(g, mods):
    from core import details
    return details.load(g.slug), details.workshop_updated(mods, g.appid)


def cmd_info(a):
    """모드 하나의 상세. 화면의 상세 칸과 같은 자료."""
    from core import details
    g = _game(a.slug)
    ad = adapters.get(g)
    mods = ad.list_mods()
    infos, updated = _infos(g, mods)
    for m in _pick(ad, mods, a.id):
        d, i = ad.details(m), infos.get(m.id)
        print(f"{_label(m)}\n  만든이 {d.author or '-'} · 판 {d.version or '-'} · 게임 판 {d.game_version or '-'}")
        if i:
            print(f"  설명: {i.text}" + ("  [옛 판 기준]" if details.is_stale(i, updated.get(m.id)) else ""))
            for e in i.effects:
                print(f"    - {e}")
        for x in d.groups:
            for word, xs in (("추가", x.added), ("바꿈", x.changed)):
                if xs:
                    print(f"  {x.label} {word} {len(xs)}: {', '.join(xs if a.all else xs[:12])}")
        for n in d.notes:
            print(f"  · {n}")
        for _id, t in d.needs:
            print(f"  필요: {t}")
        if d.original:
            print(f"  원문: {d.original}")
    return 0


def cmd_info_todo(a):
    """설명이 없거나 옛 판 기준인 창작마당 모드."""
    from core import details
    g = _game(a.slug)
    mods = [m for m in adapters.get(g).list_mods() if m.source != "official"]
    infos, updated = _infos(g, mods)
    none = [m for m in mods if m.id not in infos]
    old = [m for m in mods if m.id in infos and details.is_stale(infos[m.id], updated.get(m.id))]
    for word, ms in (("없음", none), ("옛 판", old)):
        for m in ms:
            print(f"  [{word}] {_label(m)}")
    print(f"[OK] 설명 {len(mods) - len(none)}/{len(mods)} · 없음 {len(none)} · 옛 판 기준 {len(old)}")
    return 0


def cmd_info_import(a):
    """{모드 id 또는 창작마당 번호: {"text": 설명, "effects": [적용되는 것]}}"""
    import json
    from core import details
    g = _game(a.slug)
    ad = adapters.get(g)
    mods = ad.list_mods()
    data = json.loads(Path(a.file).read_text(encoding="utf-8-sig"))
    new = {}
    for token, v in data.items():
        found = ad.find(token, mods)
        if len(found) != 1:
            raise SystemExit(f"[FAIL] {token}: 맞는 모드가 {len(found)}개다(하나여야 한다. 여럿이면 모드 id 로)")
        new[found[0].id] = v
    n = details.save(g.slug, new, details.workshop_updated(mods, g.appid))
    print(f"[OK] 설명 {n}개 넣음 → {details.path(g.slug)}")
    return 0


def cmd_log(a):
    es = journal.recent(a.slug, a.n)
    if not es:
        print("[정보] 기록 없음")
    for e in es:
        mark = "" if e.get("ok", True) else "  [FAIL] " + str(e.get("error", ""))
        what = e.get("reason") or e.get("title") or e.get("dir") or ""
        print(f"{e.get('at')}  {e.get('slug')}  {e.get('action')}  {what}{mark}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="gm.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("backup"); s.add_argument("slug"); s.add_argument("--reason"); s.add_argument("--keep", action="store_true"); s.set_defaults(f=cmd_backup)
    s = sub.add_parser("backups"); s.add_argument("slug"); s.set_defaults(f=cmd_backups)
    s = sub.add_parser("restore"); s.add_argument("dir"); s.add_argument("--yes", action="store_true"); s.set_defaults(f=cmd_restore)
    s = sub.add_parser("prune"); s.add_argument("slug"); s.add_argument("--keep-n", type=int, default=settings.BACKUP_KEEP); s.set_defaults(f=cmd_prune)
    s = sub.add_parser("fork"); s.add_argument("slug"); s.add_argument("workshop_id"); s.add_argument("--name"); s.set_defaults(f=cmd_fork)
    s = sub.add_parser("link"); s.add_argument("slug"); s.add_argument("name"); s.set_defaults(f=cmd_link)
    s = sub.add_parser("unlink"); s.add_argument("slug"); s.add_argument("name"); s.set_defaults(f=cmd_unlink)
    s = sub.add_parser("status"); s.add_argument("slug"); s.set_defaults(f=cmd_status)
    s = sub.add_parser("log"); s.add_argument("slug", nargs="?"); s.add_argument("-n", type=int, default=20); s.set_defaults(f=cmd_log)
    s = sub.add_parser("mods"); s.add_argument("slug"); s.add_argument("--source", choices=["official", "workshop", "local", "dev"]); s.set_defaults(f=cmd_mods)
    s = sub.add_parser("kinds"); s.add_argument("slug"); s.add_argument("kind", nargs="?"); s.set_defaults(f=cmd_kinds)
    s = sub.add_parser("kind-set"); s.add_argument("slug"); s.add_argument("kind", help="종류 이름, 또는 자동")
    s.add_argument("ids", nargs="+"); s.set_defaults(f=cmd_kind_set)
    s = sub.add_parser("kinds-import"); s.add_argument("slug"); s.add_argument("file"); s.set_defaults(f=cmd_kinds_import)
    for name, fn in (("enable", cmd_enable), ("disable", cmd_disable)):
        s = sub.add_parser(name); s.add_argument("slug"); s.add_argument("ids", nargs="+", help="게임 식별자 또는 창작마당 번호")
        s.add_argument("--yes", action="store_true"); s.add_argument("--reason"); s.set_defaults(f=fn)
    s = sub.add_parser("tr-list"); s.add_argument("slug"); s.add_argument("--all", action="store_true"); s.set_defaults(f=cmd_tr_list)
    s = sub.add_parser("tr-export"); s.add_argument("slug"); s.add_argument("id"); s.add_argument("--limit", type=int)
    s.add_argument("--offset", type=int, default=0); s.add_argument("--out"); s.add_argument("--redo", action="store_true")
    s.set_defaults(f=cmd_tr_export)
    s = sub.add_parser("tr-import"); s.add_argument("slug"); s.add_argument("id"); s.add_argument("answers"); s.set_defaults(f=cmd_tr_import)
    s = sub.add_parser("share-export"); s.add_argument("slug"); s.set_defaults(f=cmd_share_export)
    s = sub.add_parser("share-import"); s.add_argument("slug"); s.add_argument("code", help="공유 코드 또는 코드가 든 파일")
    s.add_argument("--yes", action="store_true"); s.add_argument("--subscribe", action="store_true", help="없는 모드를 구독해 받는다")
    s.set_defaults(f=cmd_share_import)
    s = sub.add_parser("preset-list"); s.add_argument("slug"); s.set_defaults(f=cmd_preset_list)
    s = sub.add_parser("preset-save"); s.add_argument("slug"); s.add_argument("name")
    s.add_argument("--code", help="이 코드로 저장(없으면 지금 상태)"); s.set_defaults(f=cmd_preset_save)
    s = sub.add_parser("preset-apply"); s.add_argument("slug"); s.add_argument("name")
    s.add_argument("--yes", action="store_true"); s.add_argument("--subscribe", action="store_true"); s.set_defaults(f=cmd_preset_apply)
    s = sub.add_parser("preset-delete"); s.add_argument("slug"); s.add_argument("name"); s.set_defaults(f=cmd_preset_delete)
    s = sub.add_parser("subscribe"); s.add_argument("slug"); s.add_argument("ids", nargs="+", help="창작마당 번호")
    s.add_argument("--yes", action="store_true"); s.set_defaults(f=cmd_subscribe)
    s = sub.add_parser("names-export"); s.add_argument("slug"); s.add_argument("--out"); s.set_defaults(f=cmd_names_export)
    s = sub.add_parser("names-import"); s.add_argument("slug"); s.add_argument("answers"); s.set_defaults(f=cmd_names_import)
    s = sub.add_parser("info"); s.add_argument("slug"); s.add_argument("id"); s.add_argument("--all", action="store_true", help="이름을 줄이지 않고 전부"); s.set_defaults(f=cmd_info)
    s = sub.add_parser("info-todo"); s.add_argument("slug"); s.set_defaults(f=cmd_info_todo)
    s = sub.add_parser("info-import"); s.add_argument("slug"); s.add_argument("file"); s.set_defaults(f=cmd_info_import)
    a = p.parse_args(argv)
    try:
        return a.f(a)
    except (catalog.UnknownGame, fork.ForkError, backup.BackupError, running.GameRunning, lock.Locked,
            safeio.SafeIOError, adapter.AdapterError) as e:
        print(f"[FAIL] {e.args[0] if e.args else e}")
        return 1
    except sqlite3.OperationalError as e:
        print(f"[FAIL] 설정 DB 를 다른 프로그램(게임·런처)이 쓰고 있어 기다리다 멈췄다. 그 프로그램을 끄고 다시 하세요 ({e})")
        return 1


if __name__ == "__main__":
    # 남의 PC 콘솔(CP949)은 줄표 같은 글자를 못 찍는다. 그 한 글자 때문에 명령 전체가 죽지 않게 한다
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(errors="replace")
    sys.exit(main())
