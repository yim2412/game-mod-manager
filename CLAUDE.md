# 게임관리

Steam(대부분)·Epic 게임의 **창작마당 모드와 게임 자체 모드 폴더**를 Claude 가 관리·수정하는 작업 공간이자,
모드를 켜고 끄는 프로그램(`apps/gamemgr`)의 저장소.

**공개 저장소다(2026-11-29 사용자 결정: GitHub 공개 배포, MIT).** 남이 받아 쓰는 프로그램이라 전역 규칙 9번의
"배포 전제" 조건이 충족됐다 — 버전·CHANGELOG·크래시 기록·라이선스 사본·릴리스 검사를 처음부터 둔다.
- **남의 모드 파일(수정본)은 저장소에 넣지 않는다** → `%APPDATA%\게임관리\dev\`(`paths.dev_root()`). `.gitignore` 에 `dev/`.
- 이 PC 의 사실(경로·설치 목록)은 이 문서와 커밋에 이미 공개돼 있다(피파와 같은 방식). 키·토큰·이메일은 절대 넣지 않는다.
- 공개 저장소 만들기·푸시·릴리스는 밖으로 나가는 일 — 사용자가 그 순간 확인한다. `release.py` 는 명령을 **출력만** 한다.

## 최종 목표 (2026-11-29 사용자)

> *"게임 관련된 수정이나 그런걸 너에게 맡기고, 프로그램을 제작해 그 프로그램을 통해 모드를 껐다 켜고,
> 새 버전이 나오면 찾아서 업데이트를 하며 수정할 수 있도록 만들고 싶어"*

| 기능 | 맡는 곳 |
|---|---|
| 모드 켜기·끄기·순서 | 게임별 어댑터 `read_state`/`write_state` → 프로그램이 그대로 부른다 |
| 새 버전 찾기 | 창작마당 원본은 Steam 이 받는다(구독 유지). 수정본은 원본이 더 새로운지 `fork.is_stale` |
| 업데이트 | 수정본에 원본의 새 변경을 합친다 — **기준(수정 전 원본)이 있어야 3-way 로 합칠 수 있다** |
| 수정 | Claude 가 `dev/` 사본에서. 프로그램은 상태·차이를 보여 준다 |

**프로그램은 `tools/core` 위의 화면일 뿐이다.** 판단·쓰기·백업은 전부 core·어댑터에 두고, 프로그램이 따로
파일을 쓰지 않는다 — 그래야 Claude 가 명령으로 하든 프로그램으로 하든 같은 안전장치를 지난다.

## 파일 구조

| 경로 | 역할 |
|---|---|
| `catalog.json` | 게임별 모드 지식(손으로 관리): 모드 폴더, 실행 파일(`exe`), 백업 대상(`config_files`·`save_dirs`), 메타 형식, **안티치트 금지 목록** |
| `tools/gm.py` | 명령 입구: `backup` `backups` `restore` `prune` `fork` `link` `unlink` `status` |
| `tools/scan_games.py` | Steam·Epic 매니페스트와 창작마당·로컬 모드 폴더·수정본을 읽어 `state/games.json` 생성. 읽기 전용 |
| `tools/vdf.py` | Valve KeyValues(VDF/ACF) 파서 |
| `tools/core/settings.py` | 조정할 상수(백업 보관 수 등)는 여기에만 |
| `tools/core/paths.py` | 문서 폴더·Steam 라이브러리(게임별 `steam_library_of`)·앱 데이터(`%APPDATA%\게임관리`, 테스트는 `GAMEMGR_HOME`)·수정본 자리 `dev_root()`. exe 는 안의 catalog 를, `GAMEMGR_REPO` 가 있으면 저장소 것을 |
| `tools/core/catalog.py` | catalog.json 을 `Game` 으로 (slug·appid 둘 다로 찾기) |
| `tools/core/backup.py` | 백업 만들기·sha256 검증·복원·정리. 복원은 잠금 → 실행 중 거부 → 검증 → 복원 전 자동 백업. SQLite 는 백업 API 로. 링크는 따라가지 않는다 |
| `tools/core/safeio.py` | **파일을 쓰는 곳은 전부 이걸 거친다.** 텍스트·일반 파일은 임시 파일 → `os.replace`, SQLite 는 `sqlite_tx`(트랜잭션)·`sqlite_snapshot`/`sqlite_restore`(백업 API) |
| `tools/core/lock.py` | 게임별 잠금 `game_lock(slug)`. 같은 스레드는 다시 들어갈 수 있다(쓰기 실패 → 그 안에서 복원) |
| `tools/core/journal.py` | 작업 기록 `%APPDATA%\게임관리\log.jsonl`. core 함수 안에서 남긴다 |
| `tools/core/running.py` | 게임 실행 여부 (`tasklist`, OEM 코드페이지) · `ensure_stopped` |
| `tools/core/adapter.py` | 어댑터 틀 `GameAdapter` · `Mod` · `State`. `write_state(new, reason, expected=)` 순서 고정: 잠금 → 실행 중 거부 → 읽은 뒤 바뀌었으면 거부 → 상태 파일 있는지 → 백업 → 쓰기 → 재확인 → 실패면 상태 파일만 되돌림 → 기록 |
| `tools/core/share.py` | **모드 공유 코드** `GMM1-<게임>.<본문>`: 만들기·읽기·계획(코드에 있는 것 켜기, 없는 것 끄기, 이 PC 에 없는 창작마당 번호)·`write_state` 로 적용. 항목 안 모드 일부만 켜졌으면 `번호/식별자` |
| `tools/core/steamugc.py` | **창작마당 자동 구독**: 게임에 깔린 `steam_api64.dll`(입구 `SteamAPI_SteamUGC_vNNN` 있는 것) 을 따로 띄운 worker 프로세스에서 그 게임 appid 로 열어 구독·받기 대기. 배포판은 같은 exe 를 `--steam-worker` 로 |
| `apps/gamemgr/theme.py` · `assets/` | **색·글꼴(맑은 고딕)·글씨 크기·모서리·여백은 여기에만**(어두운 테마). `apply(app)` 가 Fusion+팔레트+글꼴+QSS. QSS 에 글꼴 지정 금지(피파 78 ③). 표 칸 여백은 QSS `::item` 이 아니라 칸 너비로 — `::item` 규칙이 있으면 줄마다 준 배경(바꾼 줄 강조)이 안 보였다(실측). 그림은 `asset()`(배포판 `_MEIPASS/assets`) |
| `apps/gamemgr/gameart.py` · `widgets.BannerFrame` | **게임 그림 배너**: Steam `appcache\librarycache\<appid>\**\library_hero.jpg`·`logo.png` 를 읽기만(배포·저장소에 안 넣음). 강조색은 그림의 선명한 색을 밝기 범위로 맞춰 뽑는다(손으로 고른 빅토리아 3 진홍·림월드 연두는 게임과 무관했다 — 사용자 지적). 어두운 로고(문명 6)는 밝게 바꿔 그린다. 그림 없으면 `GAME_COLORS`. **창 테스트는 `gameart.load` 를 막아 둔다** — 가짜 게임이 문명 6 번호라 진짜 그림을 읽었다 |
| (게임별 테마) | `theme.palette(slug)` → `build_qss` → `apply_game(창, slug)`. **앱 전체가 아니라 창에만** 입힌다 — 앱 전체에 입히면 모든 위젯을 다시 그려 테스트가 17초 → 36초(실측). 게임이 바뀔 때만 입힌다. 밝은 강조색(금색·초록)은 진한 글자·진한 체크(`check_dark.svg`) |
| (창 크기) | 처음 `WINDOW_DEFAULT`(1600×900, 화면보다 크면 화면의 90%), 최소 `WINDOW_MIN`(1000×600), 끌 때 `window.json` 에 saveGeometry. 깨지면 기본 크기. 테스트의 가상 화면은 800×800 이라 폭이 줄어든다 — 높이로 잰다 |
| `tests/test_theme.py` | 색 숫자가 테마 밖에 없는지(검사기 자체도 먼저 잰다) · QSS 글꼴 없음 · 그림 파일과 spec 의 `assets` |
| `tools/core/kinds.py` | **모드 종류**(대표 하나): 직접 정한 것 `%APPDATA%\게임관리\kinds\<게임>.json` 이 자동(`어댑터.auto_kind`)보다 먼저. 종류 이름은 어댑터의 `KINDS`(보여 줄 차례). 어댑터 상태(`State`)·공유 코드·프리셋과 무관 |
| `tests/test_kinds.py` | 게임별 자동 분류(가짜 모드 파일)·저장·깨진 파일·gm 명령 (창은 `test_app_smoke`) |
| `tools/core/details.py` · `tools/adapters/{civ6,victoria3}_detail.py` | **모드 상세**: 어댑터 `details(m)` → `Detail`(만든이·추가/바꾸는 것·그 밖에·필요한 모드, 읽기만) · 써 넣은 한국어 설명 `Info`(`%APPDATA%\게임관리\descriptions\<게임>.json`, 쓸 때의 창작마당 업데이트 시각을 같이 적어 옛 판이면 알림). 문명 6 SQL 은 실행하지 않고 글로 읽는다 |
| `apps/gamemgr/detail_ui.py` | 목록 오른쪽 상세 칸. 남이 쓴 글이라 전부 escape. 읽기는 창이 작업 스레드에서(고르고 120ms 뒤, 한 번에 하나) |
| `tests/test_details.py` | 가짜 모드 파일로 두 게임 상세·설명 저장·gm 명령·상세 칸(창과 이어지는 것은 `test_app_smoke`) |
| `tools/core/presets.py` · `apps/gamemgr/preset_ui.py` | **프리셋** = 이름 + 공유 코드 + 저장 시각(`%APPDATA%\게임관리\presets\<게임>.json`, safeio). 적용은 코드 넣기 창을 프리셋 코드로 채워 연다(같은 안전장치). 깨진 파일은 덮어쓰기 전 `.json.broken` |
| `apps/gamemgr/order_ui.py` | **순서 바꾸기 창**(어댑터 `REORDER=True` 인 게임만, 지금은 빅토리아 3). 순서만 고르고 쓰기는 본 창의 [적용]. 놓기는 Qt 에 맡기지 않고 놓은 줄 번호만 받아 `model.move_ids` 로 계산해 다시 그린다. "옮긴 모드"는 번호가 밀린 것이 아니라 실제로 옮긴 것만(`model.moved_ids`) |
| `tests/test_order.py` | 옮기기 계산·전체 순서 쓰기(꺼진 모드 포함)·순서 창·본 창에서 적용까지. offscreen 은 진짜 끌기(QDrag)를 안 돌려 놓기 사건만 직접 넣어 잰다 |
| `tests/test_presets.py` | 저장·덮어쓰기·삭제·이름 규칙·다른 게임 코드·깨진 파일 (창은 `test_app_smoke`) |
| `apps/gamemgr/updatecheck.py` | **새 버전 확인**: GitHub 최신 릴리스 번호만 읽는다(하루 한 번, `update.json`). 실패는 UNKNOWN(최신이라 하지 않음). zip 배포라 자동 설치 없이 페이지만. 응답 속 주소가 우리 저장소가 아니면 열지 않는다. 시작 확인은 `main` 이 부른다(`--smoke` 는 안 부름 → 빌드가 인터넷에 안 나감) |
| `tests/test_updatecheck.py` | 버전 비교·응답 해석·하루 한 번·실패 조용히·깨진 기록 (가짜 fetcher, 실제 GitHub 안 부름) |
| `apps/gamemgr/make_icon.py` | 아이콘을 Qt 로 그린다(테마 색). 손으로 한 번 돌리고 `app_icon.ico` 를 커밋. 견본 png 는 git 제외 |
| `apps/gamemgr/share_ui.py` | 코드 넣기 창(코드 확인 → 없는 모드 받기 → 적용). 둘 다 작업 스레드, 도는 중엔 닫지 않음 |
| `tests/test_share.py` · `test_steamugc.py` | 공유 코드(가짜 모드·가짜 DB 두 게임) · 구독(가짜 Steam·가짜 시계·진짜 worker 프로세스에 쓸 수 없는 dll) |
| `tools/core/fork.py` | 수정본 복사(`FORK.json`)·**기준 원본 `dev/<slug>/.bases/<이름>/`**·junction 걸기/풀기·원본이 더 새로운지 |
| `tests/test_scan.py` | 가짜 VDF·가짜 모드 폴더로 스캐너 검증 |
| `tests/test_core.py` | 임시 폴더로 공통 틀·gm 명령 검증. 실제 `%APPDATA%`·게임을 건드리지 않는다 |
| `tests/test_safety.py` | 쓰기 안전장치. 장치마다 "막지 않았으면 일어났을 일"을 먼저 단언한다 |
| `tools/translate/paradox_yml.py` | Paradox 문구 파일 읽기·쓰기(BOM 벗기기·마지막 따옴표까지가 문구·깨진 줄은 건너뜀, 쓸 때 BOM) |
| `tools/translate/tokens.py` | 게임 기호 보호 ⟦n⟧ ↔ 복원. 하나라도 빠지거나 늘면 `TokenMismatch` → 그 문구는 안 쓴다 |
| `tools/translate/glossary.py` | 게임 공식 번역에서 (원문 언어, 한국어) 용어집. 원문 언어마다 따로(중국어 모드엔 중국어 용어집) · 캐시 |
| `tools/translate/memory.py` | 번역 기억(`%APPDATA%\게임관리\translations\<게임>\<모드>.json`). 원문 지문으로 바뀐 문구만 다시 |
| `tools/translate/engine.py` | 계획(묶음) → 보내기 → 기호 검사 → 저장(묶음마다). 하루 한도면 멈추고 이어하기, 잠깐 막힘은 기다렸다 다시 |
| `tools/translate/providers.py` | 번역기 공통 모양·프롬프트·답 읽기·`FakeProvider`(테스트) |
| `tools/translate/victoria3.py` | 빅토리아 3 모드 문구 읽기(한글 비율로 진짜 한국어 판단) · 번역 모드 쓰기(`mod\gamemgr_ko_<id>\…\korean\replace\`) |
| `tests/test_translate.py` | 위 전부. 가짜 번역기로 기호 누락·하루 한도·키 오류·멈춤·이어하기까지 |
| `tools/translate/civ6.py` | 문명 6 문구 읽기(XML `LocalizedText`/`BaseGameText`/`EnglishText`, 속성·자식 둘 다, SQL `INSERT`), 그 modinfo 가 부르는 파일만 · 깨진 문구 파일도 줄 단위로 읽음 · 번역 모드(`Mods\gamemgr_ko_<ModId>`, ModId 는 원본에서 uuid5, LoadOrder 10000) |
| `tests/test_civ6_text.py` | 위 전부 + 공식 용어집(문명 6) + 번역 상태 |
| `tools/translate/names.py` | **모드 이름을 한국어로 보기(사용자가 실제로 원한 것)**. 번역 기억 `Memory(<게임>, "_names")`(키=모드 id, 원문=지금 이름 → 이름이 바뀌면 다시), 문명 6 공식 DLC 는 게임 공식 한국어(태그) |
| `tests/test_names.py` | 이름 고르기(공식 태그를 실제로 찾은 것만 빼기)·공식 이름·이름 바뀜·이름 번역 작업 |
| `tools/translate/games.py` | 게임별 번역 규칙 표(모듈·기호·용어집·모드 경로 모양) — 화면과 명령이 같은 표 |
| `tools/translate/manual.py` | **대화로 번역**(사용자 PC: Claude Code 가 직접, API 결제 없음). 내보내기(문구마다 ⟦n⟧ → 원래 기호 표) · 가져오기(같은 기호 검사, 고쳐 넣기 가능) |
| `tools/translate/gemini.py` | Gemini(키는 헤더 `x-goog-api-key`, `generateContent`). 모델 이름을 박지 않고 목록에서 고름(flash-lite 최신 정식판) · 오류 → 사람 말(하루 한도/잠깐/키/모델) |
| `tools/translate/http.py` | 번역기 HTTP 한 곳(urllib, 새 패키지 없음). 오류 응답도 닫는다 |
| `tools/translate/config.py` | 번역 설정 `%APPDATA%\게임관리\translate.json` — 키는 암호문만 |
| `tools/core/secret.py` | Windows DPAPI 로 키 암호화(같은 PC·계정에서만 풀림) · `mask()` |
| `apps/gamemgr/translation.py` | 번역 화면의 논리: 모드별 번역 상태(`statuses`), 번역 작업 `Job`(미리 계산 → 실행 → 멈춰도 번역된 만큼 번역 모드 쓰기) |
| `apps/gamemgr/translate_ui.py` | 설정 → 번역 서비스 창(키·[연결 확인]·모델), 번역 진행 창(시작·멈춤·이어서). 네트워크는 `QThread` |
| `tests/test_app_translation.py` | 번역 상태·작업·두 창(가짜 번역기·가짜 통신). 번역 중 닫기는 묶음이 끝날 때까지 기다림 |
| `tests/test_gemini.py` · `test_no_secrets.py` | 가짜 통신·내 PC 안 임시 서버로 Gemini·HTTP 검증 · 저장소에 진짜 키 모양이 없는지(검사기 자체도 먼저 잰다) |
| `tools/adapters/__init__.py` | 어댑터 등록표 `REGISTRY`·`get(game)`. gm.py 와 프로그램은 여기서만 찾는다 |
| `tools/adapters/civ6.py` | 문명 6 (`Mods.sqlite` 의 선택된 모드 구성) |
| `tools/adapters/victoria3.py` | 빅토리아 3 (런처 플레이셋 DB + `content_load.json`, 로드 순서 유지) |
| `tools/adapters/rimworld.py` | 림월드(`ModsConfig.xml` 의 `<activeMods>` 순서, 모드 정보는 각 `About/About.xml`). `<activeMods>` 부분만 바꿔 BOM·CRLF·다른 칸을 그대로 둔다. 본편은 못 끈다(맨 앞 고정은 안 함 — Harmony 가 본편 앞). 켤 때 자리는 loadAfter/loadBefore 를 지키는 안정 위상 정렬(`sort_load_order`). 주의 칸: 필요한 모드 없음·꺼짐, 판 미지원, 충돌, 순서 |
| `tests/test_rimworld.py` | 가짜 게임 폴더·진짜 모양 ModsConfig 로 읽기·쓰기·형식 보존·본편 보호·정렬·순환·`_steam` 중복·공유 코드 순서 |
| `tests/test_victoria3.py` | 가짜 런처 DB·`content_load.json` 으로 어댑터 검증 |
| `tests/test_civ6.py` | 진짜와 같은 표 구조의 가짜 `Mods.sqlite`(ID·이름은 지어냄)로 어댑터·gm 명령 검증 |
| `tests/test_encoding_lint.py` | `encoding` 없는 `open`·`read_text`·`subprocess(text=True)` 를 AST 로 찾아 실패시킨다 |
| `state/` | 스캔 결과. **git 제외**(이 PC 의 경로·목록) |
| `games/<slug>/` | 관리를 시작한 게임만: `README.md`(방식·기록·겪은 문제), 수정본 목록 |
| `apps/gamemgr/version.py` | 버전·공개 주소·릴리스 첨부 이름(영문) — 한 곳에만 |
| `apps/gamemgr/notice.py` | 이용 안내·오픈소스 고지(`THIRD_PARTY`)·라이선스 파일 목록·처음 실행 안내 1회 |
| `tools/release.py` | 배포판: 빌드 → exe 스모크 → 라이선스 원문 확인 → 개인정보 검사(대조 먼저) → zip → `gh release` 명령 **출력만** |
| `LICENSE` · `licenses/` · `CHANGELOG.md` | MIT · PySide6 용 LGPL/GPL 원문(휠에는 상용 안내문만 있다) · 바뀐 점(버전마다) |
| `apps/gamemgr/model.py` | 프로그램의 화면 없는 논리: 고른 것·바뀔 것·적용(`write_state`)·오류 문구 표(`human_error`). **테스트는 여기를 잰다** |
| `apps/gamemgr/window.py` | 창(모드·백업·기록 탭). 파일을 직접 쓰지 않는다 — `model`·`backup.restore` 만, 작업 스레드에서 |
| `apps/gamemgr/workers.py` | 한 번에 하나만 도는 작업 스레드. 쓰는 중엔 창을 닫지 않고 끝날 때까지 기다린다 |
| `apps/gamemgr/main.py` | 시작점·크래시 기록(`%APPDATA%\게임관리\crash.log`)·`--smoke <파일>`(빌드한 exe 확인용, 읽기만) |
| `게임관리.spec` · `tools/build_app.py` | exe 빌드(onedir, `dist/게임관리/`) → exe 스모크 → 저장소 폴더의 `게임관리.lnk` 갱신(사용자가 바탕화면에서 옮겨 둔 것, git 제외 — 바탕화면에 새로 만들지 않는다). **`.venv` 파이썬으로만** |
| `tests/test_app_main.py` | 시작점 `main.py`: `--smoke`·구독 worker 로 갈라지는 자리(배포판만 쓰는 길), exe 확인의 종료 코드, 크래시 기록 |
| `tests/gui_subset.py` | 창 코드를 쓰는 테스트만 빠른 것부터(약 10초). 창 코드 변이 측정용 |
| `tests/test_app_model.py` · `test_app_smoke.py` | 논리 검증 · 창을 offscreen 으로 띄워 체크→적용→되돌리기(마우스 자동화 없음, 확인 창은 대답을 미리 정함) |

## 실행 / 스모크

```powershell
python tools/scan_games.py          # 스캔 + 요약, [OK]/[FAIL]
python tools/gm.py status rimworld   # 실행 여부·백업 대상 존재·백업/수정본 수
python tools/gm.py log               # 최근 변경 기록(무엇을 언제 왜)
python -m unittest discover -s tests
python tools/gm.py mods civ6         # 모드 목록과 켜짐/꺼짐/미정. enable/disable 은 기본 미리 보기, --yes 로 실제
python tools/gm.py kinds civ6 [종류] · kind-set civ6 <종류|자동> <ID...> · kinds-import civ6 <종류.json>   # {번호: 종류} 한 번에
python tools/gm.py info victoria3 <ID> [--all] · info-todo victoria3 · info-import victoria3 <설명.json>   # 모드 상세 · 설명 없는 모드 · 설명 넣기
python tools/gm.py share-export civ6 # 지금 켜진 모드 → 공유 코드 한 줄
python tools/gm.py share-import civ6 <코드> [--yes] [--subscribe]   # 미리 보기 · 적용 · 없는 모드 구독
python tools/gm.py preset-list civ6 · preset-save civ6 <이름> · preset-apply civ6 <이름> [--yes] · preset-delete civ6 <이름>
python tools/gm.py subscribe civ6 <번호...> --yes                   # 창작마당 구독해 받기(Steam 계정에 남는다)
python tools/gm.py names-export civ6 # 한국어 이름이 없는 모드 이름 → …\translations\civ6\_names.todo.json (대화로 번역)
python tools/gm.py names-import civ6 <이름.json>   # {모드 id: 한국어 이름} → 목록에 한국어로 보인다
python tools/gm.py tr-list victoria3 # 번역이 필요한 모드(켜진 다른 한국어 번역 모드가 주는 키는 뺀 수)
python tools/gm.py tr-export victoria3 <ID> [--limit N --offset N] [--redo]   # 대화로 번역할 문구 → %APPDATA%\게임관리\translations\…\<모드>.todo.json
python tools/gm.py tr-import victoria3 <ID> <번역.json>   # {키: 번역} → 기호 검사 → 번역 기억 → 번역 모드 쓰기
.venv\Scripts\python.exe apps\gamemgr\main.py     # 프로그램(개발 실행)
.venv\Scripts\python.exe tools\build_app.py       # exe 빌드 → exe 스모크 → 폴더 안 바로가기 갱신. 프로그램을 고치면 매번
node ~/.claude/tools/mutate.js       # .mutate.json 대로 조건 변이. 프로그램 창 테스트가 붙은 뒤 전체 약 30분(2026-11-29 14:12~14:42).
                                     # 고친 파일만 재려면 --files "apps/gamemgr/window.py,apps/gamemgr/model.py" (38개 약 9분, 35개 잡힘)
                                     # 공개 준비 파일(release.py·notice.py·paths.py·catalog.py) 24개 중 23개, 약 3분. 남은 release.py:39 는 동치
                                     # 창 코드 14개 파일 전수(2027-01-01): 대상 163, 못 잡음 5 → 테스트를 채워 2(시간 초과 0, 사본 8조각으로 5분).
                                     # 남은 2개(main.py:15·model.py:16 의 sys.path 중복 방지)는 동치라 둔다
                                     # 창 코드만 잴 때: --test 를 tests/gui_subset.py 로, pool.js 로 사본 폴더에서 --shard k/8. .venv 는 원본 것을 절대 경로로
                                     # 몇 분을 넘기면 무한 루프 변이다 — 끝난 뒤 남은 python 이 없는지 본다(아래)
                                     # 못 잡는 3개(gm.py 의 출력 분기 둘, scan_games.py:248)는 출력 전용이라 일부러 둔다
                                     # 남은 시간 표시는 믿지 않는다 — 변이마다 테스트 길이가 크게 달라 평균이 틀린다
```

- **변이 측정이 고아 프로세스를 남겼다(2026-11-29).** `vdf._tokens` 의 따옴표 없는 토큰 분기가 한 글자도 못 읽으면
  위치가 안 움직여 무한 루프였다. 변이 2건이 매번 거기 빠졌고, `mutate.js` 는 10분 뒤 셸만 끊어 python 이 남았다 —
  측정 한 번에 20분, 고아 8개가 CPU 를 계속 먹었다. 사용자가 *"아직도 하는 중이야?"* 를 묻고서야 찾았다.
  이제 진행이 없으면 `ValueError`. **루프를 새로 쓰면 매 바퀴 진행하는지 본다.**
- **어댑터 규칙(2026-11-29 묶음 1).** 상태 파일은 `safeio` 로만 쓴다. `State.extra` 에는 모드와 상관없이 바뀌는 값
  (런처의 `syncedOn` 같은 것)을 넣지 않는다 — 넣으면 "읽은 뒤 바뀜" 거부가 잘못 걸린다. `state_files()` 에 쓸 파일을 빠짐없이 적는다.
- **SQLite 를 파일째 바꿔 끼우지 않는다.** 문명 6(`Mods.sqlite`)·빅토리아 3(`launcher-v2.sqlite`) 이 SQLite 다. 런처가 열어 둔
  DB 를 `os.replace` 하면 저널과 어긋난다. 그리고 `sqlite3.connect` 는 없는 경로에 빈 DB 를 만든다 → `safeio` 가 막는다.
- **변이 측정 중에는 `tools/` 를 고치지 않는다.** 도구가 소스를 제자리에서 바꾸며 돈다.
- **변이가 테스트를 진짜 `%APPDATA%` 로 새게 했다(2026-11-29).** `paths.app_home()` 의 `if override:` 를 뒤집은 변이가 돌 때
  테스트가 진짜 폴더에 백업 107개·기록 76줄을 썼다(어제 만든 진짜 `rimworld` 백업은 무사). 이제 `tests/test_core.Tmp.setUp` 이
  경로가 임시 폴더 안인지 먼저 보고, 아니면 아무것도 쓰기 전에 멈춘다. **테스트 slug 는 진짜 게임 이름(`civ6` 등)을 쓰지 않는다** —
  새면 진짜 백업을 `prune` 할 수 있다.
- **CP949 콘솔은 줄표(—)를 못 찍는다.** `gm.py log` 가 그 한 글자로 죽었다. 입구(`__main__`)에서 `errors="replace"`.
- `junction` 대상은 `os.readlink` 가 `\\?\C:\...` 로 돌려준다 → 비교할 때는 `fork.link_target()` 을 쓴다(그대로 비교해 같은 링크를 "다른 곳"으로 판정했었다).

## 이 PC 의 사실 (2026-11-28 실측)

- Steam: `C:\Program Files (x86)\Steam`, 라이브러리 1개. Epic: FM24 와 도구 2개.
- **문서 폴더가 `C:\Documents` 로 옮겨져 있다.** `%USERPROFILE%\Documents` 를 박으면 틀린다 →
  스캐너는 `SHGetFolderPathW(CSIDL_PERSONAL)` 로 읽는다.
- Klei(ONI·DST) 창작마당 항목은 `<숫자>_legacy.bin`(zip) 한 파일이다. ONI 는 `mod.yaml` 에
  이름이 없고(`staticID` 만) 이름은 `mods/mods.json` 의 `label.title` 에만 있다.
- DST 설치 폴더 `mods/workshop-<id>` 는 창작마당 모드의 풀린 사본이다.
- **2026-11-30 사용자 결정: Don't Starve Together · Darkest Dungeon · MECCHA CHAMELEON · Wallpaper Engine 은 이 프로젝트에서 뺀다**(catalog 에서 지움). 위 DST 사실은 그때 잰 기록이라 남긴다.
- RimWorld(2026-11-29): 게임 1.6.4871, DLC 없음, **켜진 모드는 본편뿐**(구독 76개는 받아만 둠). 76개 모두 1.6 지원,
  의존 모드 누락 0, 서로 충돌 0. Faster Biosculpter Pod 만 Ideology DLC 가 필요해 못 쓴다.

## 관리 방식 (2026-11-29 사용자와 합의)

**1. 기준은 게임 쪽 파일이다.** 게임이 실제로 읽는 설정 파일(ModsConfig.xml·mods.json 등)이 진실이고, 저장소에는
바꾸기 전후 스냅샷과 기록만 둔다. 저장소 내용을 게임에 "맞춰 넣는" 방식은 쓰지 않는다 — 사용자가 게임 안
모드 화면에서도 바꾸므로, 그러면 그 변경을 도구가 지운다. 모드 조합을 자주 바꾸게 되면 그때 **프로필**(이름 붙인
묶음)만 저장소에 추가한다.

**2. 수정본은 `%APPDATA%\게임관리\dev\<slug>\<모드>\` 에 두고, 게임 로컬 모드 폴더에는 junction 을 건다.**
(처음엔 저장소 `dev/` 였다 — 저장소를 공개하기로 해 2026-11-29 밖으로 옮겼다. 그때 수정본은 0개였다.)
- 창작마당 폴더(`steamapps/workshop/content/`) 안 파일은 **직접 고치지 않는다.** Steam 이 업데이트·검증 때 말없이 덮어쓴다.
- 사본을 만들 때 원본 창작마당 ID·원본 업데이트 시각을 기록한다. 원본이 그 뒤 업데이트되면 스캐너가
  "수정본이 원본보다 오래됨" 을 알린다. 합치기는 자동으로 하지 않는다.
- **원본 구독은 유지하고, 게임 안에서 원본을 끄고 수정본만 켠다**(2026-11-29 변경). 처음엔 "원본 구독을 끈다" 였는데,
  끄면 Steam 이 원본을 안 받아 **업데이트 감지가 불가능**했다(구현하다 발견). Steam 웹 API 조회 안은 외부 호출·캐시가
  새로 필요한데 얻는 것이 같아 기각.
- 같은 ID 의 모드가 둘이면 충돌하는 게임(RimWorld `packageId` 등)은 **수정본 ID 를 바꾼다**(예: 끝에 `.fork`). 게임별로 어댑터가 맡는다.
- **남의 모드 파일은 공개 저장소에 들어가면 안 된다.** 수정본을 버전 관리하고 싶어지면 `%APPDATA%\게임관리\dev` 를 따로 비공개 저장소로.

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

## 게임별 사실 (어댑터가 기대는 것, 실측)

**문명 6** (2026-11-29): `%LOCALAPPDATA%\Firaxis Games\Sid Meier's Civilization VI\Mods.sqlite`(문서 폴더가 아니다 — catalog 가 틀렸었다).
모드 195개(공식 42·창작마당 153). 켜짐은 '모드 구성'(`ModGroups`) 마다 `ModGroupItems.Disabled`, 게임이 쓰는 건 `Selected=1` 하나.
`Enabled` 열은 없다. 어느 구성에도 없는 모드(새로 받은 것)는 **미정** — 켤 때만 항목을 만들고 끌 때는 그대로 둔다(게임이 정한다).
로드 순서는 사용자가 안 정한다 → 정렬해 비교. 공식 DLC 이름은 이 DB 에 번역이 없어 `LOC_` 태그를 다듬어 보여 준다.
복사본에서 끄기·켜기 각각 `ModGroupItems` 1줄만 바뀌고, 되켜면 27개 표 전체가 처음과 같았다.

**문명 6 진짜 파일 검증 (2026-11-29 15:30~15:41, Claude 가 게임을 켜고 확인):** "What Did I Promise?"(UI 모드, 세이브 영향 없음)를
프로그램과 같은 길(`model.GameView.apply`)로 끄기 → 게임 실행 → 다시 켜기 → 게임 실행, 지금은 원래대로 켜져 있다.
- **게임은 시작할 때 `Mods.sqlite` 를 다시 쓰지만(15:34:27) 우리가 쓴 켜짐/꺼짐은 그대로 남았다.** 정상 종료 뒤에도 같다.
  Enhanced Mod Manager(이 PC 에 깔린 모드 화면 교체 모드)도 덮어쓰지 않았다. 선택된 구성 `LOC_FF16_AUTO_LASTUSEDMODS` = 화면의 "자동: 최근 사용한 콘텐츠".
- **확인은 로그로 한다:** `Logs\Modding.log` 의 마지막 `Target Mods`·`Enabled Mods (in no particular order):` 목록(메인 메뉴 도달 시)에
  모드 ID 가 있는지. 끈 뒤 189개·없음, 켠 뒤 190개·있음. 로그는 게임이 시작할 때 지우고 새로 쓴다.
- **"기록 없음"(어느 구성에도 없는 모드)은 게임에서 꺼짐이다** — 모드 화면 '비활성화 콘텐츠'에 Show Yields·Wat Arun 이 있었다.
  Julius Caesar·Scout Cat(DLC)은 화면에 아예 안 나온다(없는 DLC 로 보인다. Tutorial 도 안 나온다). 그래서 프로그램·gm 은 "꺼짐*" 으로 보여 준다.
- 게임 켜기: `steam://rungameid/289070`(DX12 판이 뜬다). 실행 파일을 직접 띄웠을 때는 `SetupGraphics` 직후 꺼졌다(원인 모름, 덤프 없음).
- 화면 조작: 메인 메뉴 전에는 캡처가 회색. 클릭은 `SetCursorPos` 만으로는 안 먹고 **실제 이동 신호(`mouse_event` 0x8001 절대좌표)** 를
  보내야 했다. 창을 앞으로 가져온 뒤(Alt+`SetForegroundWindow`). 모드 화면에 있을 때는 `taskkill`(WM_CLOSE)에 안 꺼졌고,
  메인 메뉴의 종료 확인 창을 눌러 껐다.

**빅토리아 3** (2026-11-29): 기준은 런처 DB `launcher-v2.sqlite` 의 활성 플레이셋(`playsets.isActive=1`, 지금 1개 `1231232`,
동기화 대상 아님 `syncState=NOT_ELIGIBLE`) `playsets_mods(enabled, position)`. 게임이 실제로 읽는 건 `content_load.json`
(한 줄·공백 없음·BOM 없음, `enabledMods` 외에 `disabledDLC`·`enabledUGC`). **런처는 켜질 때마다** DB 에서 JSON 을 다시 만든다(실측).
- **순서 쓰기 둘(2027-01-01):** `State.active` 만 주면 꺼진 모드는 자리를 지키고(공유 코드), `with_order` 로 만든 상태(`extra["want_order"]`)는
  꺼진 모드까지 그 순서로 쓴다. 꺼진 것만 옮기면 켜진 순서는 그대로라 재확인(`written`)이 전체 순서도 본다.
  진짜 DB 복사본에서 두 개를 옮겼다 되돌리니 표 전체가 처음과 같았다. 진짜 파일에는 아직 안 썼다.
- `content_load.json` 은 줄바꿈·들여쓰기가 있는 모양일 때도 있다(지금 파일이 그렇다, 3,586바이트). 우리는 한 줄로 쓴다. 비교는 내용으로 한다.
- **로드 순서가 뜻이 있다.** 꺼진 모드를 켜면 원래 자리에서 켠다(공통 `with_changes` 는 맨 뒤에 붙여서 어댑터가 덮어쓴다).
- 런처: Steam 으로 켜면 게임 폴더 `dowser.exe` 가 먼저 뜨고 몇 초 뒤 `Paradox Launcher.exe`(여러 개, Electron)가 뜬다 — **둘 다 실측으로 확인**.
  `taskkill`(WM_CLOSE)로 닫힌다(하나는 "강제로만" 이라 거부하지만 나머지가 닫히며 같이 끝났다).
- 복사본에서 끄기는 `playsets_mods` 1줄만 바뀌고, 되켜면 DB 표 전체가 처음과 같았다.

**빅토리아 3 진짜 파일 검증 (2026-11-29 16:46~16:49, Claude 가 런처를 켜고 확인):** "Visible Pop Needs"(18번째)를 프로그램과 같은 길로
끄기 → 런처 켜기 → 다시 켜기 → 런처 켜기. 지금은 원래대로 켜져 있다(켜짐 32).
- **런처가 켜진 동안 쓰기를 거부했다**(`gm.py disable … --yes` → `[FAIL] 실행 중(Paradox Launcher.exe)`). 파일은 우리 대신 런처가 바꿨다.
- 끈 뒤 런처가 다시 만든 JSON 은 31개·시험 모드 없음, 켠 뒤에는 32개·켜진 것 중 15번째(원래 자리). 런처가 만든 순서 = DB 의 켜진 순서.
- **SRB+T&R Compatch 어긋남은 낡은 JSON 이었다.** 런처를 켜자마자 런처가 스스로 이 모드를 넣어 32개로 다시 만들었다 — 켜는 게 맞았다.
  그 전까지는 8월 16일 마지막 실행 뒤 JSON 이 갱신되지 않은 채였다. 어댑터가 DB 기준으로 JSON 을 쓰는 것이 런처와 같은 동작이다.
- 게임 본체는 켜지 않았다(런처가 만든 JSON 이 게임이 읽는 파일 그 자체라 거기서 판단했다). 세이브는 건드리지 않았다.

**창작마당 자동 구독 실측 (2026-11-29, 사용자 허락):** 배포판 exe 의 worker(`게임관리.exe --steam-worker 529340 <dll> <번호>`)로
빅토리아 3 "Dense Market Details"(2881762225, 473KB) 를 구독 → **2.3초 만에 설치됨** → 바로 구독 해제(상태 5 → 4). 받은 폴더는 Steam 이 나중에 지운다.
- 상태 값 흐름: 40(받기 대기+업데이트 필요) → 41(+구독) → 57(+받는 중, 크기 473,552) → 설치됨. `GetItemState` 의 1=구독·4=설치·8/16/32=바쁨.
- dll: 문명 6 은 `Base\Binaries\Win64Steam` 의 것이 옛 판(입구 없음)이고 `LaunchPad` 의 것은 새 판(v016)이다. 빅토리아 3 `binaries` 는 v016.
- worker 의 stderr 에 Steam 이 **계정 SteamID 를 찍는다** → 부모는 stderr 를 버린다(DEVNULL). 로그·커밋에 옮기지 않는다.
- **받은 모드가 목록에 뜨는 때(2027-01-01, 빅토리아 3, 같은 모드로):** 받기만 하면 목록에 없고(DB 그대로), 런처를 켜면 몇 초 안에 뜬다.
  **런처는 새 모드를 켜진 상태로 플레이셋 맨 뒤에 넣는다.** 구독을 풀어도 폴더가 남아 있는 동안은 계속 켜 두고, 폴더가 없어지면
  `content_load.json` 에서는 빠지지만 DB 에는 켜진 줄이 남는다 → 시험 뒤에는 구독 해제만으로 안 돌아오니 직전 백업으로 복원한다.
- 측정 중에는 소스가 바뀌므로 실제 확인은 빌드해 둔 exe 로 했다(배포판 길 그대로).

**림월드** (2026-11-29, 게임은 켜지 않음): 상태 파일 `%USERPROFILE%\AppData\LocalLow\Ludeon Studios\RimWorld by Ludeon Studios\Config\ModsConfig.xml`
(UTF-8 BOM · CRLF · 마지막 줄바꿈 없음 · 들여쓰기 2칸, `<activeMods>` 에 소문자 packageId, 지금 본편 하나). 모드 77개 = 본편 1 + 창작마당 76, DLC 없음.
- 진짜 파일 **복사본**에 켜기 → 끄기를 하면 바이트까지 처음과 같았다.
- 처음엔 "본편은 맨 앞" 으로 정했는데 진짜 Harmony 가 `loadBefore Ludeon.RimWorld` 라 주의가 떴다 → 맨 앞 고정을 빼고 About 의 앞뒤를 따른다.
- 공유 코드가 공식 모드를 순서 없이 담아, 받는 쪽에서 본편이 맨 뒤로 밀렸다(테스트로 발견) → 순서 있는 게임은 켜진 공식 모드도 자리째 담는다.
- 실제 주의: Faster Biosculpter Pod → Ideology DLC 없음, Allow Tool → HugsLib 필요(켤 때).
- **진짜 파일 첫 쓰기(2026-12-31, 사용자 허락):** Harmony 켜기 → 본편 앞(첫 줄)에 들어감 → 끄기 → 파일 sha256 이 처음과 같음(202바이트).
- **게임을 켜서 확인(2027-01-01, 게임 1.7.5041):** Harmony 를 켜고 게임을 띄우니 `ModsConfig.xml` 이 바이트까지 그대로였고 로그에 Harmony 가
  불려 온 기록이 있다(모드 화면은 눈으로 안 봤다). 끄면 켜기 직전과 sha256 이 같다. 세이브 8개 그대로.
- **게임 판이 오른 뒤 첫 실행이면 게임이 모드 목록을 비운다**(1.6 → 1.7 실측, 로그 `Mods config data is from version … Resetting.`). 그래서 게임 폴더
  `Version.txt` 와 설정의 판이 다르면 쓰기를 거부하고 본편 줄에 주의를 띄운다. 앞 두 자리만 본다 — 빌드 번호만 다를 때도 비우는지는 안 쟀다.
- **1.7 은 실행 파일이 `RimWorld.exe` 다(1.6 까지 `RimWorldWin64.exe`).** 옛 이름만 적혀 있어 켜진 게임을 못 알아봤다(실측으로 발견, 0.5.0 배포판에도 있다).
  다른 네 게임의 `exe` 는 설치 폴더와 맞는 것을 확인했다. 로그도 `Player.log` → `Logs/Player.log` 로 옮겨졌다. 창작마당 76개 중 53개가 1.7 지원.
- 주의는 저장된 상태로만 계산해서, Harmony 없이 Smart Speed 를 켜려 해도 적용 전에는 아무 말이 없었다(실측으로 발견).
  어댑터 `notes(mods, 상태)` 를 바뀐 뒤의 상태로도 불러 `new_notes` 가 새로 생길 것만 고른다 — 명령·적용 확인 창·공유 코드/프리셋 창이 같이 쓴다.

**모드 종류 자동 분류 실측 (2026-12-30, 세 게임 모두 읽기만):**
- 문명 6: 모드가 **새로 넣는 표**로 가른다(`Buildings`+`IsWonder` → 불가사의). 195개 중 기타 0, 어긋난 것 1(Wondrous Wonders). 전체 0.4초라
  캐시를 두지 않았다. `UPDATE … WHERE IsWonder` 는 고치기만 하는 모드(Pen's Wonder Enhancements)라 세지 않는다. 공식 42개는 경로 이름으로.
- 빅토리아 3: 제작자 태그는 44개 중 35개가 비어 있다 → 폴더(`common/` 아래 이름)로. 직접 고친 것 10.
- 림월드: 거의 다 C# 코드라 파일로는 모른다 → 이름의 낱말로. 77개 중 기타 24, 직접 고친 것 26.
- 이 PC 의 직접 분류는 앱 데이터에만 있다(저장소에 넣지 않는다 — 수집 데이터). 한꺼번에 켜기·끄기는 **보이는 줄만**, 림월드 본편은 `ALWAYS_ON` 이 건너뛴다.

**모드 상세 실측 (2026-12-31, 읽기만):** 빅토리아 3 44개·문명 6 창작마당 153개 모두 오류 0·빈 것 0.
- 한국어 설명은 Claude 가 **모드 파일을 읽고** 쓴다(API 비용 없음, 이 PC 에만). 제작자 설명과 파일이 다른 것이 실제로 있었다 —
  자동차 철도 모드는 설명서 50%, 파일 75% · 건설 모드는 설명서의 defines 파일이 없음 · 대학 발명 모드의 교역로 보너스도 없음. **파일 값을 적고 다르면 다르다고 쓴다.**
- `supply ship restructure` 는 `common/` 이 `.metadata/` 안에 들어 있다(효과 없음으로 보임, 게임에서 확인은 안 함).
- 문명 6 창작마당 153개도 설명을 넣었다(2027-01-01, 말투·길이는 빅토리아 3 그대로 확정). 공식 42개는 이름·종류만.
  효과 칸의 숫자 450개를 모드 자료와 기계로 대조했고, 안 잡힌 2개는 파일에서 직접 확인했다(숫자가 있는지만 본 것이라 뜻이 바뀐 것은 못 잡는다).
- 문명 6 도 제작자 설명과 파일이 다르다: 시안 고루 충성심 2 → 3 · 신의 궁전 산출 +2 → +1(문화 몫은 과학으로) · 우주 엘리베이터 생산력 몫도 과학 ·
  신라 컴퍼니 이동력 +1 → +2 · 도사 관상대 천문학 → 점성술. 설명 칸에 다른 모드의 글이 붙은 것도 있어(바벨탑·홍마관·동방명주) 설명문만 믿지 않는다.
- `strait_english channel` 은 해협 파일을 통째로 대신하는데 옛 판이라 킬 운하가 빠져 있다.

## 다음 할 일 (살아 있는 계획은 여기 한 곳)

**지금 남은 일 (2027-01-01 기준 — 다음 세션은 여기서)**
순서 바꾸기(0.6.0 뒤에 만듦, 아직 공개 안 함): 실제 마우스로 끌어 놓기와, 진짜 파일에 써서 런처가 그 순서를 지키는지는 아직 안 봤다. 그 밖에는 없다. 아래 "수정본을 처음 만들 때" 와 "나중에" 표는 조건이 생기면 한다.

사용자가 정한 순서: **문명 6 → 빅토리아 3** (2026-11-29). 방식: 읽기만 → 진짜 DB 복사본에 쓰기 → 백업 후 진짜 파일(사용자가 게임에서 확인).

프로그램 첫 판(2026-11-29, `게임관리` 바로가기)이 생겼다. **진짜 파일 첫 쓰기는 프로그램으로 한다** — 프로그램과 어댑터를 한 번에 검증한다.

사용자와 정한 다음 순서(2026-11-29): 두 게임 실측 끝 → **GitHub 공개 → 첫 릴리스 v0.1.0 → 번역(0.2.0)**.

공개(2026-11-29 16:52): https://github.com/yim2412/game-mod-manager · 첫 릴리스 v0.1.0(zip 42.5MB, 받은 파일 sha256 = 올린 파일). v0.2.0(한국어 이름, 40MB) · v0.3.0(공유 코드·자동 구독, 41MB) · v0.4.0(프리셋·테마·새 버전 알림, 41MB) · v0.5.0(종류·림월드·게임별 테마, 41MB, 2026-12-31) · v0.6.0(모드 상세·림월드 1.7 대응, 41MB, 2027-01-01), 모두 받은 파일 sha256 = 올린 파일.
**릴리스 절차**: `release.py` → CHANGELOG 날짜 커밋·푸시 → `gh release create v<버전> dist/<zip> --target main --notes-file dist/release-notes.md`
→ `gh release download` 로 받아 sha256 대조. 0.5.0 때 `create` 가 HTTP 500 으로 죽고 태그만 남았다 — 초안이 없는지, 태그가 맞는 커밋인지 보고
`--verify-tag` 로 다시 올리면 된다. 원격이 붙었으니 완결 단위마다 푸시한다.

0. **사용자가 원한 것은 "모드 이름을 한국어로 보기" 였다(2026-11-29 19시 정정).** 모드 **내용** 번역으로 잘못 알아듣고 1~3단계를
   만들었다 — 기억·기호 검사·대화 번역·Gemini 가 그대로 쓰여서 이름 기능은 작았다. 지금 두 게임 이름 전부 한국어(빅토리아 3 43/44,
   문명 6 194/195, 남은 하나씩은 원래 한국어). 다른 사람은 [이름 번역…](Gemini).
   **내용 번역은 화면에서 뺐다(사용자 결정)** — "번역" 칸·[번역…] 없음. 코드와 명령(`gm.py tr-*`)은 남김. 시험 번역 모드(Grappes)는 지웠다.
   교훈: 기능 이름이 넓을 때(번역) 무엇을 번역하는지 첫 질문에서 확인한다.
1. **번역(0.2.0)** — 설계 합의(2026-11-29): 각자 키, Gemini 먼저(Flash-Lite 기본), 빅토리아 3 먼저, 직접 고치는 화면은 나중.
   - 끝: 1단계(문구·기호·기억·용어집·번역 모드) · 2단계(Gemini·HTTP·키 암호화·설정) · 3단계(화면: 설정 창, "번역" 칸, [번역…]).
     진짜 빅토리아 3 모드 44개 번역 상태: 번역 필요 23 · 필요 없음 21(0.57초).
     문명 6 문구 처리도 끝(키 없이 할 수 있는 것부터 당겨 함): 모드 195개 중 번역 필요 117(1,360문구), 공식 DLC 42 해당 없음.
     공식 용어집 13,159개(Amenities → 쾌적도, District → 특수지구). 깨진 문구 XML 17개 중 진짜 문구 파일도 읽게 고침.
     한국어 판단이 기호 속 영문자까지 세어 '[ICON_Gold] 금 획득' 을 한국어가 아니라고 봤다 → 기호를 빼고 센다(두 게임 공통).
   - **번역은 누가(2026-11-29 사용자 결정)**: 사용자 PC 는 **Claude Code 가 대화로 번역**(`gm.py tr-export`/`tr-import`, 구독 사용량만,
     Claude API 는 따로 결제라 안 씀). 프로그램을 받는 다른 사람은 Gemini 무료. Claude API(유료) 공급자는 원하는 사람이 생기면.
   - 첫 실전 번역(2026-11-29): Grappes' Naval Admin Auto Expansion 4문구 → `mod\gamemgr_ko_3717294822`. **처음에 '승무원'과 '수병'을
     뒤바꿨다** — ⟦n⟧ 번호가 문구마다 따로인데 같다고 착각. 기호 개수는 맞아 검사를 통과했다 → 내보내기에 문구마다 표시→원래 기호 표.
   - **이미 켜진 창작마당 한국어 번역 모드를 몰랐다**: 빅토리아 3 보낼 문구 9,602 → 실제로는 1,454(나머지는 'ABC 한국어 번역 모드 통합' 등이
     이미 번역). 켜진 다른 모드의 한국어 키는 빼고, 전부 덮이면 "번역 모드 있음(…)".
   - 내용 번역을 다시 화면에 붙이게 되면: 런처가 번역 모드(`mod\gamemgr_ko_<id>`)를 언제 등록·켜는지 먼저 실측한다(아직 안 함).
   - **Claude 공급자를 붙일 때 사용자에게 물을 것**: Claude API 지침은 공식 SDK(`anthropic`)를 쓰라고 한다. 지금 설계는 urllib 직접 호출(exe 크기).
     SDK 를 쓸지 정해 달라고 한다. Claude 기본 모델은 지침대로 `claude-opus-5-5`(싼 모델은 사용자가 고를 때만).
2. 수정본을 처음 만들 때: 게임별 ID 바꾸기(어댑터가 끼어드는 자리)를 그때 만든다.

## 나중에 (필요가 생기면 도입)

| 항목 | 도입 조건 |
|---|---|
| 프로그램: 림월드 순서 바꾸기 | 사용자가 원할 때. 모드에 적힌 앞뒤 규칙으로 자리를 자동으로 정하고 있어, 손으로 정한 순서와 부딪힐 때 어느 쪽을 따를지 먼저 정한다 |
| 프로그램: 수정본 관리 화면 | 그 기능을 명령으로 실제로 쓰기 시작한 뒤 (프로필 화면은 프리셋, 업데이트 알림은 updatecheck 로 만들었다, 0.4.0) |
| 설치 파일(Inno Setup) | zip 으로 받는 게 불편하다는 말이 나올 때. 피파 `.iss` 참고(BOM·AppId 고정) |
| 모드 활성 상태 읽기 (ModsConfig.xml·mods.json·modsettings.lua 등) | 그 게임의 정리를 실제로 시작할 때, 게임별로 |
| 창작마당 이름·업데이트 조회 (Steam Web API) | 로컬 메타에 이름이 없는 항목이 관리에 걸릴 때. 키가 필요하고 캐시 우선 |
| 수정본(`%APPDATA%\게임관리\dev`) 비공개 저장소 | 수정본이 생기고 그 이력을 남기고 싶을 때 |
| 스캔 결과 비교 ("지난번 이후 업데이트된 모드") | 프로그램에 그 화면을 만들 때. 일반 모드는 Steam 이 이미 업데이트하고, 지난 스캔 보관은 언제 시작해도 손해가 없다 |
| 3-way 합치기 | 수정본의 원본이 실제로 업데이트될 때. 기준 원본(`.bases`)은 이미 남기므로 그때 `git merge-file` 로 된다 |
