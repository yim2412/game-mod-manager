# 게임관리

이 PC에 설치된 Steam, Epic 게임의 모드를 정리하고 고치는 작업 공간입니다.
창작마당 모드와 게임이 따로 쓰는 모드 폴더를 다룹니다.

## 요구사항

- Windows
- Python 3.10 이상 (표준 라이브러리만 씁니다)

## 실행

```powershell
python tools/scan_games.py
python -m unittest discover -s tests
```

`scan_games.py`는 Steam과 Epic의 설치 정보, 창작마당 폴더, 게임별 모드 폴더를 읽어
`state/games.json`에 씁니다. 게임 파일은 읽기만 하고 바꾸지 않습니다.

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

## 창작마당 모드를 고칠 때

창작마당 폴더의 파일을 직접 고치면 Steam이 업데이트할 때 덮어씁니다.
그래서 게임의 로컬 모드 폴더로 복사한 뒤 사본을 고치고, 원래 구독은 끕니다.
