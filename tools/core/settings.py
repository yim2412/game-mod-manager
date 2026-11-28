"""조정할 값은 여기에만 둔다."""

APP_NAME = "게임관리"
HOME_ENV = "GAMEMGR_HOME"          # 설정되면 %APPDATA%\게임관리 대신 이 폴더를 쓴다(테스트용)

BACKUP_KEEP = 10                   # 게임마다 남길 백업 수. keep 표시한 백업은 세지 않는다
BACKUP_STAMP = "%Y%m%d-%H%M%S"
MANIFEST = "manifest.json"
FORK_META = "FORK.json"

TASKLIST_TIMEOUT_S = 15
