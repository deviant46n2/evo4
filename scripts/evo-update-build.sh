#!/usr/bin/env bash
# Stage the newest merged main build into the delivery worktree and (optionally)
# restart the desktop instance at the predictable update point.
#
# Usage: scripts/evo-update-build.sh [--restart] [--status]
#   (default)  check out origin/main in the delivery worktree, refresh deps when
#              their lockfiles changed, and stage the frontend build when nothing
#              is running. A running instance is never interrupted: the script
#              reports that a restart is pending instead.
#   --restart  identity-verified stop of the delivery instance's own processes,
#              frontend build, then relaunch through scripts/evo-launch.sh.
#   --status   running vs staged commits, and whether a restart is pending.
#
# Safety: refuses a dirty delivery worktree; never signals a process whose
# working directory/command do not identify it as the delivery instance; never
# touches the everyday checkout or inference servers.
set -euo pipefail

DELIVERY="${EVO_DELIVERY_WORKTREE:-$HOME/Projects/evo4-basalt-qwen4-recovery-integrate}"
REPO="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "not inside a git repository" >&2; exit 2; }
BACKEND_URL="http://127.0.0.1:8765/api/v1/health"
FRONTEND_URL="http://127.0.0.1:4173"
# Instance state lives outside the delivery worktree so the checkout stays
# pristine: an artifact-looking dirty worktree also makes the backend's own
# backend_dirty build flag misleading.
STATE_DIR="$HOME/.local/share/evo"
BUILD_INFO="$STATE_DIR/build-info"
DIST_PREV="$STATE_DIR/dist.prev"

fail() { echo "evo-update-build: $*" >&2; exit 1; }
[[ -d "$DELIVERY/.git" || -f "$DELIVERY/.git" ]] || fail "delivery worktree not found: $DELIVERY (set EVO_DELIVERY_WORKTREE)"
cd "$DELIVERY"

backend_running() { curl -fsS --max-time 2 "$BACKEND_URL" >/dev/null 2>&1; }
frontend_running() { curl -fsS --max-time 2 "$FRONTEND_URL" >/dev/null 2>&1; }
instance_running() { backend_running || frontend_running; }

# --- process discovery + identity-verified stop (mirrors evo-launch.sh philosophy) ---
stop_delivery_instance() {
    python3 - "$DELIVERY" <<'PY'
import os, signal, socket, subprocess, sys, time

delivery = os.path.realpath(sys.argv[1])
expectations = {
    8765: (delivery, (".venv/bin/python", "evo")),
    4173: (os.path.join(delivery, "desktop"), ("vite", "preview")),
}

def listener_pids(port):
    out = subprocess.run(["ss", "-tlnp", f"sport = :{port}"], capture_output=True, text=True).stdout
    pids = set()
    for token in out.split("pid=")[1:]:
        digits = ""
        for ch in token:
            if ch.isdigit():
                digits += ch
            elif digits:
                break
        if digits:
            pids.add(int(digits))
    return pids

def process_start_epoch(pid):
    with open(f"/proc/{pid}/stat", "rb") as handle:
        tail = handle.read().decode("ascii", "replace")
    tail = tail[tail.rfind(")") + 2:].split()
    start_ticks = int(tail[19])
    hz = os.sysconf("SC_CLK_TCK")
    with open("/proc/uptime") as handle:
        uptime = float(handle.read().split()[0])
    return time.time() - uptime + start_ticks / hz

targets = []
for port, (expected_cwd, expected_tokens) in expectations.items():
    for pid in listener_pids(port):
        try:
            cwd = os.path.realpath(os.readlink(f"/proc/{pid}/cwd"))
            cmdline = open(f"/proc/{pid}/cmdline", "rb").read().decode().replace("\0", " ")
        except OSError:
            continue
        if cwd != expected_cwd or not all(t in cmdline for t in expected_tokens):
            print(f"refusing to signal pid {pid} on port {port}: identity not verified "
                  f"(cwd={cwd}, cmd={cmdline[:80]})", file=sys.stderr)
            sys.exit(1)
        targets.append((pid, port))

for pid, port in targets:
    print(f"stopping delivery instance pid {pid} (port {port}) with SIGTERM")
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        continue
    for _ in range(50):
        time.sleep(0.1)
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        except PermissionError:
            continue  # still alive, owned by another uid — keep waiting
    else:
        print(f"pid {pid} did not exit; escalating to SIGKILL", file=sys.stderr)
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
PY
}

# --- frontend build into a staged directory, swapped in only on success ---
build_frontend() {
    local npm
    npm="$(command -v npm || true)"
    [[ -n "$npm" ]] || fail "npm executable not found on PATH"
    if [[ ! -d desktop/node_modules ]]; then
        echo "desktop dependencies missing; running npm ci"
        (cd desktop && npm ci --ignore-scripts --no-audit --no-fund >/dev/null 2>&1) \
            || fail "npm ci failed"
    fi
    (cd desktop && "$npm" run build -- --outDir dist-staged >/dev/null 2>&1) \
        || fail "frontend build failed; the previously staged dist was left untouched"
    if [[ -d desktop/dist ]]; then
        rm -rf "$DIST_PREV"
        mv desktop/dist "$DIST_PREV"
    fi
    mv desktop/dist-staged desktop/dist
}

write_build_info() {
    local sha subject
    mkdir -p "$STATE_DIR" || fail "cannot create state directory: $STATE_DIR"
    sha="$(git rev-parse HEAD)"
    subject="$(git log -1 --format=%s)"
    cat >"$BUILD_INFO" <<EOF
sha=$sha
subject=$subject
staged_at=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
EOF
    echo "build info recorded in $BUILD_INFO"
}

MODE="stage"
case "${1:-}" in
    --restart) MODE="restart" ;;
    --status)  MODE="status" ;;
    "") ;;
    *) fail "unknown argument: $1 (use --restart or --status)" ;;
esac

if [[ "$MODE" == "status" ]]; then
    if [[ -f "$BUILD_INFO" ]]; then
        echo "staged build:"; sed 's/^/  /' "$BUILD_INFO"
    else
        echo "no build has been staged via this script; delivery worktree is at:"
        echo "  $(git log -1 --format='%h %s')"
    fi
    if instance_running; then
        echo "instance: RUNNING (backend=$(backend_running && echo yes || echo no), frontend=$(frontend_running && echo yes || echo no))"
        if [[ -f "$BUILD_INFO" ]]; then
            staged_mtime="$(stat -c %Y "$BUILD_INFO")"
            pending="$(python3 - "$staged_mtime" <<'PY'
import os, sys, time
staged = float(sys.argv[1])
pids = set()
for port in (8765, 4173):
    out = os.popen(f"ss -tlnp 'sport = :{port}'").read()
    for token in out.split("pid=")[1:]:
        digits = ""
        for ch in token:
            if ch.isdigit():
                digits += ch
            elif digits:
                break
        if digits:
            pids.add(int(digits))
newest = 0.0
for pid in pids:
    try:
        tail = open(f"/proc/{pid}/stat", "rb").read().decode("ascii", "replace")
        tail = tail[tail.rfind(")") + 2:].split()
        hz = os.sysconf("SC_CLK_TCK")
        uptime = float(open("/proc/uptime").read().split()[0])
        newest = max(newest, time.time() - uptime + int(tail[19]) / hz)
    except OSError:
        continue
print("yes" if newest and newest < staged else "no")
PY
)"
            if [[ "$pending" == "yes" ]]; then
                echo "restart: PENDING (running processes predate the staged build; relaunch to serve it)"
            else
                echo "restart: not pending (running processes started after the staged build)"
            fi
        fi
    else
        echo "instance: stopped (next desktop-icon launch serves the staged build)"
    fi
    exit 0
fi

echo "fetching origin/main"
git fetch origin --quiet

# One-time migration of artifacts that earlier script versions placed inside
# the worktree (the backend's build-identity flag reads git status there).
# Runs BEFORE the cleanliness check: those artifacts are this script's own
# legacy mess, and moving them is what makes the tree checkable.
if [[ -f "$DELIVERY/.evo-build-info" ]]; then
    mkdir -p "$STATE_DIR"
    mv "$DELIVERY/.evo-build-info" "$BUILD_INFO"
fi
if [[ -d "$DELIVERY/desktop/dist.prev" ]]; then
    mkdir -p "$STATE_DIR"
    rm -rf "$DIST_PREV"
    mv "$DELIVERY/desktop/dist.prev" "$DIST_PREV"
fi

[[ -z "$(git status --porcelain)" ]] || fail "delivery worktree is dirty; resolve it before updating the build"

PREV_SHA="$(git rev-parse HEAD)"
git checkout --quiet --detach origin/main
NEW_SHA="$(git rev-parse HEAD)"
echo "delivery worktree: $PREV_SHA -> $NEW_SHA ($(git log -1 --format=%s))"

if [[ "$PREV_SHA" != "$NEW_SHA" ]] || [[ "$MODE" == "restart" ]]; then
    if ! git diff --quiet "$PREV_SHA" "$NEW_SHA" -- pyproject.toml 2>/dev/null; then
        echo "pyproject.toml changed; refreshing the Python environment"
        .venv/bin/python -m pip install --quiet -e ".[desktop]" || fail "pip install -e .[desktop] failed"
    fi
    if ! git diff --quiet "$PREV_SHA" "$NEW_SHA" -- desktop/package-lock.json 2>/dev/null; then
        echo "package-lock.json changed; reinstalling desktop dependencies"
        (cd desktop && npm ci --ignore-scripts --no-audit --no-fund >/dev/null 2>&1) || fail "npm ci failed"
    fi
fi

if instance_running && [[ "$MODE" != "restart" ]]; then
    write_build_info
    echo "instance is RUNNING and was left untouched."
    echo "the new build is staged; restart at the predictable point with:"
    echo "  scripts/evo-update-build.sh --restart"
    echo "(identity-verified stop + relaunch; works whether or not the"
    echo " processes are launcher-tracked. evo-launch.sh --stop only signals"
    echo " launcher-tracked processes and cannot replace an untracked instance.)"
    exit 0
fi

if [[ "$MODE" == "restart" ]]; then
    if instance_running; then
        stop_delivery_instance
    fi
    build_frontend
    write_build_info
    echo "relaunching through the launcher"
    "$DELIVERY/scripts/evo-launch.sh"
    exit 0
fi

# Nothing running: full stage so the next launch serves the new build.
build_frontend
write_build_info
echo "build staged; the next desktop-icon launch serves $NEW_SHA"
