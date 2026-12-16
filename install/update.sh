#!/usr/bin/env bash
#
# Watify -- one-shot updater for an already-installed host.
#
# Pulls the latest origin/main, refreshes backend + frontend
# dependencies, rebuilds the frontend, and restarts both services.
# Preserves /var/www/watify/backend/.env (gitignored) -- secrets and
# the WhatsApp session blob in app.db are untouched. If that file is
# missing, a new one is made (new secrets, server paths, the site address
# from nginx); see the "backend .env" step below.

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
LOG_DIR=/var/log/watify
SVC_USER=www-data
SVC_GROUP=www-data

[ "$(id -u)" -eq 0 ] || die "must be run as root (try: sudo $0)"
[ -d "$APP_ROOT/.git" ] || die "no Watify install at $APP_ROOT -- run install.sh first"
# After install/rollback.sh the code is pinned to an older release on purpose. This script moves to the
# newest main, so it must not do that by accident.
if [ -f "$APP_ROOT/.rolled_back" ] && [ "${FORCE_UPDATE:-0}" != "1" ]; then
    die "this install was rolled back to $(head -n1 "$APP_ROOT/.rolled_back"). To move to the latest release anyway: sudo FORCE_UPDATE=1 $0"
fi

# backend/.env holds the secrets. If it is gone it is made again further down, once the dependencies are in.
NEED_ENV=0
if [ ! -f "$APP_ROOT/backend/.env" ]; then
    NEED_ENV=1
    echo "${C_RED}    [warn]${C_RESET} $APP_ROOT/backend/.env is missing -- a new one will be made (new secrets)."
fi

START=$(date +%s)
RUN_DIR=/run/watify
BACKUP_DIR=/var/lib/watify-backups
PREV=$(git -C "$APP_ROOT" rev-parse HEAD)
PREV_NAME=$(git -C "$APP_ROOT" describe --tags --always 2>/dev/null || git -C "$APP_ROOT" rev-parse --short HEAD)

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
echo "    previous version: $PREV_NAME ($(git -C "$APP_ROOT" rev-parse --short "$PREV"))  (go back: sudo $APP_ROOT/install/rollback.sh <release>, or git -C $APP_ROOT reset --hard $PREV, then restart)"
git -C "$APP_ROOT" fetch --quiet --tags origin
git -C "$APP_ROOT" reset --hard origin/main --quiet
ok "at $(git -C "$APP_ROOT" describe --tags --always)"
rm -f "$APP_ROOT/.rolled_back"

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

if [ "$NEED_ENV" = "1" ]; then
    step "backend .env (missing, making a new one)"
    # Same generator the app uses on its first start: a copy of .env.example with a fresh app secret and a
    # fresh WhatsApp-session encryption key. It never overwrites an existing file.
    env -u WATIFY_APP_SECRET -u WATIFY_SESSION_ENCRYPTION_KEY -u WATIFY_AUTO_ENV \
        UV_PYTHON_INSTALL_DIR="$UV_PYTHON_DIR" UV_CACHE_DIR="$APP_ROOT/.cache/uv" uv run python -m app.bootstrap_env
    ENV_FILE="$APP_ROOT/backend/.env"
    [ -f "$ENV_FILE" ] || die "could not create $ENV_FILE -- re-run install.sh"
    # A server needs its own paths, not the developer defaults from .env.example.
    set_env() { # name value
        if grep -q "^$1=" "$ENV_FILE"; then sed -i "s|^$1=.*|$1=$2|" "$ENV_FILE"; else echo "$1=$2" >> "$ENV_FILE"; fi
    }
    set_env WATIFY_APP_DB "$APP_ROOT/backend/app.db"
    set_env WATIFY_WHATSAPP_DB "$APP_ROOT/backend/whatsapp.db"
    mkdir -p "$LOG_DIR"; chown "$SVC_USER:$SVC_GROUP" "$LOG_DIR"
    set_env WATIFY_LOG_FILE "$LOG_DIR/backend.log"
    # The site address, from the nginx config install.sh wrote (the first server_name that is not a placeholder).
    SITE=$(awk '/server_name/ {for (i=2;i<=NF;i++) {gsub(/;/,"",$i); if ($i!="_" && $i!="") {print $i; exit}}}' /etc/nginx/sites-available/watify 2>/dev/null | head -n1 || true)
    if [ -n "${SITE:-}" ]; then
        set_env WATIFY_CORS_ORIGIN "https://$SITE"
    else
        echo "${C_RED}    [warn]${C_RESET} could not read the site name from nginx; set WATIFY_CORS_ORIGIN in $ENV_FILE if the site and API are on different addresses."
    fi
    chown "$SVC_USER:$SVC_GROUP" "$ENV_FILE"; chmod 600 "$ENV_FILE"
    ok "backend/.env made (mode 600)"
    echo "    Keep a copy of $ENV_FILE somewhere safe; backups do not include it."
    echo "    The saved WhatsApp login in app.db was encrypted with the OLD session key, so it cannot be read now:"
    echo "    open the Connect page and scan the QR code again. Restore your old .env instead if you still have it."
fi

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
echo "${C_BOLD}${C_GREEN}Watify updated to $(git -C "$APP_ROOT" describe --tags --always) in $((END - START))s${C_RESET}"
echo "Was $PREV_NAME. To go back:  sudo $APP_ROOT/install/rollback.sh $PREV_NAME"
