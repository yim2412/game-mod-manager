# 게임관리

이 PC에 설치된 Steam, Epic 게임의 모드를 정리하고 고치는 작업 공간입니다.
창작마당 모드와 게임이 따로 쓰는 모드 폴더를 다룹니다.

## 요구사항

- Windows
- Python 3.10 이상. `tools/`의 명령은 표준 라이브러리만 씁니다.
- 프로그램(`apps/gamemgr`)은 PySide6를 씁니다. 버전은 `requirements.txt`에 고정해 두었습니다.

## 프로그램

바탕화면의 **게임관리** 아이콘으로 켭니다. 왼쪽에서 게임을 고르면 모드 목록이 나옵니다.
체크박스로 켜고 끈 뒤 **적용**을 눌러야 실제로 바뀝니다. 적용하기 전에 바뀔 내용을 한 번 더 보여 줍니다.
지금은 문명 6과 빅토리아 3을 지원합니다.

- **백업** 탭: 바꿀 때마다 만든 백업이 있습니다. 고른 백업 시점으로 되돌릴 수 있습니다.
- **기록** 탭: 언제 무엇을 바꿨는지 보여 줍니다.
- 게임이나 런처가 켜져 있으면 적용하지 않고 이유를 알려 줍니다.

처음 설치와 빌드는 이렇게 합니다.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe tools\build_app.py
```

`build_app.py`는 `dist\게임관리\`에 exe를 만들고, 그 exe를 화면 없이 한 번 켜서 목록을 읽는지 확인한 뒤
바탕화면에 바로가기를 만듭니다. exe는 저장소 안에 있어야 저장소의 `catalog.json`을 읽습니다.

## 명령으로 실행

```powershell
python tools/scan_games.py
python -m unittest discover -s tests
```

`scan_games.py`는 Steam과 Epic의 설치 정보, 창작마당 폴더, 게임별 모드 폴더를 읽어
`state/games.json`에 씁니다. 게임 파일은 읽기만 하고 바꾸지 않습니다.

백업과 수정본은 `gm.py`로 다룹니다.

| 명령 | 하는 일 |
|---|---|
| `python tools/gm.py status <게임>` | 게임이 켜져 있는지, 백업할 파일이 있는지 보여 줍니다 |
| `python tools/gm.py backup <게임>` | 설정 파일과 세이브를 백업합니다 |
| `python tools/gm.py backups <게임>` | 백업 목록을 보여 주고 각 백업이 온전한지 확인합니다 |
| `python tools/gm.py restore <백업폴더>` | 되돌릴 내용을 보여 줍니다. `--yes`를 붙여야 실제로 되돌립니다 |
| `python tools/gm.py prune <게임>` | 최근 10개만 남기고 지웁니다. `--keep`으로 만든 백업은 남깁니다 |
| `python tools/gm.py fork <게임> <창작마당ID>` | 창작마당 모드를 `dev/`로 복사합니다 |
| `python tools/gm.py link <게임> <이름>` | 게임 모드 폴더에 `dev/` 사본으로 가는 링크를 겁니다 |
| `python tools/gm.py unlink <게임> <이름>` | 링크만 지웁니다. 사본은 남습니다 |
| `python tools/gm.py log [게임]` | 최근에 무엇을 언제 왜 바꿨는지 보여 줍니다 |
| `python tools/gm.py mods <게임>` | 모드 목록과 켜짐, 꺼짐 여부를 보여 줍니다 |
| `python tools/gm.py enable <게임> <ID>` | 모드를 켭니다. 바뀔 내용만 보여 주고, `--yes`를 붙여야 실제로 바꿉니다 |
| `python tools/gm.py disable <게임> <ID>` | 모드를 끕니다. `--yes`가 필요한 것은 같습니다 |

`<ID>`에는 `mods` 목록 괄호 안의 식별자나 창작마당 번호를 씁니다.
켜고 끄기는 지금 문명 6과 빅토리아 3에서 됩니다. 빅토리아 3은 Paradox 런처도 꺼져 있어야 합니다.

`<게임>`에는 `rimworld` 같은 이름이나 Steam 앱 번호를 씁니다. 목록은 `catalog.json`에 있습니다.
게임이 켜져 있으면 되돌리기를 거부합니다. 켜진 채로 바꾸면 게임이 끝날 때 덮어쓰기 때문입니다.

## 고칠 때 지키는 것

설정을 바꾸는 모든 명령은 같은 안전장치를 지납니다.

- 쓰다가 프로그램이 죽거나 전원이 나가도 설정 파일이 반쯤 써진 채로 남지 않습니다.
  SQLite 설정(문명 6, 빅토리아 3)은 트랜잭션으로만 고칩니다.
- 두 곳에서 같은 게임을 동시에 고치지 못하게 게임마다 잠금을 겁니다.
- 상태를 읽은 뒤에 게임 안에서 모드를 바꿨다면, 그 내용을 덮어쓰지 않고 멈춥니다.
- 고친 뒤 다시 읽어 보고 결과가 다르면 바로 고치기 전 상태로 되돌립니다.
- 모든 변경은 `%APPDATA%\게임관리\log.jsonl`에 한 줄씩 남습니다.
- 창작마당 모드를 `dev/`로 복사할 때 고치기 전 원본을 `dev/<게임>/.bases/`에 따로 둡니다.
  원본이 업데이트되면 이것을 기준으로 내 수정과 합칩니다.

## 데이터 출처

| 출처 | 위치 |
|---|---|
| Steam 라이브러리 | `steamapps/libraryfolders.vdf`, `appmanifest_*.acf` |
| 창작마당 | `steamapps/workshop/appworkshop_*.acf`, `workshop/content/<appid>/` |
| Epic | `C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests\*.item` |
| 게임별 모드 폴더 | `catalog.json`에 게임마다 적어 둡니다 |

## 다루지 않는 게임

커널 안티치트를 쓰는 온라인 게임은 모드를 넣으면 계정이 정지될 수 있어서 손대지 않습니다.
목록은 `catalog.json`의 `anticheat_no_mods`에 있습니다.

## 관리 방식

게임이 실제로 읽는 설정 파일을 기준으로 봅니다. 저장소에는 바꾸기 전후의 기록만 남기고,
게임 안 모드 화면에서 바꾼 내용을 덮어쓰지 않습니다.

모드 상태를 바꾸기 전에는 설정 파일과 세이브를 `%APPDATA%\게임관리\backups\`에 함께 백업합니다.
모드를 빼서 세이브가 깨지면 설정만 되돌려서는 복구되지 않기 때문입니다.

## 창작마당 모드를 고칠 때

창작마당 폴더의 파일을 직접 고치면 Steam이 업데이트할 때 덮어씁니다.
그래서 모드를 저장소의 `dev/` 폴더로 복사해서 고치고, 게임의 로컬 모드 폴더에는 그 사본으로 가는 링크를 겁니다.
원래 구독은 그대로 두고 게임 안에서만 끕니다. 구독을 유지해야 Steam이 원본을 계속 받아 주고,
원본이 업데이트되면 스캐너가 알려 줄 수 있습니다.

`dev/`에는 남이 만든 모드 파일이 들어가므로 이 저장소는 공개하지 않습니다.
