#!/usr/bin/env bash
# Usage: bash scripts/run_project6_metadata.sh [SERVER_PID]
set -euo pipefail
PID="${1:-$(pgrep -f '[m]anage.py runserver 127.0.0.1:8000' | head -1)}"
test -n "$PID" && test -r "/proc/$PID/environ" || { echo "Running Django PID unavailable" >&2;exit 2; }
APP="$HOME/escriptorium-local/runtime/escriptorium-src/app"
PY="$HOME/escriptorium-local/runtime/escriptorium-venv/bin/python"
SRC="$(cd "$(dirname "$0")" && pwd)/enrich_project6_backup.py"
OUT="$HOME/sinai-htr-backups/project6-raw"
cd "$APP"
python3 - "$PID" "$PY" "$SRC" "$OUT" <<'PY'
import os,subprocess,sys
pid,py,script,out=sys.argv[1:]
with open(f'/proc/{pid}/environ','rb') as f: entries=f.read().split(b'\0')
env=os.environ.copy()
for entry in entries:
    if b'=' in entry:
        k,v=entry.split(b'=',1)
        env[os.fsdecode(k)]=os.fsdecode(v)
command="import sys,runpy;sys.argv=['enrich_project6_backup.py','--project-id','6','--backup-dir',"+repr(out)+"];runpy.run_path("+repr(script)+",run_name='__main__')"
subprocess.run([py,'manage.py','shell','-c',command],env=env,check=True)
PY
