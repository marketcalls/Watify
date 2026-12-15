#!/usr/bin/env bash
#
# Watify -- one-shot updater for an already-installed host.
#
# Pulls the latest origin/main, refreshes backend + frontend
# dependencies, rebuilds the frontend, and restarts both services.
# Preserves /var/www/watify/backend/.env (gitignored) -- secrets and
# the WhatsApp session blob in app.db are untouched.

set -euo pipefail

if [ -t 1 ]; then
    C_BOLD=$'\033[1m'; C_GREEN=$'\033[32m'; C_RED=$'\033[31m'; C_BLUE=$'\033[34m'; C_RESET=$'\033[0m'
else
    C_BOLD=""; C_GREEN=""; C_RED=""; C_BLUE=""; C_RESET=""
fi

step() { echo; echo "${C_BOLD}${C_BLUE}==> $*${C_RESET}"; }
ok()   { echo "${C_GREEN}    [ok]${C_RESET} $*"; }
die()  { echo "${C_RED}    [error]${C_RESET} $*" >&2; exit 1; }

APP_ROOT=/var/www/watify
UV_PYTHON_DIR=/opt/uv-python

[ "$(id -u)" -eq 0 ] || die "must be run as root (try: sudo $0)"
[ -d "$APP_ROOT/.git" ] || die "no Watify install at $APP_ROOT -- run install.sh first"
[ -f "$APP_ROOT/backend/.env" ] || die "missing $APP_ROOT/backend/.env -- re-run install.sh"

START=$(date +%s)
RUN_DIR=/run/watify
BACKUP_DIR=/var/lib/watify-backups
PREV=$(git -C "$APP_ROOT" rev-parse HEAD)

step "backup before updating"
# A bad release must never cost data: take a consistent snapshot first.
if [ -d "$BACKUP_DIR" ] && command -v uv >/dev/null 2>&1; then
    (cd "$APP_ROOT/backend" && uv run python scripts/backup.py backup --dest "$BACKUP_DIR" --keep 14) \
        || die "backup failed -- not updating (fix the backup, or set SKIP_BACKUP=1 to override)"
    ok "backup written to $BACKUP_DIR"
else
    [ "${SKIP_BACKUP:-0}" = "1" ] || die "no backup folder or uv found -- not updating (SKIP_BACKUP=1 to override)"
fi

step "git pull"
echo "    previous version: $(git -C "$APP_ROOT" rev-parse --short "$PREV")  (roll back: git -C $APP_ROOT reset --hard $PREV, then restart)"
git -C "$APP_ROOT" fetch --quiet origin
git -C "$APP_ROOT" reset --hard origin/main --quiet
ok "at $(git -C "$APP_ROOT" rev-parse --short HEAD)"

step "backend deps"
cd "$APP_ROOT/backend"
# Self-heal: the systemd unit ExecStart pins /usr/local/bin/uv and runs
# with ProtectHome=true, so a symlink into /root would fail at boot.
# Make sure that path is a real binary every time we update.
UV_BIN="$(command -v uv || true)"
if [ -z "$UV_BIN" ]; then
    for cand in /usr/local/bin/uv /root/.local/bin/uv "$HOME/.local/bin/uv"; do
        if [ -x "$cand" ]; then UV_BIN="$cand"; break; fi
    done
fi
[ -n "$UV_BIN" ] && [ -x "$UV_BIN" ] || die "uv not found on PATH -- re-run install.sh"
if [ ! -f /usr/local/bin/uv ] || [ -L /usr/local/bin/uv ]; then
    cp -f "$UV_BIN" /usr/local/bin/uv
    chmod 0755 /usr/local/bin/uv
fi
# Self-heal: make sure uv's managed Python lives under /opt (outside
# /root) so the service's www-data user can traverse the venv symlink
# chain. Harmless no-op if already installed.
mkdir -p "$UV_PYTHON_DIR"
PY_REQ=$(awk -F'"' '/^requires-python/ {gsub(/[<>=! ]/, "", $2); print $2; exit}' "$APP_ROOT/backend/pyproject.toml" 2>/dev/null || true)
[ -z "$PY_REQ" ] && PY_REQ=3.14
UV_PYTHON_INSTALL_DIR="$UV_PYTHON_DIR" /usr/local/bin/uv python install "$PY_REQ" >/dev/null
chmod -R a+rX "$UV_PYTHON_DIR"
UV_PYTHON_INSTALL_DIR="$UV_PYTHON_DIR" UV_CACHE_DIR="$APP_ROOT/.cache/uv" uv sync --quiet --no-dev
ok "uv sync complete"

step "frontend build"
cd "$APP_ROOT/frontend"
npm install --silent --no-audit --no-fund
npm run build --silent
ok "Next.js build complete"

step "restart services"
systemctl restart watify.service watify-frontend.service
sleep 2
for u in watify watify-frontend; do
    if systemctl is-active --quiet "$u"; then
        ok "$u running"
    else
        die "$u failed to restart -- journalctl -u $u -n 50"
    fi
done

step "check the app answers"
READY=0
for i in $(seq 1 30); do
    if curl -fsS --unix-socket "$RUN_DIR/watify.sock" http://localhost/api/ready >/dev/null 2>&1; then READY=1; break; fi
    sleep 1
done
if [ "$READY" -ne 1 ]; then
    echo "${C_RED}    [error]${C_RESET} the new version did not become ready in 30 s" >&2
    echo "    roll back:  git -C $APP_ROOT reset --hard $PREV && cd $APP_ROOT/backend && uv sync --no-dev && systemctl restart watify watify-frontend" >&2
    echo "    data:       the pre-update backup is in $BACKUP_DIR (backend/scripts/backup.py restore)" >&2
    die "update failed its readiness check -- journalctl -u watify -n 50"
fi
ok "ready"

END=$(date +%s)
echo
echo "${C_BOLD}${C_GREEN}Watify updated in $((END - START))s${C_RESET}"
