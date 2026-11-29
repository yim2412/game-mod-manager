"""배포판 만들기: 빌드 → exe 스모크 → 라이선스 확인 → zip → 개인정보 검사 → 공개 명령 출력.

    .venv\\Scripts\\python.exe tools\\release.py              전부
    .venv\\Scripts\\python.exe tools\\release.py --skip-build  dist 가 이미 최신일 때

**공개(gh release)는 하지 않는다.** 밖으로 나가는 일이라 사람이 명령을 보고 친다(피파 release.py 와 같은 규칙).
개인정보 검사는 먼저 심어 둔 대조 문자열을 잡는지 확인한다 — 대조가 안 잡히면 "0건"은 검사가 안 돈 것이다.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "gamemgr"))
sys.path.insert(0, str(ROOT / "tools"))
import build_app  # noqa: E402
import notice  # noqa: E402
from version import ASSET_PREFIX, VERSION  # noqa: E402

DIST = build_app.DIST
ZIP = ROOT / "dist" / f"{ASSET_PREFIX}-v{VERSION}-win64.zip"
TEXT_SUFFIXES = {".json", ".md", ".txt", ".py", ".toml", ".cfg", ".ini", ".log", ""}
ENCODINGS = ("utf-8", "utf-16-le", "cp949")


def secrets() -> list[str]:
    """배포물에 있으면 안 되는 이 PC·사람의 문자열."""
    # 사용자 이름을 한 글자로 찾지 않는다 — CP949 로 2바이트라 Qt DLL 안에서 우연히 맞는다. 경로 모양으로만
    out = {str(Path.home()), Path.home().as_posix(), str(ROOT), ROOT.as_posix()}
    try:
        email = subprocess.run(["git", "config", "user.email"], cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8", errors="replace").stdout.strip()
        if email:
            out.add(email)
    except OSError:
        pass
    return sorted(s for s in out if len(s) >= 2)


def _hits(data: bytes, needles: list[str]) -> set[str]:
    found = set()
    for n in needles:
        for enc in ENCODINGS:
            try:
                b = n.encode(enc)
            except UnicodeEncodeError:
                continue
            if b in data:
                found.add(n)
                break
    return found


def scan_tree(root: Path, needles: list[str]) -> dict[str, set[str]]:
    """바이너리까지 전부 바이트로 훑는다(.pyc·exe 안의 빌드 경로도 잡으려고)."""
    out = {}
    for p in root.rglob("*"):
        if p.is_file():
            h = _hits(p.read_bytes(), needles)
            if h:
                out[str(p.relative_to(root))] = h
    return out


def self_check(needles: list[str]) -> bool:
    """대조: 심은 문자열을 잡는지. 못 잡으면 검사기가 고장난 것이다."""
    with tempfile.TemporaryDirectory() as d:
        for i, enc in enumerate(ENCODINGS):
            (Path(d) / f"planted{i}.bin").write_bytes(b"xx" + needles[0].encode(enc) + b"yy")
        got = scan_tree(Path(d), needles)
    return len(got) == len(ENCODINGS)


def licenses_ok() -> bool:
    lic = DIST / "_internal" / notice.LICENSE_DIR
    texts = [p.read_text(encoding="utf-8", errors="replace") for p in lic.rglob("*") if p.is_file()] if lic.exists() else []
    ok = all(any(m in t for t in texts) for m in notice.LGPL_MARKERS) and (lic / "this-app").exists()
    print(f"[{'OK' if ok else 'FAIL'}] 라이선스 전문 ({len(texts)}개 파일, LGPL·GPL 원문{'' if ok else ' 없음'})")
    return ok


def make_zip() -> None:
    ZIP.unlink(missing_ok=True)
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for p in DIST.rglob("*"):
            if p.is_file():
                z.write(p, Path(DIST.name) / p.relative_to(DIST))
    print(f"[OK] zip {ZIP.name} ({ZIP.stat().st_size // (1 << 20)}MB)")


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--skip-build" not in args and not (build_app.build() and build_app.smoke()):
        return 1
    if not DIST.exists():
        print("[FAIL] dist 가 없다. --skip-build 를 빼고 다시")
        return 1
    if not licenses_ok():
        return 1
    needles = secrets()
    if not self_check(needles):
        print("[FAIL] 개인정보 검사기가 심어 둔 대조 문자열을 못 잡았다 — 검사 결과를 믿을 수 없다")
        return 1
    found = scan_tree(DIST, needles)
    if found:
        for f, h in sorted(found.items())[:30]:
            print(f"  {f}: {', '.join(sorted(h))}")
        print(f"[FAIL] 배포물 {len(found)}개 파일에 이 PC·사람의 문자열이 있다")
        return 1
    print(f"[OK] 개인정보 검사: 대조 {len(ENCODINGS)}건 잡힘, 배포물 {sum(1 for _ in DIST.rglob('*'))}개 항목에서 0건")
    make_zip()
    notes = ROOT / "dist" / "release-notes.md"
    cl = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    section = cl.split(f"## {VERSION}", 1)[1].split("\n## ", 1)[0] if f"## {VERSION}" in cl else ""
    notes.write_text(section.split("\n", 1)[1].strip() + "\n" if section else "", encoding="utf-8")
    print("\n공개는 직접 하세요(밖으로 나가는 일):")
    print(f'  gh release create v{VERSION} "{ZIP}" --title "게임관리 {VERSION}" --notes-file "{notes}"')
    return 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(errors="replace")
    sys.exit(main())
