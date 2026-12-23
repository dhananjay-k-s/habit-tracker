# Makes a backup of data\life.db now, in data\backups (keeps the newest 14),
# and copies it to LM_BACKUP_COPY_DIR from .env when that is set (4.2f).
# Run:  powershell -ExecutionPolicy Bypass -File .\scripts\backup-now.ps1
$root = Split-Path -Parent $PSScriptRoot  # The project folder (this is scripts\).
Set-Location $root
& "$root\.venv\Scripts\python.exe" -c @"
from pathlib import Path
from lifemanager.backup import CopyFolderMissing, backup_now, copy_backups
from lifemanager.config import Settings, load_dotenv
load_dotenv(Path('.env'))
s = Settings.from_env()
p = backup_now(Path('data/life.db'), Path('data/backups'), 14, force=True)
print('Backup written:', p if p else 'nothing to back up (no data/life.db yet)')
if s.backup_copy_dir:
    try:
        n = len(copy_backups(Path('data/backups'), s.backup_copy_dir, 14))
        print('Copied', n, 'backup(s) to the copy folder.')
    except CopyFolderMissing as e:
        print('WARNING:', e)
"@
