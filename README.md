# 게임관리

Steam 게임의 모드를 켜고 끄는 Windows 프로그램입니다.
게임 안 모드 화면을 열지 않고도 모드를 고를 수 있고, 바꾸기 전에 설정과 세이브를 자동으로 백업합니다.

지금은 **문명 6**과 **빅토리아 3**을 지원합니다.

> 개인이 만든 비공식 프로그램입니다. Valve(Steam), Firaxis와 2K(문명 6), Paradox(빅토리아 3)와 관련이 없습니다.

## 받기

[Releases](https://github.com/yim2412/game-mod-manager/releases)에서 `GameModManager-v<버전>-win64.zip`을 받아
아무 폴더에 풀고 `게임관리.exe`를 실행합니다. 설치 과정은 없습니다.

## 쓰는 법

1. 왼쪽에서 게임을 고르면 모드 목록이 나옵니다.
2. 체크박스로 켜고 끕니다. 체크만 해서는 아무것도 바뀌지 않습니다.
3. **적용**을 누르면 바뀔 내용을 한 번 더 보여 주고, 확인하면 백업한 뒤 바꿉니다.

- **백업** 탭에서 고른 백업 시점으로 되돌릴 수 있습니다.
- **기록** 탭에서 언제 무엇을 바꿨는지 볼 수 있습니다.
- 빅토리아 3은 모드 순서를 지킵니다. 꺼 둔 모드를 다시 켜면 원래 자리에서 켜집니다.

## 안전하게 바꾸려고 하는 것

- 게임이나 런처가 켜져 있으면 바꾸지 않습니다. 켜진 채로 바꾸면 게임이 끝날 때 덮어쓰기 때문입니다.
- 프로그램을 띄워 둔 사이에 게임 안에서 모드를 바꿨다면, 그 내용을 덮어쓰지 않고 다시 불러올지 묻습니다.
- 쓰다가 프로그램이 죽거나 전원이 나가도 설정 파일이 반쯤 써진 채로 남지 않습니다.
  문명 6과 빅토리아 3의 설정은 SQLite 데이터베이스라서 트랜잭션으로만 고칩니다.
- 바꾼 뒤 다시 읽어 보고 결과가 다르면 바로 바꾸기 전 상태로 되돌립니다.
- 모드를 빼서 세이브가 깨지면 설정만 되돌려서는 복구되지 않습니다. 그래서 세이브도 함께 백업합니다.
- 백업, 기록, 설정은 `%APPDATA%\게임관리`에만 남습니다. 아무 데도 보내지 않습니다.

커널 안티치트를 쓰는 온라인 게임은 모드를 넣으면 계정이 정지될 수 있어서 다루지 않습니다.
목록은 `catalog.json`의 `anticheat_no_mods`에 있습니다.

## 소스에서 실행하고 빌드하기

Windows와 Python 3.10 이상이 필요합니다. `tools/`의 명령은 표준 라이브러리만 쓰고,
프로그램은 PySide6를 씁니다. 버전은 `requirements.txt`에 고정해 두었습니다.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe apps\gamemgr\main.py      # 프로그램 실행
.venv\Scripts\python.exe tools\build_app.py        # exe 빌드
.venv\Scripts\python.exe tools\release.py          # 배포용 zip
python -m unittest discover -s tests
```

`build_app.py`는 `dist\게임관리\`에 exe를 만들고, 그 exe를 화면 없이 한 번 켜서 모드 목록을 읽는지 확인한 뒤
바탕화면에 바로가기를 만듭니다. `release.py`는 거기에 더해 라이선스 전문이 들어갔는지,
배포 파일에 만든 사람 PC의 경로가 섞이지 않았는지 검사하고 zip을 만듭니다.

## 명령으로 쓰기

프로그램과 같은 안전장치를 지나는 명령도 있습니다.

| 명령 | 하는 일 |
|---|---|
| `python tools/gm.py mods <게임>` | 모드 목록과 켜짐, 꺼짐 여부를 보여 줍니다 |
| `python tools/gm.py enable <게임> <ID>` | 모드를 켭니다. 바뀔 내용만 보여 주고, `--yes`를 붙여야 실제로 바꿉니다 |
| `python tools/gm.py disable <게임> <ID>` | 모드를 끕니다. `--yes`가 필요한 것은 같습니다 |
| `python tools/gm.py status <게임>` | 게임이 켜져 있는지, 백업할 파일이 있는지 보여 줍니다 |
| `python tools/gm.py backup <게임>` | 설정 파일과 세이브를 백업합니다 |
| `python tools/gm.py backups <게임>` | 백업 목록을 보여 주고 각 백업이 온전한지 확인합니다 |
| `python tools/gm.py restore <백업폴더>` | 되돌릴 내용을 보여 줍니다. `--yes`를 붙여야 실제로 되돌립니다 |
| `python tools/gm.py prune <게임>` | 최근 10개만 남기고 지웁니다. `--keep`으로 만든 백업은 남깁니다 |
| `python tools/gm.py log [게임]` | 최근에 무엇을 언제 왜 바꿨는지 보여 줍니다 |
| `python tools/gm.py fork <게임> <창작마당ID>` | 창작마당 모드를 고쳐 쓰려고 복사합니다 |
| `python tools/gm.py link <게임> <이름>` | 게임 모드 폴더에 복사본으로 가는 링크를 겁니다 |
| `python tools/gm.py unlink <게임> <이름>` | 링크만 지웁니다. 복사본은 남습니다 |
| `python tools/scan_games.py` | 설치된 게임과 모드 목록을 읽어 `state/games.json`에 씁니다. 읽기만 합니다 |

`<게임>`에는 `civ6`, `victoria3` 같은 이름이나 Steam 앱 번호를 씁니다. `<ID>`에는 `mods` 목록 괄호 안의
식별자나 창작마당 번호를 씁니다.

## 창작마당 모드를 고칠 때

창작마당 폴더의 파일을 직접 고치면 Steam이 업데이트할 때 덮어씁니다.
그래서 `fork`로 `%APPDATA%\게임관리\dev\`에 복사해서 고치고, 게임의 로컬 모드 폴더에는 그 사본으로 가는 링크를 겁니다.
복사할 때 고치기 전 원본도 따로 남겨, 원본이 업데이트되면 그것을 기준으로 내 수정과 합칠 수 있게 합니다.
원래 구독은 그대로 두고 게임 안에서만 끕니다. 구독을 유지해야 Steam이 원본 업데이트를 계속 받아 줍니다.

남이 만든 모드를 고친 사본은 개인적으로만 쓰고, 원작자 허락 없이 다시 배포하지 마세요.

## 라이선스

MIT 라이선스입니다. 화면 라이브러리 PySide6와 Qt 6는 LGPL v3이며, 배포판의 `_internal\licenses`에 전문이 있습니다.
