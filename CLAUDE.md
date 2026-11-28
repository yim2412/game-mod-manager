# 게임관리

Steam(대부분)·Epic 게임의 **창작마당 모드와 게임 자체 모드 폴더**를 Claude 가 관리·수정하는 작업 공간.
일부 게임은 나중에 `apps/` 에 전용 관리 프로그램을 만든다.

## 파일 구조

| 경로 | 역할 |
|---|---|
| `catalog.json` | 게임별 모드 지식(손으로 관리): 모드 폴더 위치, 로드 설정 파일, 메타 형식, **안티치트 금지 목록** |
| `tools/scan_games.py` | Steam·Epic 매니페스트와 창작마당·로컬 모드 폴더를 읽어 `state/games.json` 생성. 읽기 전용 |
| `tools/vdf.py` | Valve KeyValues(VDF/ACF) 파서 |
| `tests/test_scan.py` | 가짜 VDF·가짜 모드 폴더로 파서 검증 |
| `state/` | 스캔 결과. **git 제외**(이 PC 의 경로·목록) |
| `games/<slug>/` | 관리를 시작한 게임만: `README.md`(방식·기록·겪은 문제), 수정본 목록 |
| `dev/<모드>/` | 직접 만들거나 고치는 모드 소스 |
| `apps/<이름>/` | 나중에 만들 전용 프로그램 |

## 실행 / 스모크

```powershell
python tools/scan_games.py          # 스캔 + 요약, [OK]/[FAIL]
python -m unittest discover -s tests
```

## 이 PC 의 사실 (2026-11-28 실측)

- Steam: `C:\Program Files (x86)\Steam`, 라이브러리 1개. Epic: FM24 와 도구 2개.
- **문서 폴더가 `C:\Documents` 로 옮겨져 있다.** `%USERPROFILE%\Documents` 를 박으면 틀린다 →
  스캐너는 `SHGetFolderPathW(CSIDL_PERSONAL)` 로 읽는다.
- Klei(ONI·DST) 창작마당 항목은 `<숫자>_legacy.bin`(zip) 한 파일이다. ONI 는 `mod.yaml` 에
  이름이 없고(`staticID` 만) 이름은 `mods/mods.json` 의 `label.title` 에만 있다.
- DST 설치 폴더 `mods/workshop-<id>` 는 창작마당 모드의 풀린 사본이다.

## 작업 규칙

- **안티치트 목록(`catalog.json` → `anticheat_no_mods`) 게임은 파일을 건드리지 않는다.** 계정 정지 위험.
- **창작마당 폴더(`steamapps/workshop/content/`) 안 파일을 직접 고치지 않는다.** Steam 이 업데이트·검증 때
  말없이 덮어쓴다. 수정은 로컬 모드 폴더로 복사한 사본에서 하고, 원본 구독은 끈다. 원본 ID 를 사본 기록에 남긴다.
- 게임 파일·모드 설정을 바꾸기 전에 `%APPDATA%\게임관리\backups\<slug>\<날짜>\` 에 백업하고 `games/<slug>/README.md` 에 적는다.
- 게임이 **켜져 있을 때** 모드 설정 파일을 쓰지 않는다. 종료 시 게임이 덮어쓴다.
- 새 게임을 관리 대상으로 넣을 때는 `catalog.json` 에 항목을 추가하고 `scan_games.py` 를 다시 돌린다.
  메타 형식이 새로우면 `META_FILES` 와 테스트에 한 줄씩 추가한다.

## 나중에 (필요가 생기면 도입)

| 항목 | 도입 조건 |
|---|---|
| 게임별 전용 관리 프로그램 (`apps/`) | 같은 게임에서 같은 손작업(로드 순서 정리·프로필 전환 등)을 세 번 넘게 반복할 때 |
| 모드 활성 상태 읽기 (ModsConfig.xml·mods.json·modsettings.lua 등) | 그 게임의 정리를 실제로 시작할 때, 게임별로 |
| 창작마당 이름·업데이트 조회 (Steam Web API) | 로컬 메타에 이름이 없는 항목이 관리에 걸릴 때. 키가 필요하고 캐시 우선 |
| 원격 저장소 | 남과 공유하거나 다른 PC 에서 이어 할 때 |
