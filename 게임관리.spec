# -*- mode: python ; coding: utf-8 -*-
# 빌드: .venv\Scripts\python.exe tools\build_app.py   (이 spec 을 직접 부르지 않는다 — 빌드 뒤 exe 스모크까지 한다)

a = Analysis(
    ['apps/gamemgr/main.py'],
    # tools/ 의 core·adapters 를 프로그램이 그대로 쓴다(프로그램은 core 위의 화면일 뿐)
    pathex=['apps/gamemgr', 'tools'],
    binaries=[],
    # catalog.json 은 저장소의 것을 먼저 읽는다(paths._repo_root). 이건 exe 만 옮겼을 때의 예비 사본
    datas=[('catalog.json', '.')],
    # 어댑터는 등록표(adapters/__init__)가 import 한다. 새 어댑터를 넣으면 여기에도 한 줄
    hiddenimports=['adapters', 'adapters.civ6', 'adapters.victoria3', 'model', 'window', 'workers', 'widgets'],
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
# exe 는 저장소 안 dist/ 에 둔다 — 실행될 때 저장소의 catalog.json·state/ 를 찾는 기준이다.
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
