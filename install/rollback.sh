#!/usr/bin/env bash
#
# Watify -- go back to an earlier release on an already-installed host.
#
#   sudo install/rollback.sh              list releases and show the one running
#   sudo install/rollback.sh <release>    go back to a release tag or a commit id (asks first)
#   sudo install/rollback.sh <release> --yes   no question (for scripts)
#
# What it does: takes a backup, moves the code to the release (git), refreshes the
# dependencies, rebuilds the frontend, restarts both services and checks the app answers.
# What it keeps: backend/.env, app.db (groups, contacts, history, keys) and the WhatsApp
# session. Newer tables and columns stay in the database; an older release ignores them.
# What it leaves for you: update.sh will refuse to run until you say FORCE_UPDATE=1, so a
# routine update cannot move you forward again by accident.

set -euo pipefail

# Going back deletes files the older release does not have, and this script may be one of them. Run from a
# temporary copy so the shell never reads a file that git is removing under it.
if [ -z "${WATIFY_ROLLBACK_SELF:-}" ]; then
    COPY=$(mktemp /tmp/watify-rollback.XXXXXX)
    cp "$0" "$COPY"
    WATIFY_ROLLBACK_SELF="$0" exec bash "$COPY" "$@"
fi
SELF="$WATIFY_ROLLBACK_SELF"
trap 'rm -f "$0"' EXIT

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
BACKUP_DIR=/var/lib/watify-backups
RUN_DIR=/run/watify
MARKER="$APP_ROOT/.rolled_back"

TARGET=""
YES=0
for a in "$@"; do
    case "$a" in
        --yes|-y) YES=1 ;;
        -h|--help) sed -n '3,16p' "$SELF"; exit 0 ;;
        -*) die "unknown option $a (try --help)" ;;
        *) [ -z "$TARGET" ] || die "give one release only"; TARGET="$a" ;;
    esac
done

[ "$(id -u)" -eq 0 ] || die "must be run as root (try: sudo $SELF)"
[ -d "$APP_ROOT/.git" ] || die "no Watify install at $APP_ROOT -- run install.sh first"
[ -f "$APP_ROOT/backend/.env" ] || die "missing $APP_ROOT/backend/.env -- re-run install.sh"

# Tags may not be here yet (a clone from before releases were tagged). Failing to fetch is not fatal.
git -C "$APP_ROOT" fetch --tags --quiet origin 2>/dev/null || echo "    (could not fetch tags from origin; using the ones already here)"

CURRENT=$(git -C "$APP_ROOT" describe --tags --always 2>/dev/null || git -C "$APP_ROOT" rev-parse --short HEAD)
CUR_SHA=$(git -C "$APP_ROOT" rev-parse HEAD)

if [ -z "$TARGET" ]; then
    echo "Running now: ${C_BOLD}$CURRENT${C_RESET}"
    echo
    echo "Releases you can go back to (newest first):"
    TAGS=$(git -C "$APP_ROOT" tag --list 'v*' --sort=-v:refname)
    if [ -z "$TAGS" ]; then echo "  (none tagged yet)"; else
        echo "$TAGS" | while read -r t; do
            printf '  %-10s %s\n' "$t" "$(git -C "$APP_ROOT" log -1 --format='%h %ad' --date=short "$t")"
        done
    fi
    echo
    echo "Go back with:  sudo $SELF <release>        for example: sudo $SELF v0.2.0, or a commit id"
    exit 0
fi

# Only a release tag or a commit that exists here; never something that looks like an option.
git -C "$APP_ROOT" rev-parse --verify --quiet "$TARGET^{commit}" >/dev/null \
    || die "'$TARGET' is not a release or commit known here. List them with: sudo $SELF"
TARGET_SHA=$(git -C "$APP_ROOT" rev-parse "$TARGET^{commit}")
[ "$TARGET_SHA" != "$CUR_SHA" ] || die "already running $TARGET"

echo "Running now : $CURRENT ($(git -C "$APP_ROOT" rev-parse --short HEAD))"
echo "Going back to: $TARGET ($(git -C "$APP_ROOT" rev-parse --short "$TARGET_SHA"))"
echo
echo "Kept   : backend/.env, the database (groups, contacts, history, keys), the WhatsApp session."
echo "Lost   : features added after $TARGET stop working; their saved data stays but is not used."
echo "A backup is taken first. If this goes wrong, come forward again with:  git -C $APP_ROOT reset --hard $(git -C "$APP_ROOT" rev-parse --short HEAD)"
if [ "$YES" -ne 1 ]; then
    [ -t 0 ] || die "not a terminal: add --yes to go ahead"
    printf 'Go back to %s now? [y/N] ' "$TARGET"
    read -r ans
    case "$ans" in y|Y|yes|YES) ;; *) echo "cancelled; nothing changed"; exit 0 ;; esac
fi

START=$(date +%s)

step "backup before going back"
if [ -d "$BACKUP_DIR" ] && command -v uv >/dev/null 2>&1; then
    (cd "$APP_ROOT/backend" && uv run python scripts/backup.py backup --dest "$BACKUP_DIR" --keep 14) \
        || die "backup failed -- not going back (fix the backup, or set SKIP_BACKUP=1 to override)"
    ok "backup written to $BACKUP_DIR"
else
    [ "${SKIP_BACKUP:-0}" = "1" ] || die "no backup folder or uv found -- not going back (SKIP_BACKUP=1 to override)"
fi

step "code"
git -C "$APP_ROOT" reset --hard "$TARGET_SHA" --quiet
ok "at $(git -C "$APP_ROOT" describe --tags --always)"
echo "$TARGET" > "$MARKER"
echo "left $CUR_SHA at $(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$MARKER"

step "backend deps"
cd "$APP_ROOT/backend"
UV_BIN="$(command -v uv || true)"
[ -n "$UV_BIN" ] || die "uv not found on PATH -- re-run install.sh"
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
    if systemctl is-active --quiet "$u"; then ok "$u running"; else die "$u failed to restart -- journalctl -u $u -n 50"; fi
done

step "check the app answers"
READY=0
for i in $(seq 1 30); do
    if curl -fsS --unix-socket "$RUN_DIR/watify.sock" http://localhost/api/ready >/dev/null 2>&1; then READY=1; break; fi
    sleep 1
done
if [ "$READY" -ne 1 ]; then
    echo "${C_RED}    [error]${C_RESET} the older release did not become ready in 30 s" >&2
    echo "    most likely cause: the database was written by a newer layout than $TARGET knows (journalctl -u watify -n 50 says so)." >&2
    echo "    come forward again:  git -C $APP_ROOT reset --hard $CUR_SHA && cd $APP_ROOT/backend && uv sync --no-dev && systemctl restart watify watify-frontend" >&2
    echo "    or restore the backup taken above (backend/scripts/backup.py restore) and start $TARGET on it." >&2
    die "rollback failed its readiness check"
fi
ok "ready"

END=$(date +%s)
echo
echo "${C_BOLD}${C_GREEN}Watify is back on $TARGET in $((END - START))s${C_RESET}"
echo "To move forward again later:  sudo FORCE_UPDATE=1 $APP_ROOT/install/update.sh"
