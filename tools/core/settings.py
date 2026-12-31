"""조정할 값은 여기에만 둔다."""

APP_NAME = "게임관리"
HOME_ENV = "GAMEMGR_HOME"          # 설정되면 %APPDATA%\게임관리 대신 이 폴더를 쓴다(테스트용)
REPO_ENV = "GAMEMGR_REPO"          # exe 가 저장소의 catalog.json 을 읽게 할 때(개발용). 배포판은 exe 안의 사본

BACKUP_KEEP = 10                   # 게임마다 남길 백업 수. keep 표시한 백업은 세지 않는다
BACKUP_STAMP = "%Y%m%d-%H%M%S"
MANIFEST = "manifest.json"
FORK_META = "FORK.json"

TASKLIST_TIMEOUT_S = 15

# 원자적 쓰기: 백신·색인기가 잠깐 파일을 잡으면 os.replace 가 PermissionError 를 낸다
REPLACE_RETRIES = 5
REPLACE_RETRY_WAIT_S = 0.2
SQLITE_TIMEOUT_S = 10              # 런처가 DB 를 쓰는 중이면 이만큼 기다린다

LOCKS_DIR = "locks"
LOCK_UNREADABLE_STALE_S = 10       # 내용을 못 읽는 잠금 파일은 이보다 오래됐을 때만 남은 것으로 본다
JOURNAL_FILE = "log.jsonl"
FORK_BASES = ".bases"              # dev/<slug>/.bases/<이름>/ 에 고치기 전 원본

# 번역(0.2.0). 무료 한도는 서비스·시기마다 다르고 공식 숫자를 확인하지 못했다(2026-11-29) — 한도는 응답(429)을 보고 움직이고,
# 여기는 한 번에 보내는 양만 정한다. 크게 묶을수록 요청 수가 준다(무료는 하루 요청 수가 빡빡하다)
TRANSLATE_BATCH_CHARS = 6000       # 한 요청에 담는 원문 글자 수 상한
TRANSLATE_BATCH_ITEMS = 80         # 한 요청에 담는 문구 수 상한
TRANSLATE_RETRIES = 3              # 잠깐 막힘(분당 한도·서버 오류)에서 다시 시도
TRANSLATE_RETRY_WAIT_MAX_S = 60    # 다시 시도 전 기다리는 최대 시간
TRANSLATE_TIMEOUT_S = 120          # 요청 하나의 시간 제한
GLOSSARY_TERMS_PER_BATCH = 60      # 한 요청에 붙이는 공식 용어 수 상한
GLOSSARY_MAX_WORDS = 4             # 용어로 칠 영어 길이(단어). 길면 문장이라 용어집이 아니다
HANGUL_MIN_RATIO = 0.3             # 한국어 파일 글자 중 한글 비율이 이보다 낮으면 "이름만 한국어"(실측: 내용이 영어인 경우가 많다)
TRANSLATIONS_DIR = "translations"  # 앱 데이터 아래 translations/<게임>/<모드>.json (번역 기억)
GLOSSARY_DIR = "glossary"          # 앱 데이터 아래 glossary/<게임>.json (공식 한국어에서 뽑은 용어집 캐시)
PRESETS_DIR = "presets"            # 앱 데이터 아래 presets/<게임>.json (이름 붙인 모드 묶음 = 공유 코드)
KINDS_DIR = "kinds"                # 앱 데이터 아래 kinds/<게임>.json (직접 정한 모드 종류)
DESCRIPTIONS_DIR = "descriptions"  # 앱 데이터 아래 descriptions/<게임>.json (써 넣은 한국어 모드 설명)
PRESET_NAME_MAX = 40               # 프리셋 이름 글자 수 상한

# 창작마당 자동 구독(steamugc) — 게임 폴더의 steam_api64.dll 을 빌려 쓴다
STEAM_SUBSCRIBE_TIMEOUT_S = 1800   # 전체 상한. 큰 모드 여럿이면 오래 걸린다
STEAM_STALL_S = 180                # 받은 양이 이만큼 안 늘면 그 모드는 멈춘 것으로 본다
STEAM_POLL_S = 0.25                # 상태를 읽는 간격
STEAM_DLL_DEPTH = 4                # 게임 폴더 안 steam_api64.dll 을 찾는 깊이(문명 6: Base/Binaries/Win64Steam)

# 새 버전 확인(updatecheck) — 공개 릴리스 번호만 읽는다
UPDATE_FILE = "update.json"        # 앱 데이터 아래. 마지막 확인 시각과 결과(하루 한 번만 묻는다)
UPDATE_EVERY_S = 24 * 3600
UPDATE_TIMEOUT_S = 5               # 프로그램이 늦게 뜨지 않게 짧게(작업 스레드에서 돈다)

# 창 크기(프로그램)
WINDOW_FILE = "window.json"        # 앱 데이터 아래. 끌 때의 창 크기·위치(Qt saveGeometry, base64)
WINDOW_DEFAULT = (1600, 900)       # 처음 켤 때(사용자 요청 2026-11-30)
WINDOW_SCREEN_MAX = 0.9            # 화면이 더 작으면(노트북 1366x768 등) 화면의 이만큼 안으로
WINDOW_MIN = (1000, 600)           # 이보다 작게 줄이지 않는다(표가 열 줄 넘게, 위 버튼이 안 잘리게). 저장된 크기가 더 작아도 이것으로
