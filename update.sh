#!/usr/bin/env sh

# =========================================
# Address Analyzing Terminal Tool - Updater
# By Cesar Augusto Rodriguez Lara
# https://github.com/MrCesar107
# =========================================

REPO_URL="https://github.com/MrCesar107/address-analyzing-tool-cli.git"
GIT_BIN="${GIT_BIN:-git}"
PYTHON_BIN="${PYTHON_BIN:-}"
TARGET_BRANCH="${BRANCH:-}"

FORCE_UPDATE=false
BACKUP_ONLY=false
BACKUP_CREATED=0
CODE_UPDATED=0
STASH_CREATED=0
IN_ROLLBACK=0
ORIGINAL_COMMIT=""
VENV_PYTHON=""
PROJECT_DIR=""
BACKUP_DIR=""
LOG_FILE=""

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
    RED='\033[0;31m'
    GREEN='\033[0;32m'
    YELLOW='\033[1;33m'
    BLUE='\033[0;34m'
    NC='\033[0m'
else
    RED=''
    GREEN=''
    YELLOW=''
    BLUE=''
    NC=''
fi

# Capture script path at top level (required for zsh compatibility)
UPDATER_CMD="$0"
if [ -n "${BASH_VERSION:-}" ]; then
    eval 'SCRIPT_SOURCE="${BASH_SOURCE[0]:-$0}"'
elif [ -n "${ZSH_VERSION:-}" ]; then
    eval 'SCRIPT_SOURCE="${(%):-%x}"'
else
    SCRIPT_SOURCE="$0"
fi

is_sourced() {
    if [ -n "${BASH_VERSION:-}" ]; then
        eval '[ "${BASH_SOURCE[0]:-}" != "$0" ]'
        return $?
    elif [ -n "${ZSH_VERSION:-}" ]; then
        case "${ZSH_EVAL_CONTEXT:-}" in
            *:file|*:file:*) return 0 ;;
            *) return 1 ;;
        esac
    fi
    return 1
}

resolve_script_dir() {
    _rsd_src="$1"
    _rsd_hops=0
    while [ -L "$_rsd_src" ] && command -v readlink >/dev/null 2>&1; do
        _rsd_hops=$((_rsd_hops + 1))
        if [ "$_rsd_hops" -gt 40 ]; then
            printf '%s\n' "❌ Too many symlink levels while resolving updater path." >&2
            return 1
        fi
        _rsd_dir="$(cd -P "$(dirname -- "$_rsd_src")" >/dev/null 2>&1 && pwd)"
        _rsd_target="$(readlink "$_rsd_src")"
        case "$_rsd_target" in
            /*) _rsd_src="$_rsd_target" ;;
            *) _rsd_src="$_rsd_dir/$_rsd_target" ;;
        esac
    done
    cd -P "$(dirname -- "$_rsd_src")" >/dev/null 2>&1 && pwd
}

init_paths() {
    if [ -n "$SCRIPT_SOURCE" ] && [ -e "$SCRIPT_SOURCE" ]; then
        PROJECT_DIR="$(resolve_script_dir "$SCRIPT_SOURCE")" || return 1
    else
        PROJECT_DIR="$(pwd -P)"
    fi

    _timestamp="$(date '+%Y%m%d_%H%M%S')"
    LOG_FILE="$PROJECT_DIR/logs/update_${_timestamp}.log"

    if [ "$BACKUP_ONLY" = true ]; then
        BACKUP_DIR="$PROJECT_DIR/backup_${_timestamp}"
    else
        BACKUP_DIR=""
    fi
}

cleanup_on_exit() {
    if [ "$BACKUP_ONLY" != true ] && [ -n "${BACKUP_DIR:-}" ] && [ -d "$BACKUP_DIR" ]; then
        rm -rf "$BACKUP_DIR"
    fi
}

log() {
    _log_message="$1"
    if [ -z "${LOG_FILE:-}" ]; then
        return 0
    fi
    _log_dir="$(dirname -- "$LOG_FILE")"
    if [ -d "$_log_dir" ] || mkdir -p "$_log_dir" 2>/dev/null; then
        printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$_log_message" >> "$LOG_FILE" 2>/dev/null || true
    fi
}

print_status() {
    _ps_color="$1"
    _ps_message="$2"
    _ps_time="$(date '+%H:%M:%S')"
    if [ -n "$_ps_color" ]; then
        printf "${_ps_color}[%s] %s${NC}\n" "$_ps_time" "$_ps_message"
    else
        printf '[%s] %s\n' "$_ps_time" "$_ps_message"
    fi
    log "$_ps_message"
}

is_python3() {
    _py_cmd="$1"
    command -v "$_py_cmd" >/dev/null 2>&1 || return 1
    "$_py_cmd" -c 'import sys; raise SystemExit(0 if sys.version_info[0] == 3 else 1)' >/dev/null 2>&1
}

find_venv_python() {
    _fvp_dir="$1"
    if [ -x "$_fvp_dir/bin/python3" ]; then
        printf '%s\n' "$_fvp_dir/bin/python3"
        return 0
    elif [ -x "$_fvp_dir/bin/python" ]; then
        printf '%s\n' "$_fvp_dir/bin/python"
        return 0
    elif [ -x "$_fvp_dir/Scripts/python.exe" ]; then
        printf '%s\n' "$_fvp_dir/Scripts/python.exe"
        return 0
    fi
    return 1
}

detect_python3() {
    if [ -n "$PYTHON_BIN" ]; then
        if ! is_python3 "$PYTHON_BIN"; then
            print_status "$RED" "❌ Specified PYTHON_BIN ($PYTHON_BIN) is not a valid Python 3 interpreter"
            return 1
        fi
        return 0
    fi

    if is_python3 python3; then
        PYTHON_BIN="$(command -v python3)"
        return 0
    elif is_python3 python; then
        PYTHON_BIN="$(command -v python)"
        return 0
    fi

    print_status "$RED" "❌ Python 3 is not installed or not available in PATH"
    return 1
}

create_backup() {
    print_status "$YELLOW" "Creating backup of critical files..."

    if [ -z "${BACKUP_DIR:-}" ]; then
        _tmp_base="${TMPDIR:-/tmp}"
        _tmp_base="${_tmp_base%/}"
        [ -n "$_tmp_base" ] || _tmp_base="/tmp"
        BACKUP_DIR="$(mktemp -d "${_tmp_base}/aatt_backup_$(date '+%Y%m%d_%H%M%S').XXXXXX")" || return 1
    else
        mkdir -p "$BACKUP_DIR" || return 1
    fi
    BACKUP_CREATED=1

    if [ -f "$PROJECT_DIR/.env" ]; then
        cp "$PROJECT_DIR/.env" "$BACKUP_DIR/.env.backup" || return 1
        print_status "$GREEN" "✓ .env backup created"
    fi

    if [ -f "$PROJECT_DIR/scan_results.csv" ]; then
        cp "$PROJECT_DIR/scan_results.csv" "$BACKUP_DIR/scan_results.csv.backup" || return 1
        print_status "$GREEN" "✓ scan_results.csv backup created"
    fi

    if [ -d "$PROJECT_DIR/logs" ]; then
        cp -R "$PROJECT_DIR/logs" "$BACKUP_DIR/logs_backup" || return 1
        print_status "$GREEN" "✓ logs backup created"
    fi

    return 0
}

restore_backup() {
    if [ -z "${BACKUP_DIR:-}" ] || [ ! -d "$BACKUP_DIR" ]; then
        return 0
    fi

    print_status "$YELLOW" "Restoring critical files from backup..."

    if [ -f "$BACKUP_DIR/.env.backup" ]; then
        cp "$BACKUP_DIR/.env.backup" "$PROJECT_DIR/.env" || return 1
        print_status "$GREEN" "✓ .env restored"
    fi

    if [ -f "$BACKUP_DIR/scan_results.csv.backup" ]; then
        cp "$BACKUP_DIR/scan_results.csv.backup" "$PROJECT_DIR/scan_results.csv" || return 1
        print_status "$GREEN" "✓ scan_results.csv restored"
    fi

    if [ -d "$BACKUP_DIR/logs_backup" ]; then
        mkdir -p "$PROJECT_DIR/logs" || return 1
        _active_log_name="$(basename -- "$LOG_FILE")"
        ls -A "$BACKUP_DIR/logs_backup" | while IFS= read -r _log_entry; do
            [ -n "$_log_entry" ] || continue
            if [ "$_log_entry" = "$_active_log_name" ]; then
                continue
            fi
            cp -R "$BACKUP_DIR/logs_backup/$_log_entry" "$PROJECT_DIR/logs/" 2>/dev/null || true
        done
        print_status "$GREEN" "✓ logs restored"
    fi

    return 0
}

cleanup_backup() {
    if [ "$BACKUP_ONLY" = true ]; then
        return 0
    fi
    if [ -n "${BACKUP_DIR:-}" ] && [ -d "$BACKUP_DIR" ]; then
        rm -rf "$BACKUP_DIR"
        BACKUP_CREATED=0
        print_status "$GREEN" "✓ Temporary backup cleaned"
    fi
}

rollback() {
    if [ "$IN_ROLLBACK" -eq 1 ]; then
        exit 1
    fi
    IN_ROLLBACK=1

    print_status "$RED" "❌ Error detected. Starting rollback..."

    if [ "$CODE_UPDATED" -eq 1 ] && [ -n "$ORIGINAL_COMMIT" ]; then
        "$GIT_BIN" -C "$PROJECT_DIR" merge --abort >/dev/null 2>&1 || true
        if "$GIT_BIN" -C "$PROJECT_DIR" reset --hard "$ORIGINAL_COMMIT" >/dev/null 2>&1; then
            print_status "$YELLOW" "✓ Git state restored to $ORIGINAL_COMMIT"
        else
            print_status "$RED" "⚠️ Could not automatically reset Git to $ORIGINAL_COMMIT"
        fi
    fi

    if [ "$STASH_CREATED" -eq 1 ]; then
        if "$GIT_BIN" -C "$PROJECT_DIR" stash pop >/dev/null 2>&1; then
            print_status "$YELLOW" "✓ Stashed local changes restored"
        else
            print_status "$YELLOW" "⚠️ Local changes remain safely in git stash (run 'git stash list')"
        fi
        STASH_CREATED=0
    fi

    if [ "$BACKUP_CREATED" -eq 1 ]; then
        restore_backup || true
        cleanup_backup || true
    fi

    print_status "$RED" "❌ Rollback completed. Check logs for more details: $LOG_FILE"
    exit 1
}

check_prerequisites() {
    print_status "$BLUE" "Checking prerequisites..."

    if ! command -v "$GIT_BIN" >/dev/null 2>&1; then
        print_status "$RED" "❌ Git is not installed"
        return 1
    fi

    if ! "$GIT_BIN" -C "$PROJECT_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        print_status "$RED" "❌ Git repository not found at $PROJECT_DIR."
        return 1
    fi

    if ! "$GIT_BIN" -C "$PROJECT_DIR" remote get-url origin >/dev/null 2>&1; then
        print_status "$RED" "❌ Git remote 'origin' is not configured."
        return 1
    fi

    detect_python3 || return 1

    print_status "$GREEN" "✓ Prerequisites verified"
    return 0
}

resolve_target_branch() {
    if [ -n "$TARGET_BRANCH" ]; then
        return 0
    fi

    TARGET_BRANCH="$("$GIT_BIN" -C "$PROJECT_DIR" symbolic-ref --quiet --short HEAD 2>/dev/null || true)"
    if [ -z "$TARGET_BRANCH" ]; then
        _origin_head="$("$GIT_BIN" -C "$PROJECT_DIR" symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null || true)"
        if [ -n "$_origin_head" ]; then
            TARGET_BRANCH="${_origin_head#origin/}"
        else
            TARGET_BRANCH="main"
        fi
    fi
}

update_code() {
    resolve_target_branch
    print_status "$BLUE" "Updating code from origin/$TARGET_BRANCH..."

    ORIGINAL_COMMIT="$("$GIT_BIN" -C "$PROJECT_DIR" rev-parse HEAD)" || return 1
    log "Current commit: $ORIGINAL_COMMIT"

    # Fetch first so offline/auth errors fail before mutating working tree or stashing
    "$GIT_BIN" -C "$PROJECT_DIR" fetch origin "$TARGET_BRANCH" || return 1

    if [ "$FORCE_UPDATE" = true ]; then
        print_status "$YELLOW" "⚠️ Force update enabled: overwriting local tracked changes..."
        CODE_UPDATED=1
        "$GIT_BIN" -C "$PROJECT_DIR" reset --hard "origin/$TARGET_BRANCH" || return 1
    else
        if ! "$GIT_BIN" -C "$PROJECT_DIR" diff --quiet || ! "$GIT_BIN" -C "$PROJECT_DIR" diff --cached --quiet; then
            "$GIT_BIN" -C "$PROJECT_DIR" stash push -m "Auto-stash before update $(date '+%Y-%m-%d %H:%M:%S')" || return 1
            STASH_CREATED=1
            print_status "$YELLOW" "⚠️ Local changes saved in stash"
        fi

        CODE_UPDATED=1
        "$GIT_BIN" -C "$PROJECT_DIR" pull origin "$TARGET_BRANCH" || return 1
    fi

    print_status "$GREEN" "✓ Code updated from origin/$TARGET_BRANCH"
    return 0
}

ensure_venv_python() {
    _venv_dir="$PROJECT_DIR/venv"
    VENV_PYTHON=""

    if [ -d "$_venv_dir" ]; then
        if VENV_PYTHON="$(find_venv_python "$_venv_dir")" \
            && "$VENV_PYTHON" --version >/dev/null 2>&1 \
            && "$VENV_PYTHON" -m pip --version >/dev/null 2>&1; then
            print_status "$GREEN" "✓ Virtual environment detected"
            return 0
        fi
        print_status "$YELLOW" "⚠️ Existing virtual environment appears broken. Recreating..."
        rm -rf "$_venv_dir"
        VENV_PYTHON=""
    else
        print_status "$YELLOW" "⚠️ Virtual environment not found. Creating at $_venv_dir..."
    fi

    if ! "$PYTHON_BIN" -m venv "$_venv_dir"; then
        rm -rf "$_venv_dir"
        print_status "$RED" "❌ Failed to create virtual environment at $_venv_dir"
        print_status "$YELLOW" "   On Debian/Ubuntu, you may need: sudo apt install python3-venv"
        return 1
    fi

    if ! VENV_PYTHON="$(find_venv_python "$_venv_dir")"; then
        print_status "$RED" "❌ Virtual environment created, but Python executable not found in $_venv_dir"
        return 1
    fi

    print_status "$GREEN" "✓ Virtual environment ready"
    return 0
}

update_dependencies() {
    print_status "$BLUE" "Checking and updating dependencies..."

    ensure_venv_python || return 1

    if ! "$VENV_PYTHON" -m pip install --upgrade pip; then
        print_status "$YELLOW" "⚠️ Could not upgrade pip; continuing with the installed version..."
    fi

    if [ -f "$PROJECT_DIR/requirements.txt" ]; then
        "$VENV_PYTHON" -m pip install -r "$PROJECT_DIR/requirements.txt" --upgrade || return 1
        print_status "$GREEN" "✓ Dependencies updated"
    else
        print_status "$YELLOW" "⚠️ requirements.txt not found"
    fi

    return 0
}

verify_installation() {
    print_status "$BLUE" "Verifying installation..."

    _verify_py="${VENV_PYTHON:-$PYTHON_BIN}"
    if [ -z "$_verify_py" ]; then
        detect_python3 || return 1
        _verify_py="$PYTHON_BIN"
    fi

    if [ -f "$PROJECT_DIR/main.py" ]; then
        "$_verify_py" -m py_compile "$PROJECT_DIR/main.py" || return 1
        print_status "$GREEN" "✓ main.py compiles correctly"
    else
        print_status "$RED" "❌ main.py not found in $PROJECT_DIR"
        return 1
    fi

    (
        cd "$PROJECT_DIR" || exit 1
        "$_verify_py" -c '
import sys
sys.path.insert(0, sys.argv[1])
try:
    from src.scanners.hybrid_analysis import HybridAnalysisScanner
    from src.scanners.recorded_future import RecordedFutureScanner
    from src.config.settings import settings
    print("✓ Critical imports verified")
except Exception as e:
    print(f"❌ Import error: {e}", file=sys.stderr)
    sys.exit(1)
' "$PROJECT_DIR"
    ) || return 1

    print_status "$GREEN" "✓ Installation verified correctly"
    return 0
}

main() {
    init_paths || exit 1
    mkdir -p "$PROJECT_DIR/logs"

    print_status "$BLUE" "🚀 Starting Address Analyzing Tool update..."

    check_prerequisites || exit 1

    trap cleanup_on_exit EXIT
    trap rollback INT TERM

    create_backup || rollback
    update_code || rollback
    update_dependencies || rollback
    restore_backup || rollback
    verify_installation || rollback

    cleanup_backup

    trap - INT TERM

    print_status "$GREEN" "🎉 Update completed successfully!"
    print_status "$BLUE" "📝 Log saved in: $LOG_FILE"

    _new_commit="$("$GIT_BIN" -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || true)"
    if [ -n "$_new_commit" ]; then
        if [ "$_new_commit" = "$ORIGINAL_COMMIT" ]; then
            print_status "$BLUE" "📌 Already up to date at commit: $_new_commit"
        else
            print_status "$BLUE" "📌 Updated commit: $ORIGINAL_COMMIT -> $_new_commit"
        fi
        print_status "$BLUE" "📝 Latest changes:"
        "$GIT_BIN" -C "$PROJECT_DIR" log --oneline -5
    fi

    if [ "$STASH_CREATED" -eq 1 ]; then
        print_status "$YELLOW" "📌 Note: Your previous local changes were saved in git stash (run 'git stash pop' to re-apply)."
    fi
}

show_help() {
    cat << EOF
Address Analyzing Tool - Update Script

Usage: $UPDATER_CMD [OPTIONS]

Options:
  -h, --help            Show this help
  -f, --force           Force update (overwrites local tracked changes)
  -b, --backup          Only create backup without updating
  --branch <BRANCH>     Update from a specific remote branch (default: current branch)

Environment variables:
  BRANCH                Same as --branch
  PYTHON_BIN            Explicit Python 3 executable to use
  GIT_BIN               Explicit Git executable to use

Examples:
  $UPDATER_CMD                    # Normal update
  $UPDATER_CMD --force            # Force update
  $UPDATER_CMD --backup           # Backup only
  $UPDATER_CMD --branch main      # Update from main branch
EOF
}

if ! is_sourced; then
    set -eu

    while [ $# -gt 0 ]; do
        case "$1" in
            -h|--help)
                show_help
                exit 0
                ;;
            -f|--force)
                FORCE_UPDATE=true
                shift
                ;;
            -b|--backup)
                BACKUP_ONLY=true
                shift
                ;;
            --branch)
                if [ $# -lt 2 ] || [ -z "$2" ]; then
                    printf '%s\n' "❌ --branch requires a non-empty branch name." >&2
                    exit 1
                fi
                TARGET_BRANCH="$2"
                shift 2
                ;;
            --branch=*)
                TARGET_BRANCH="${1#--branch=}"
                if [ -z "$TARGET_BRANCH" ]; then
                    printf '%s\n' "❌ --branch requires a non-empty branch name." >&2
                    exit 1
                fi
                shift
                ;;
            *)
                printf '%s\n' "❌ Unknown option: $1" >&2
                show_help >&2
                exit 1
                ;;
        esac
    done

    if [ "$BACKUP_ONLY" = true ]; then
        init_paths || exit 1
        mkdir -p "$PROJECT_DIR/logs"
        print_status "$BLUE" "🔄 Creating backup only..."
        create_backup
        print_status "$GREEN" "✓ Backup created in: $BACKUP_DIR"
    else
        main
    fi
fi
