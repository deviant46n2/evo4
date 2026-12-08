#!/usr/bin/env bash
# One-click launcher for Evo (backend + production frontend + browser).
set -u

export PATH="$HOME/.local/bin:$PATH"

# Resolve symlinks so the launcher also works when reached through a local link.
SOURCE="${BASH_SOURCE[0]}"
while [[ -L "$SOURCE" ]]; do
    SOURCE_DIR="$(cd -P "$(dirname "$SOURCE")" >/dev/null 2>&1 && pwd)"
    SOURCE="$(readlink "$SOURCE")"
    [[ "$SOURCE" != /* ]] && SOURCE="$SOURCE_DIR/$SOURCE"
done
SCRIPT_DIR="$(cd -P "$(dirname "$SOURCE")" >/dev/null 2>&1 && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." >/dev/null 2>&1 && pwd -P)"

VENV="$PROJECT_ROOT/.venv"
EVO="$VENV/bin/evo"
NPM="${NPM:-$(command -v npm || true)}"
LOG_DIR="$HOME/.local/share/evo"
LOG="$LOG_DIR/launcher.log"
BACKEND_URL="http://127.0.0.1:8765/api/v1/health"
FRONTEND_URL="http://127.0.0.1:4173"

mkdir -p "$LOG_DIR"

log() {
    printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >>"$LOG"
}

fail() {
    log "ERROR: $*"
    if command -v notify-send >/dev/null 2>&1; then
        notify-send "Evo failed to start" "$*" >/dev/null 2>&1 || true
    fi
    printf 'Evo failed to start: %s\nSee %s\n' "$*" "$LOG" >&2
    exit 1
}

is_backend_running() {
    curl -fsS --max-time 2 "$BACKEND_URL" >/dev/null 2>&1
}

is_frontend_running() {
    curl -fsS --max-time 2 "$FRONTEND_URL" >/dev/null 2>&1
}

# True when a PID record exists and its process is still alive. This is a
# heuristic for logging only; stop_tracked_process performs the full
# identity verification before signalling anything.
has_valid_pid_record() {
    local pid_file="$1" pid
    [[ -f "$pid_file" ]] || return 1
    pid="$(awk '{print $1}' "$pid_file" 2>/dev/null)" || return 1
    [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

write_pid_record() {
    local pid="$1" path="$2" token="$3"
    python3 - "$pid" "$path" "$token" <<'PY'
import os
from pathlib import Path
import sys

pid = int(sys.argv[1])
target = Path(sys.argv[2])
token = sys.argv[3]
raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
tail = raw[raw.rfind(")") + 2:].split()
if len(tail) <= 19:
    raise SystemExit("could not read process start time")
start_ticks = int(tail[19])
target.parent.mkdir(parents=True, exist_ok=True)
temporary = target.with_name(target.name + ".tmp")
temporary.write_text(f"{pid} {start_ticks} {token}\n", encoding="ascii")
os.replace(temporary, target)
PY
}

stop_tracked_process() {
    local pid_file="$1" expected_cwd="$2" expected_command="$3"
    [[ -f "$pid_file" ]] || return 0
    python3 - "$pid_file" "$expected_cwd" "$expected_command" <<'PY'
import os
from pathlib import Path
import select
import signal
import sys

pid_file = Path(sys.argv[1])
expected_cwd = os.path.realpath(sys.argv[2])
expected_command = sys.argv[3]

def discard_record():
    try:
        pid_file.unlink()
    except FileNotFoundError:
        pass

try:
    values = pid_file.read_text(encoding="ascii").split()
    if len(values) != 3:
        print(f"Refusing to signal: malformed PID record {pid_file}")
        return_code = 1
        raise SystemExit(return_code)
    pid, expected_ticks = int(values[0]), int(values[1])
    token = values[2]
except (OSError, ValueError) as exc:
    print(f"Refusing to signal: cannot read PID record: {type(exc).__name__}")
    raise SystemExit(1)

try:
    pidfd = os.pidfd_open(pid, 0)
except ProcessLookupError:
    discard_record()
    raise SystemExit(0)
except (AttributeError, OSError) as exc:
    print(f"Refusing to signal PID {pid}: pidfd is unavailable ({type(exc).__name__})")
    raise SystemExit(1)

try:
    poller = select.poll()
    poller.register(pidfd, select.POLLIN)
    if poller.poll(0):
        discard_record()
        raise SystemExit(0)

    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
        tail = raw[raw.rfind(")") + 2:].split()
        actual_ticks = int(tail[19])
        actual_cwd = os.path.realpath(os.readlink(f"/proc/{pid}/cwd"))
        environment = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except (OSError, ValueError, IndexError) as exc:
        print(f"Refusing to signal PID {pid}: identity could not be verified ({type(exc).__name__})")
        raise SystemExit(1)

    if actual_ticks != expected_ticks:
        print(f"Refusing to signal PID {pid}: process start time changed")
        discard_record()
        raise SystemExit(1)
    if f"EVO_LAUNCH_INSTANCE={token}".encode() not in environment:
        print(f"Refusing to signal PID {pid}: launcher ownership token does not match")
        discard_record()
        raise SystemExit(1)
    if actual_cwd != expected_cwd:
        print(f"Refusing to signal PID {pid}: working directory does not match")
        discard_record()
        raise SystemExit(1)
    if expected_command.encode() not in argv:
        print(f"Refusing to signal PID {pid}: command identity does not match")
        discard_record()
        raise SystemExit(1)
    if not hasattr(signal, "pidfd_send_signal"):
        print("Refusing to signal: this Python build has no pidfd_send_signal")
        raise SystemExit(1)

    signal.pidfd_send_signal(pidfd, signal.SIGTERM, None, 0)
    if not poller.poll(5000):
        signal.pidfd_send_signal(pidfd, signal.SIGKILL, None, 0)
        if not poller.poll(2000):
            print(f"Process {pid} did not exit after pidfd SIGKILL")
            raise SystemExit(1)
    discard_record()
    print(f"Stopped launcher-owned process {pid}")
finally:
    os.close(pidfd)
PY
}

start_backend() {
    if is_backend_running; then
        if has_valid_pid_record "$LOG_DIR/backend.pid"; then
            log "Backend already running; leaving existing process untouched"
        else
            log "WARNING: port 8765 is served by an untracked instance (no live backend PID record);"
            log "WARNING: the launcher will not signal it. To replace it with the delivered build run:"
            log "WARNING:   scripts/evo-update-build.sh --restart"
        fi
        return 0
    fi
    [[ -f "$PROJECT_ROOT/config.toml" ]] || fail "config.toml is missing in $PROJECT_ROOT (copy config.example.toml to config.toml)"
    [[ -x "$EVO" ]] || fail "Backend executable not found: $EVO"
    cd "$PROJECT_ROOT" || fail "Cannot enter project root: $PROJECT_ROOT"
    local token pid
    token="$(python3 -c 'import secrets; print(secrets.token_hex(16))')" || fail "Cannot create launcher ownership token"
    EVO_LAUNCH_INSTANCE="$token" nohup "$EVO" serve >>"$LOG" 2>&1 &
    pid=$!
    if write_pid_record "$pid" "$LOG_DIR/backend.pid" "$token"; then
        log "Starting backend (pid $pid)"
    else
        log "WARNING: backend started as pid $pid but its ownership record could not be written; --stop will not guess its identity"
    fi
    for _ in $(seq 1 40); do
        if is_backend_running; then
            log "Backend ready"
            return 0
        fi
        sleep 0.5
    done
    fail "Backend did not become ready on port 8765"
}

ensure_frontend_build() {
    [[ -n "$NPM" && -x "$NPM" ]] || fail "npm executable not found on PATH"
    if [[ -f "$PROJECT_ROOT/desktop/dist/index.html" ]]; then
        return 0
    fi
    log "Frontend build missing; running npm run build"
    cd "$PROJECT_ROOT/desktop" || fail "Cannot enter desktop directory"
    "$NPM" run build >>"$LOG" 2>&1 || fail "Frontend build failed"
}

start_frontend() {
    if is_frontend_running; then
        if has_valid_pid_record "$LOG_DIR/frontend.pid"; then
            log "Frontend already running; leaving existing process untouched"
        else
            log "WARNING: port 4173 is served by an untracked instance (no live frontend PID record);"
            log "WARNING: the launcher will not signal it. To replace it with the delivered build run:"
            log "WARNING:   scripts/evo-update-build.sh --restart"
        fi
        return 0
    fi
    ensure_frontend_build
    cd "$PROJECT_ROOT/desktop" || fail "Cannot enter desktop directory"
    # Launch vite directly instead of via `npm run preview`: npm rewrites its
    # process title, which collapses /proc/<pid>/cmdline into a single
    # concatenated element, so the stop-side command identity check (exact
    # argv element match) could never confirm the process it started. With
    # the direct binary the tracked pid is the actual port listener.
    local vite_bin="$PROJECT_ROOT/desktop/node_modules/.bin/vite"
    [[ -x "$vite_bin" ]] || fail "vite executable not found: $vite_bin (install desktop dependencies with npm ci)"
    local token pid
    token="$(python3 -c 'import secrets; print(secrets.token_hex(16))')" || fail "Cannot create launcher ownership token"
    EVO_LAUNCH_INSTANCE="$token" nohup "$vite_bin" preview --host 127.0.0.1 --port 4173 >>"$LOG" 2>&1 &
    pid=$!
    if write_pid_record "$pid" "$LOG_DIR/frontend.pid" "$token"; then
        log "Starting frontend preview (pid $pid)"
    else
        log "WARNING: frontend started as pid $pid but its ownership record could not be written; --stop will not guess its identity"
    fi
    for _ in $(seq 1 40); do
        if is_frontend_running; then
            log "Frontend ready"
            return 0
        fi
        sleep 0.5
    done
    fail "Frontend did not become ready on port 4173"
}

stop_all() {
    local result=0
    stop_tracked_process "$LOG_DIR/backend.pid" "$PROJECT_ROOT" "serve" || result=1
    stop_tracked_process "$LOG_DIR/frontend.pid" "$PROJECT_ROOT/desktop" "preview" || result=1
    log "Stop request completed (status $result); no unverified process was signalled"
    exit "$result"
}

case "${1:-}" in
    --stop)
        stop_all
        ;;
    --status)
        if is_backend_running; then echo "backend: running"; else echo "backend: stopped"; fi
        if is_frontend_running; then echo "frontend: running"; else echo "frontend: stopped"; fi
        exit 0
        ;;
    "")
        ;;
    *)
        fail "Unknown argument: $1"
        ;;
esac

start_backend
start_frontend

log "Opening $FRONTEND_URL"
if command -v xdg-open >/dev/null 2>&1; then
    nohup xdg-open "$FRONTEND_URL" >/dev/null 2>&1 &
else
    log "xdg-open not available; open $FRONTEND_URL manually"
fi

exit 0
