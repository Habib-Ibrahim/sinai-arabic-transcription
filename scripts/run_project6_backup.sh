#!/usr/bin/env bash
# Usage: bash scripts/run_project6_backup.sh SERVER_PID USER_ID OUTPUT_DIRECTORY [LIMIT]
set -euo pipefail
if (( $# < 3 ));then
  echo "Usage: $0 SERVER_PID USER_ID OUTPUT_DIRECTORY [LIMIT]" >&2
  exit 2
fi
PID="$1"; USER_ID="$2"; DEST="$3"; LIMIT="${4:-0}"
SCRIPT="$(cd "$(dirname "$0")" && pwd)/backup_escriptorium_project6.py"
APP="$HOME/escriptorium-local/runtime/escriptorium-src/app"
PY="$HOME/escriptorium-local/runtime/escriptorium-venv/bin/python"
test -r "/proc/$PID/environ" || { echo "Cannot read running server environment at PID $PID" >&2;exit 2; }
test -f "$APP/manage.py" && test -x "$PY" && test -f "$SCRIPT"
cd "$APP"
python3 - "$PID" "$PY" "$SCRIPT" "$DEST" "$USER_ID" "$LIMIT" <<'PY'
import os,subprocess,sys
pid,py,script,dest,user,limit=sys.argv[1:]
with open(f"/proc/{pid}/environ","rb") as f:entries=f.read().split(b"\0")
env=os.environ.copy()
for e in entries:
    if b"=" in e:
        key,value=e.split(b"=",1)
        env[os.fsdecode(key)]=os.fsdecode(value)
command=(
    "import runpy,sys;"
    "sys.argv=['backup_escriptorium_project6.py','--project-id','6',"
    +repr("--out")+","+repr(dest)+","
    +repr("--user-id")+","+repr(user)+","
    +repr("--limit")+","+repr(limit)+"];"
    "runpy.run_path("+repr(script)+",run_name='__main__')"
)
subprocess.run([py,"manage.py","shell","-c",command],env=env,check=True)
PY
