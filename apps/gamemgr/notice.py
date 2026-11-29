"""이용 안내와 오픈소스 고지. 정보 창과 처음 실행 안내가 같은 글을 쓴다.

새 패키지를 exe 에 묶으면 THIRD_PARTY 에 한 줄 — spec 이 라이선스 전문을 _internal/licenses/ 에 넣고,
테스트(test_notice)와 릴리스 도구가 빠진 것을 막는다.
"""

from __future__ import annotations

import sys
from pathlib import Path

from version import REPO_URL, VERSION

UNOFFICIAL = ("개인이 만든 비공식 프로그램입니다. Valve(Steam), Firaxis·2K(문명 6), Paradox(빅토리아 3)와 관련이 없고, "
              "게임 이름은 각 회사의 상표입니다.")

TERMS_HTML = f"""
<h3>이용 안내</h3>
<ul>
<li>{UNOFFICIAL}</li>
<li><b>무료</b>이며 <b>있는 그대로</b> 제공됩니다. 모드 설정을 바꾸기 전에 설정 파일과 세이브를 자동으로 백업하지만,
이 프로그램을 써서 생긴 손해에 대해 만든 사람은 책임지지 않습니다.</li>
<li>바꾸는 것은 이 PC 의 게임 설정 파일뿐이며, 아무 데도 보내지 않습니다. 백업과 기록은
<code>%APPDATA%\\게임관리</code> 에 남습니다.</li>
<li>안티치트를 쓰는 온라인 게임은 다루지 않습니다.</li>
</ul>
"""

THIRD_PARTY = [
    ("PySide6", "LGPL v3 (Qt 6 포함)", "PySide6_Essentials"),
    ("shiboken6", "LGPL v3", "shiboken6"),
    ("Python", "PSF License", None),   # OpenSSL·SQLite 등 동봉 라이브러리 고지가 이 파일 안에 있다
]
LICENSE_DIR = "licenses"
# PySide6-Essentials·shiboken6 휠에는 상용 안내문만 있어 이름으로 집으면 LGPL 글이 빠진다(피파 73단계).
# 저장소 licenses/ 의 원문(FSF)을 싣는다. LGPL v3 는 GPL v3 에 덧붙이는 꼴이라 둘 다 준다.
REPO_LICENSES = {"PySide6_Essentials": ("LGPL-3.0.txt", "GPL-3.0.txt"),
                 "shiboken6": ("LGPL-3.0.txt", "GPL-3.0.txt")}
LGPL_MARKERS = ("GNU LESSER GENERAL PUBLIC LICENSE", "GNU GENERAL PUBLIC LICENSE")
REPO_ROOT = Path(__file__).resolve().parents[2]


def license_files() -> list[tuple[str, Path]]:
    """(고지 이름, 라이선스 파일). spec 이 배포물에 넣는다."""
    # 휠 안의 라이선스 파일을 찾는 길(피파 notice.license_files)은 그런 패키지를 묶을 때 넣는다 — 지금은 지나가는 패키지가 없다
    out = []
    for name, _lic, dist in THIRD_PARTY:
        if dist in REPO_LICENSES:
            out += [(name, REPO_ROOT / LICENSE_DIR / f) for f in REPO_LICENSES[dist]]
        elif dist is None:
            p = Path(sys.base_prefix) / "LICENSE.txt"
            if p.is_file():
                out.append((name, p))
        else:
            raise ValueError(f"{name}: 라이선스를 어디서 가져올지 정해지지 않았다(REPO_LICENSES 또는 휠 경로를 넣을 것)")
    return out


NOTICE_FILE = "notice.json"


def _notice_path() -> Path:
    from core import paths
    return paths.app_home() / NOTICE_FILE


def seen() -> bool:
    """처음 실행 안내를 이미 봤는지. 파일이 깨졌으면 못 본 것으로 친다(한 번 더 보여 줄 뿐이다)."""
    import json
    try:
        return bool(json.loads(_notice_path().read_text(encoding="utf-8")).get("seen"))
    except (OSError, ValueError, AttributeError):
        return False


def mark_seen() -> None:
    import json
    from core import safeio
    safeio.write_text_atomic(_notice_path(), json.dumps({"seen": True, "version": VERSION}))


def about_html() -> str:
    rows = "".join(f"<li>{n} — {lic}</li>" for n, lic, _ in THIRD_PARTY)
    return f"""
<h2>게임관리 {VERSION}</h2>
<p><a href="{REPO_URL}">{REPO_URL}</a></p>
{TERMS_HTML}
<h3>오픈소스 라이선스</h3>
<p>이 프로그램의 소스 코드는 <b>MIT</b> 라이선스입니다.<br>
화면 라이브러리 PySide6 와 Qt 6 는 <b>LGPL v3</b> 이며, 프로그램 폴더 <code>_internal</code> 의 Qt·PySide6 파일을
다른 판으로 바꿔 끼워 쓸 수 있습니다. 소스는 위 주소에서 누구나 받을 수 있습니다.</p>
<ul>{rows}</ul>
<p>라이선스 전문은 프로그램 폴더의 <code>_internal\\{LICENSE_DIR}</code> 에 있습니다.</p>
"""
