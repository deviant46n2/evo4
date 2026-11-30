#!/usr/bin/env bash
# One-click launcher for Evo 4 (backend + built frontend + browser).
set -u

export PATH="$HOME/.local/bin:$PATH"

PROJECT_ROOT="/home/deviant/Projects/evo4"
VENV="$PROJECT_ROOT/.venv"
EVO="$VENV/bin/evo"
PYTHON="$VENV/bin/python"
NPM="/home/deviant/.local/bin/npm"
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

start_backend() {
    if is_backend_running; then
        log "Backend already running"
        return 0
    fi
    [[ -x "$EVO" ]] || fail "Backend executable not found: $EVO"
    cd "$PROJECT_ROOT" || fail "Cannot enter project root: $PROJECT_ROOT"
    nohup "$EVO" serve >>"$LOG" 2>&1 &
    local pid=$!
    echo "$pid" >"$LOG_DIR/backend.pid"
    log "Starting backend (pid $pid)"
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
    if [[ -f "$PROJECT_ROOT/desktop/dist/index.html" ]]; then
        return 0
    fi
    log "Frontend build missing; running npm run build"
    cd "$PROJECT_ROOT/desktop" || fail "Cannot enter desktop directory"
    "$NPM" run build >>"$LOG" 2>&1 || fail "Frontend build failed"
}

start_frontend() {
    if is_frontend_running; then
        log "Frontend already running"
        return 0
    fi
    ensure_frontend_build
    cd "$PROJECT_ROOT/desktop" || fail "Cannot enter desktop directory"
    nohup "$NPM" run preview -- --host 127.0.0.1 --port 4173 >>"$LOG" 2>&1 &
    local pid=$!
    echo "$pid" >"$LOG_DIR/frontend.pid"
    log "Starting frontend preview (pid $pid)"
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
    if [[ -f "$LOG_DIR/backend.pid" ]]; then
        kill "$(cat "$LOG_DIR/backend.pid")" 2>/dev/null || true
        rm -f "$LOG_DIR/backend.pid"
    fi
    if [[ -f "$LOG_DIR/frontend.pid" ]]; then
        kill "$(cat "$LOG_DIR/frontend.pid")" 2>/dev/null || true
        rm -f "$LOG_DIR/frontend.pid"
    fi
    pkill -f "$PROJECT_ROOT/.venv/bin/evo serve" 2>/dev/null || true
    pkill -f "vite preview" 2>/dev/null || true
    log "Stopped Evo processes"
    exit 0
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
