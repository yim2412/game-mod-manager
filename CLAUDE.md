# 게임관리

Steam(대부분)·Epic 게임의 **창작마당 모드와 게임 자체 모드 폴더**를 Claude 가 관리·수정하는 작업 공간.
일부 게임은 나중에 `apps/` 에 전용 관리 프로그램을 만든다.

## 파일 구조

| 경로 | 역할 |
|---|---|
| `catalog.json` | 게임별 모드 지식(손으로 관리): 모드 폴더, 실행 파일(`exe`), 백업 대상(`config_files`·`save_dirs`), 메타 형식, **안티치트 금지 목록** |
| `tools/gm.py` | 명령 입구: `backup` `backups` `restore` `prune` `fork` `link` `unlink` `status` |
| `tools/scan_games.py` | Steam·Epic 매니페스트와 창작마당·로컬 모드 폴더·수정본을 읽어 `state/games.json` 생성. 읽기 전용 |
| `tools/vdf.py` | Valve KeyValues(VDF/ACF) 파서 |
| `tools/core/settings.py` | 조정할 상수(백업 보관 수 등)는 여기에만 |
| `tools/core/paths.py` | 문서 폴더·Steam·앱 데이터(`%APPDATA%\게임관리`, 테스트는 `GAMEMGR_HOME`) |
| `tools/core/catalog.py` | catalog.json 을 `Game` 으로 (slug·appid 둘 다로 찾기) |
| `tools/core/backup.py` | 백업 만들기·sha256 검증·복원(미리 보기 기본, 복원 전 자동 백업)·정리. 링크는 따라가지 않는다 |
| `tools/core/running.py` | 게임 실행 여부 (`tasklist`, OEM 코드페이지) |
| `tools/core/adapter.py` | 어댑터 틀 `GameAdapter` · `Mod` · `State`. `write_state()` 순서 고정: 실행 중 거부 → 백업 → 쓰기 → 재확인 |
| `tools/core/fork.py` | 수정본 복사(`FORK.json`)·junction 걸기/풀기·원본이 더 새로운지 |
| `tests/test_scan.py` | 가짜 VDF·가짜 모드 폴더로 스캐너 검증 |
| `tests/test_core.py` | 임시 폴더로 공통 틀·gm 명령 검증. 실제 `%APPDATA%`·게임을 건드리지 않는다 |
| `state/` | 스캔 결과. **git 제외**(이 PC 의 경로·목록) |
| `games/<slug>/` | 관리를 시작한 게임만: `README.md`(방식·기록·겪은 문제), 수정본 목록 |
| `dev/<모드>/` | 직접 만들거나 고치는 모드 소스 |
| `apps/<이름>/` | 나중에 만들 전용 프로그램 |

## 실행 / 스모크

```powershell
python tools/scan_games.py          # 스캔 + 요약, [OK]/[FAIL]
python tools/gm.py status rimworld   # 실행 여부·백업 대상 존재·백업/수정본 수
python -m unittest discover -s tests
node ~/.claude/tools/mutate.js       # .mutate.json 대로 조건 변이. 73개 1분 35초(2026-11-29 실측)
                                     # 몇 분을 넘기면 무한 루프 변이다 — 끝난 뒤 남은 python 이 없는지 본다(아래)
                                     # 못 잡는 3개(gm.py:53·70, scan_games.py:248)는 출력 전용이라 일부러 둔다
                                     # 남은 시간 표시는 믿지 않는다 — 변이마다 테스트 길이가 크게 달라 평균이 틀린다
```

- **변이 측정이 고아 프로세스를 남겼다(2026-11-29).** `vdf._tokens` 의 따옴표 없는 토큰 분기가 한 글자도 못 읽으면
  위치가 안 움직여 무한 루프였다. 변이 2건이 매번 거기 빠졌고, `mutate.js` 는 10분 뒤 셸만 끊어 python 이 남았다 —
  측정 한 번에 20분, 고아 8개가 CPU 를 계속 먹었다. 사용자가 *"아직도 하는 중이야?"* 를 묻고서야 찾았다.
  이제 진행이 없으면 `ValueError`. **루프를 새로 쓰면 매 바퀴 진행하는지 본다.**
- `junction` 대상은 `os.readlink` 가 `\\?\C:\...` 로 돌려준다 → 비교할 때는 `fork.link_target()` 을 쓴다(그대로 비교해 같은 링크를 "다른 곳"으로 판정했었다).

## 이 PC 의 사실 (2026-11-28 실측)

- Steam: `C:\Program Files (x86)\Steam`, 라이브러리 1개. Epic: FM24 와 도구 2개.
- **문서 폴더가 `C:\Documents` 로 옮겨져 있다.** `%USERPROFILE%\Documents` 를 박으면 틀린다 →
  스캐너는 `SHGetFolderPathW(CSIDL_PERSONAL)` 로 읽는다.
- Klei(ONI·DST) 창작마당 항목은 `<숫자>_legacy.bin`(zip) 한 파일이다. ONI 는 `mod.yaml` 에
  이름이 없고(`staticID` 만) 이름은 `mods/mods.json` 의 `label.title` 에만 있다.
- DST 설치 폴더 `mods/workshop-<id>` 는 창작마당 모드의 풀린 사본이다.
- RimWorld(2026-11-29): 게임 1.6.4871, DLC 없음, **켜진 모드는 본편뿐**(구독 76개는 받아만 둠). 76개 모두 1.6 지원,
  의존 모드 누락 0, 서로 충돌 0. Faster Biosculpter Pod 만 Ideology DLC 가 필요해 못 쓴다.

## 관리 방식 (2026-11-29 사용자와 합의)

**1. 기준은 게임 쪽 파일이다.** 게임이 실제로 읽는 설정 파일(ModsConfig.xml·mods.json 등)이 진실이고, 저장소에는
바꾸기 전후 스냅샷과 기록만 둔다. 저장소 내용을 게임에 "맞춰 넣는" 방식은 쓰지 않는다 — 사용자가 게임 안
모드 화면에서도 바꾸므로, 그러면 그 변경을 도구가 지운다. 모드 조합을 자주 바꾸게 되면 그때 **프로필**(이름 붙인
묶음)만 저장소에 추가한다.

**2. 수정본은 저장소 `dev/<slug>/<모드>/` 에 두고, 게임 로컬 모드 폴더에는 junction 을 건다.**
- 창작마당 폴더(`steamapps/workshop/content/`) 안 파일은 **직접 고치지 않는다.** Steam 이 업데이트·검증 때 말없이 덮어쓴다.
- 사본을 만들 때 원본 창작마당 ID·원본 업데이트 시각을 기록한다. 원본이 그 뒤 업데이트되면 스캐너가
  "수정본이 원본보다 오래됨" 을 알린다. 합치기는 자동으로 하지 않는다.
- 같은 모드가 원본과 사본으로 둘 다 켜지지 않게, 사본을 쓰면 원본 구독은 끈다.
- **남의 모드 파일이 저장소에 들어간다 → 원격은 비공개로만.** 공개할 수 있는 것은 자작 모드뿐이다.

**3. 모드 상태를 바꿀 때는 설정 파일과 세이브를 함께 백업한다.** 모드를 빼거나 순서를 바꿔 세이브가 깨지면
설정만 되돌려서는 복구되지 않는다. 위치는 `%APPDATA%\게임관리\backups\<slug>\<시각>\`, 게임마다 최근 몇 개만 남긴다.
바꾼 내용과 이유는 `games/<slug>/README.md` 에 적는다.

**4. 게임별 차이는 어댑터로.** 공통 틀 하나에 게임마다 어댑터(목록 읽기·상태 읽기·상태 쓰기·모드 정보 읽기)를 붙인다.
나중의 전용 프로그램(`apps/`)도 이 어댑터를 그대로 쓴다. 어댑터는 **그 게임을 실제로 다룰 때** 하나씩 만든다.

## 작업 규칙

- **안티치트 목록(`catalog.json` → `anticheat_no_mods`) 게임은 파일을 건드리지 않는다.** 계정 정지 위험.
- 게임이 **켜져 있을 때** 모드 설정 파일을 쓰지 않는다. 종료 시 게임이 덮어쓴다.
- 새 게임을 관리 대상으로 넣을 때는 `catalog.json` 에 항목을 추가하고 `scan_games.py` 를 다시 돌린다.
  메타 형식이 새로우면 `META_FILES` 와 테스트에 한 줄씩 추가한다.

## 나중에 (필요가 생기면 도입)

| 항목 | 도입 조건 |
|---|---|
| 게임별 전용 관리 프로그램 (`apps/`) | 같은 게임에서 같은 손작업(로드 순서 정리·프로필 전환 등)을 세 번 넘게 반복할 때 |
| 모드 활성 상태 읽기 (ModsConfig.xml·mods.json·modsettings.lua 등) | 그 게임의 정리를 실제로 시작할 때, 게임별로 |
| 창작마당 이름·업데이트 조회 (Steam Web API) | 로컬 메타에 이름이 없는 항목이 관리에 걸릴 때. 키가 필요하고 캐시 우선 |
| 원격 저장소 (**비공개로만**) | 다른 PC 에서 이어 하거나 백업이 필요할 때 |
| 모드 프로필 (이름 붙인 묶음) | 한 게임에서 모드 조합을 바꿔 쓰는 일이 실제로 생길 때 |
