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
