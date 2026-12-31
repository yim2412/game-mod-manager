# -*- mode: python ; coding: utf-8 -*-
# 빌드: .venv\Scripts\python.exe tools\build_app.py   (이 spec 을 직접 부르지 않는다 — 빌드 뒤 exe 스모크까지 한다)
import sys

sys.path.insert(0, 'apps/gamemgr')
import notice  # noqa: E402

# 오픈소스 라이선스 전문 → _internal/licenses/<이름>/ (PySide6·Qt 가 LGPL v3 라 받는 사람에게 사본을 줘야 한다)
LICENSE_DATAS = [(str(p), f"{notice.LICENSE_DIR}/{name}") for name, p in notice.license_files()]
LICENSE_DATAS.append(('LICENSE', f"{notice.LICENSE_DIR}/this-app"))

a = Analysis(
    ['apps/gamemgr/main.py'],
    # tools/ 의 core·adapters 를 프로그램이 그대로 쓴다(프로그램은 core 위의 화면일 뿐)
    pathex=['apps/gamemgr', 'tools'],
    binaries=[],
    # catalog.json — 배포판은 이 사본을 읽는다(paths._repo_root). 개발 중에는 GAMEMGR_REPO 로 저장소 것을
    datas=[('catalog.json', '.'), ('CHANGELOG.md', '.'), ('apps/gamemgr/assets', 'assets')] + LICENSE_DATAS,
    # 어댑터는 등록표(adapters/__init__)가 import 한다. 새 어댑터를 넣으면 여기에도 한 줄
    hiddenimports=['adapters', 'adapters.civ6', 'adapters.victoria3', 'adapters.civ6_detail', 'adapters.victoria3_detail', 'model', 'window', 'workers', 'widgets',
                   'notice', 'version',
                   # 번역 — translate.gemini 는 config.make_provider 가 함수 안에서 import 해서 정적 분석이 못 찾을 수 있다
                   'translation', 'translate_ui', 'translate', 'translate.gemini', 'translate.config', 'translate.http'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # PyQt6 — 이 PC 시스템 파이썬에 같이 깔려 있다. 섞이면 바인딩 둘이 충돌한다(피파 73단계). .venv 에서 빌드해 애초에 안 보이게 하고, 여기서도 뺀다
    excludes=['PyQt6', 'tkinter'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

# onedir: 결과는 dist/게임관리/(exe + _internal). onefile 은 켤 때마다 임시 폴더에 풀어 느리고 DLL 문제가 잦다.
# 배포는 dist/게임관리/ 폴더를 zip 으로(tools/release.py). 어디에 풀어도 돈다(설정·백업은 %APPDATA%\게임관리).
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='게임관리',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='apps/gamemgr/app_icon.ico',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='게임관리',
)
