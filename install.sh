#!/usr/bin/env sh

# =========================================
# Address Analyzing Terminal Tool - Installer
# By Cesar Augusto Rodriguez Lara
# https://github.com/MrCesar107
# =========================================

set -eu

SCRIPT_NAME="address_analyzing_tool"
MAIN_SCRIPT="main.py"
WRAPPER_SCRIPT=""
EXPLICIT_INSTALL_DIR=0
INSTALL_DIR="${INSTALL_DIR:-}"
PYTHON_BIN="${PYTHON_BIN:-}"

# Capture script path at top level (required for zsh compatibility)
INSTALLER_CMD="$0"
if [ -n "${BASH_VERSION:-}" ]; then
    eval 'SCRIPT_SOURCE="${BASH_SOURCE[0]:-$0}"'
elif [ -n "${ZSH_VERSION:-}" ]; then
    eval 'SCRIPT_SOURCE="${(%):-%x}"'
else
    SCRIPT_SOURCE="$0"
fi

if [ -n "$INSTALL_DIR" ]; then
    EXPLICIT_INSTALL_DIR=1
fi

show_help() {
    cat << EOF
Address Analyzing Tool - Installer

Usage: $INSTALLER_CMD [OPTIONS]

Options:
  --install-dir <DIR>   Install the global wrapper command into <DIR>
  --user                Install into your user bin directory (~/.local/bin) without sudo
  -h, --help            Show this help message

Environment variables:
  INSTALL_DIR           Same as --install-dir
  PYTHON_BIN            Explicit Python 3 executable to use
EOF
}

cleanup() {
    if [ -n "${WRAPPER_SCRIPT:-}" ] && [ -f "$WRAPPER_SCRIPT" ]; then
        rm -f "$WRAPPER_SCRIPT"
    fi
}

trap cleanup EXIT
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM

resolve_script_dir() {
    _rsd_src="$1"
    _rsd_hops=0
    while [ -L "$_rsd_src" ] && command -v readlink >/dev/null 2>&1; do
        _rsd_hops=$((_rsd_hops + 1))
        if [ "$_rsd_hops" -gt 40 ]; then
            printf '%s\n' "❌ Too many symlink levels while resolving installer path." >&2
            exit 1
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

shell_quote() {
    _sq_q="'"
    _sq_in="$1"
    _sq_out=""
    while :; do
        case "$_sq_in" in
            *"$_sq_q"*)
                _sq_out="${_sq_out}${_sq_in%%"$_sq_q"*}${_sq_q}\\${_sq_q}${_sq_q}"
                _sq_in="${_sq_in#*"$_sq_q"}"
                ;;
            *)
                _sq_out="${_sq_out}${_sq_in}"
                break
                ;;
        esac
    done
    printf '%s%s%s' "$_sq_q" "$_sq_out" "$_sq_q"
}

dir_in_path() {
    _dip_dir="${1%/}"
    [ -n "$_dip_dir" ] || _dip_dir="/"
    case ":${PATH:-}:" in
        *":$_dip_dir:"*|*":$_dip_dir/:"*) return 0 ;;
    esac
    if [ -d "$_dip_dir" ]; then
        _dip_phys="$(cd -P "$_dip_dir" >/dev/null 2>&1 && pwd || true)"
        if [ -n "$_dip_phys" ]; then
            case ":${PATH:-}:" in
                *":$_dip_phys:"*|*":$_dip_phys/:"*) return 0 ;;
            esac
        fi
    fi
    return 1
}

is_path_writable() {
    _ipw_dir="$1"
    while [ ! -e "$_ipw_dir" ]; do
        _ipw_parent="$(dirname -- "$_ipw_dir")"
        if [ "$_ipw_parent" = "$_ipw_dir" ]; then
            return 1
        fi
        _ipw_dir="$_ipw_parent"
    done
    [ -d "$_ipw_dir" ] && [ -w "$_ipw_dir" ]
}

same_file_path() {
    _sf1_dir="$(cd -P "$(dirname -- "$1")" >/dev/null 2>&1 && pwd)" || return 1
    _sf2_dir="$(cd -P "$(dirname -- "$2")" >/dev/null 2>&1 && pwd)" || return 1
    [ "$_sf1_dir/$(basename -- "$1")" = "$_sf2_dir/$(basename -- "$2")" ]
}

get_user_bin_dir() {
    if [ -n "${XDG_BIN_HOME:-}" ]; then
        printf '%s\n' "${XDG_BIN_HOME%/}"
    elif [ -n "${HOME:-}" ] && dir_in_path "$HOME/.local/bin"; then
        printf '%s\n' "$HOME/.local/bin"
    elif [ -n "${HOME:-}" ] && dir_in_path "$HOME/bin"; then
        printf '%s\n' "$HOME/bin"
    elif [ -n "${HOME:-}" ]; then
        printf '%s\n' "$HOME/.local/bin"
    else
        return 1
    fi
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

find_elevation_cmd() {
    if command -v sudo >/dev/null 2>&1; then
        if sudo -n true >/dev/null 2>&1 || [ -t 0 ]; then
            printf '%s\n' "sudo"
            return 0
        fi
    fi
    if command -v doas >/dev/null 2>&1 && [ -t 0 ]; then
        printf '%s\n' "doas"
        return 0
    fi
    return 1
}

check_target_not_dir() {
    _ctnd_target="$1"
    if [ -d "$_ctnd_target" ]; then
        printf '%s\n' "❌ Cannot install wrapper at $_ctnd_target because a directory already exists there." >&2
        printf '%s\n' "   If this is from an older installation, back up any .env file inside it and remove the directory first." >&2
        return 1
    fi
    return 0
}

install_wrapper_direct() {
    _iwd_dir="$1"
    _iwd_target="${_iwd_dir%/}/$SCRIPT_NAME"
    check_target_not_dir "$_iwd_target" || return 1
    mkdir -p "$_iwd_dir" || return 1
    if [ -L "$_iwd_target" ]; then
        rm -f "$_iwd_target" || return 1
    fi
    cp "$WRAPPER_SCRIPT" "$_iwd_target" && chmod 755 "$_iwd_target"
}

install_wrapper_elevated() {
    _iwe_dir="$1"
    _iwe_cmd="$2"
    _iwe_target="${_iwe_dir%/}/$SCRIPT_NAME"
    check_target_not_dir "$_iwe_target" || return 1
    "$_iwe_cmd" mkdir -p "$_iwe_dir" || return 1
    if [ -L "$_iwe_target" ]; then
        "$_iwe_cmd" rm -f "$_iwe_target" || return 1
    fi
    "$_iwe_cmd" cp "$WRAPPER_SCRIPT" "$_iwe_target" && "$_iwe_cmd" chmod 755 "$_iwe_target"
}

USER_BIN_DIR="$(get_user_bin_dir || true)"

# Parse CLI arguments
while [ $# -gt 0 ]; do
    case "$1" in
        -h|--help)
            show_help
            exit 0
            ;;
        --user)
            if [ -z "$USER_BIN_DIR" ]; then
                printf '%s\n' "❌ Could not determine user bin directory (HOME is not set)." >&2
                exit 1
            fi
            INSTALL_DIR="$USER_BIN_DIR"
            EXPLICIT_INSTALL_DIR=1
            shift
            ;;
        --install-dir)
            if [ $# -lt 2 ] || [ -z "$2" ]; then
                printf '%s\n' "❌ --install-dir requires a non-empty directory path." >&2
                exit 1
            fi
            INSTALL_DIR="$2"
            EXPLICIT_INSTALL_DIR=1
            shift 2
            ;;
        --install-dir=*)
            INSTALL_DIR="${1#--install-dir=}"
            if [ -z "$INSTALL_DIR" ]; then
                printf '%s\n' "❌ --install-dir requires a non-empty directory path." >&2
                exit 1
            fi
            EXPLICIT_INSTALL_DIR=1
            shift
            ;;
        *)
            printf '%s\n' "❌ Unknown option: $1" >&2
            printf '%s\n' "Run '$INSTALLER_CMD --help' for usage." >&2
            exit 1
            ;;
    esac
done

# Normalize explicit INSTALL_DIR if provided
if [ -n "$INSTALL_DIR" ]; then
    case "$INSTALL_DIR" in
        "~")
            if [ -z "${HOME:-}" ]; then
                printf '%s\n' "❌ Cannot expand '~': HOME is not set." >&2
                exit 1
            fi
            INSTALL_DIR="$HOME"
            ;;
        "~/"*)
            if [ -z "${HOME:-}" ]; then
                printf '%s\n' "❌ Cannot expand '~/': HOME is not set." >&2
                exit 1
            fi
            INSTALL_DIR="$HOME/${INSTALL_DIR#~/}"
            ;;
    esac
    case "$INSTALL_DIR" in
        /*) ;;
        *) INSTALL_DIR="$(pwd)/$INSTALL_DIR" ;;
    esac
    if [ "$INSTALL_DIR" != "/" ]; then
        INSTALL_DIR="${INSTALL_DIR%/}"
    fi
fi

# Resolve project directory from the installer's own location
if [ -n "$SCRIPT_SOURCE" ] && [ -e "$SCRIPT_SOURCE" ]; then
    PROJECT_DIR="$(resolve_script_dir "$SCRIPT_SOURCE")"
else
    PROJECT_DIR="$(pwd -P)"
fi

# Validate project files
if [ ! -f "$PROJECT_DIR/$MAIN_SCRIPT" ]; then
    printf '%s\n' "❌ $MAIN_SCRIPT not found in $PROJECT_DIR." >&2
    exit 1
fi

if [ ! -f "$PROJECT_DIR/requirements.txt" ]; then
    printf '%s\n' "❌ requirements.txt not found in $PROJECT_DIR." >&2
    exit 1
fi

# Detect Python 3 interpreter
if [ -n "$PYTHON_BIN" ]; then
    if ! is_python3 "$PYTHON_BIN"; then
        printf '%s\n' "❌ Specified PYTHON_BIN ($PYTHON_BIN) is not a valid Python 3 interpreter." >&2
        exit 1
    fi
elif is_python3 python3; then
    PYTHON_BIN="$(command -v python3)"
elif is_python3 python; then
    PYTHON_BIN="$(command -v python)"
else
    printf '%s\n' "❌ Python 3 is not installed or not available in PATH." >&2
    exit 1
fi

# Create or verify virtual environment
VENV_DIR="$PROJECT_DIR/venv"
VENV_PYTHON=""

if [ -d "$VENV_DIR" ]; then
    if VENV_PYTHON="$(find_venv_python "$VENV_DIR")" \
        && "$VENV_PYTHON" --version >/dev/null 2>&1 \
        && "$VENV_PYTHON" -m pip --version >/dev/null 2>&1; then
        printf '%s\n' "✅ Virtual environment already exists."
    else
        printf '%s\n' "⚠️ Existing virtual environment at $VENV_DIR appears broken or incomplete. Recreating..."
        rm -rf "$VENV_DIR"
        VENV_PYTHON=""
    fi
fi

if [ -z "$VENV_PYTHON" ]; then
    printf '%s\n' "📌 Creating virtual environment..."
    if ! "$PYTHON_BIN" -m venv "$VENV_DIR"; then
        rm -rf "$VENV_DIR"
        printf '%s\n' "❌ Failed to create virtual environment." >&2
        printf '%s\n' "   On Debian/Ubuntu, you may need: sudo apt install python3-venv" >&2
        exit 1
    fi

    if ! VENV_PYTHON="$(find_venv_python "$VENV_DIR")"; then
        printf '%s\n' "❌ Virtual environment was created, but Python executable was not found in $VENV_DIR." >&2
        exit 1
    fi
fi

# Install dependencies inside the virtual environment
printf '%s\n' "📦 Installing dependencies..."
if ! "$VENV_PYTHON" -m pip install --upgrade pip; then
    printf '%s\n' "⚠️ Could not upgrade pip; continuing with the installed version..." >&2
fi
"$VENV_PYTHON" -m pip install -r "$PROJECT_DIR/requirements.txt"

if [ -f "$PROJECT_DIR/.env" ]; then
    printf '%s\n' "🔑 Environment file detected at $PROJECT_DIR/.env."
else
    printf '%s\n' "⚠️ No .env file found at $PROJECT_DIR/.env. Remember to create one with your API keys."
fi

# Build portable wrapper script
QUOTED_PROJECT_DIR="$(shell_quote "$PROJECT_DIR")"
QUOTED_MAIN_SCRIPT="$(shell_quote "$MAIN_SCRIPT")"

TMP_BASE="${TMPDIR:-/tmp}"
TMP_BASE="${TMP_BASE%/}"
[ -n "$TMP_BASE" ] || TMP_BASE="/tmp"
WRAPPER_SCRIPT="$(mktemp "${TMP_BASE}/${SCRIPT_NAME}.XXXXXX")"

{
    printf '%s\n' '#!/usr/bin/env sh'
    printf '%s\n' 'set -eu'
    printf '\n'
    printf 'PROJECT_DIR=%s\n' "$QUOTED_PROJECT_DIR"
    printf 'MAIN_SCRIPT=%s\n' "$QUOTED_MAIN_SCRIPT"
    cat << 'EOF'
VENV_DIR="$PROJECT_DIR/venv"

if [ -x "$VENV_DIR/bin/python3" ]; then
    PYTHON_BIN="$VENV_DIR/bin/python3"
elif [ -x "$VENV_DIR/bin/python" ]; then
    PYTHON_BIN="$VENV_DIR/bin/python"
elif [ -x "$VENV_DIR/Scripts/python.exe" ]; then
    PYTHON_BIN="$VENV_DIR/Scripts/python.exe"
else
    printf '%s\n' "❌ Virtual environment not found at $VENV_DIR. Please re-run install.sh." >&2
    exit 1
fi

if [ ! -f "$PROJECT_DIR/$MAIN_SCRIPT" ]; then
    printf '%s\n' "❌ $MAIN_SCRIPT not found at $PROJECT_DIR/$MAIN_SCRIPT. Please re-run install.sh." >&2
    exit 1
fi

exec "$PYTHON_BIN" "$PROJECT_DIR/$MAIN_SCRIPT" ${1+"$@"}
EOF
} > "$WRAPPER_SCRIPT"

chmod 755 "$WRAPPER_SCRIPT"

# Install wrapper script
CURRENT_UID="$(id -u 2>/dev/null || printf '%s' "1")"
INSTALLED_PATH=""

if [ "$EXPLICIT_INSTALL_DIR" -eq 1 ]; then
    if is_path_writable "$INSTALL_DIR" || [ "$CURRENT_UID" -eq 0 ]; then
        install_wrapper_direct "$INSTALL_DIR"
    elif ELEVATE_CMD="$(find_elevation_cmd)"; then
        printf '%s\n' "🔐 Installing to $INSTALL_DIR using $ELEVATE_CMD..."
        install_wrapper_elevated "$INSTALL_DIR" "$ELEVATE_CMD"
    else
        printf '%s\n' "❌ Cannot write to $INSTALL_DIR and no privilege escalation tool is available." >&2
        exit 1
    fi
    INSTALLED_PATH="${INSTALL_DIR%/}/$SCRIPT_NAME"
else
    if [ -n "${PREFIX:-}" ] && [ -d "$PREFIX/bin" ] && [ -w "$PREFIX/bin" ]; then
        INSTALL_DIR="${PREFIX%/}/bin"
        install_wrapper_direct "$INSTALL_DIR"
        INSTALLED_PATH="${INSTALL_DIR%/}/$SCRIPT_NAME"
    elif [ "$CURRENT_UID" -eq 0 ]; then
        if install_wrapper_direct "/usr/local/bin"; then
            INSTALL_DIR="/usr/local/bin"
            INSTALLED_PATH="/usr/local/bin/$SCRIPT_NAME"
        elif [ -n "$USER_BIN_DIR" ]; then
            printf '%s\n' "⚠️ Could not install to /usr/local/bin; falling back to $USER_BIN_DIR..." >&2
            INSTALL_DIR="$USER_BIN_DIR"
            install_wrapper_direct "$INSTALL_DIR"
            INSTALLED_PATH="${INSTALL_DIR%/}/$SCRIPT_NAME"
        else
            printf '%s\n' "❌ Failed to install $SCRIPT_NAME." >&2
            exit 1
        fi
    elif is_path_writable "/usr/local/bin" && dir_in_path "/usr/local/bin"; then
        INSTALL_DIR="/usr/local/bin"
        install_wrapper_direct "$INSTALL_DIR"
        INSTALLED_PATH="/usr/local/bin/$SCRIPT_NAME"
    elif [ -n "$USER_BIN_DIR" ] && dir_in_path "$USER_BIN_DIR" \
        && [ ! -e "/usr/local/bin/$SCRIPT_NAME" ] && [ ! -L "/usr/local/bin/$SCRIPT_NAME" ]; then
        INSTALL_DIR="$USER_BIN_DIR"
        install_wrapper_direct "$INSTALL_DIR"
        INSTALLED_PATH="${INSTALL_DIR%/}/$SCRIPT_NAME"
    else
        if ELEVATE_CMD="$(find_elevation_cmd)"; then
            printf '%s\n' "🔐 Installing globally to /usr/local/bin using $ELEVATE_CMD..."
            if install_wrapper_elevated "/usr/local/bin" "$ELEVATE_CMD"; then
                INSTALL_DIR="/usr/local/bin"
                INSTALLED_PATH="/usr/local/bin/$SCRIPT_NAME"
            elif [ -n "$USER_BIN_DIR" ]; then
                printf '%s\n' "⚠️ Could not install to /usr/local/bin; falling back to $USER_BIN_DIR..." >&2
            fi
        fi

        if [ -z "$INSTALLED_PATH" ]; then
            if [ -z "$USER_BIN_DIR" ]; then
                printf '%s\n' "❌ Could not determine a writable installation directory. Use --install-dir <DIR>." >&2
                exit 1
            fi
            INSTALL_DIR="$USER_BIN_DIR"
            install_wrapper_direct "$INSTALL_DIR"
            INSTALLED_PATH="${INSTALL_DIR%/}/$SCRIPT_NAME"
        fi
    fi
fi

printf '%s\n' "✅ Installation completed successfully."
printf '%s\n' "📍 Command installed at: $INSTALLED_PATH"

if ! dir_in_path "$INSTALL_DIR"; then
    _shell_name="$(basename -- "${SHELL:-sh}")"
    case "$_shell_name" in
        zsh)  _rc_file="~/.zshrc" ;;
        bash) _rc_file="~/.bashrc" ;;
        fish) _rc_file="~/.config/fish/config.fish" ;;
        *)    _rc_file="~/.profile" ;;
    esac
    printf '\n%s\n' "⚠️ $INSTALL_DIR is not currently in your PATH."
    if [ "$_shell_name" = "fish" ]; then
        printf '%s\n' "   Add it by running:"
        printf '   fish_add_path %s\n' "$(shell_quote "$INSTALL_DIR")"
    else
        printf '%s\n' "   Add it to $_rc_file:"
        printf '   export PATH="%s:$PATH"\n' "$INSTALL_DIR"
        printf '%s\n' "   Then restart your shell or run: source $_rc_file"
    fi
fi

RESOLVED_CMD="$(command -v "$SCRIPT_NAME" 2>/dev/null || true)"
if [ -n "$RESOLVED_CMD" ] && ! same_file_path "$RESOLVED_CMD" "$INSTALLED_PATH"; then
    printf '\n%s\n' "⚠️ Another '$SCRIPT_NAME' was found earlier in PATH at: $RESOLVED_CMD"
    printf '%s\n' "   It may shadow the newly installed wrapper at: $INSTALLED_PATH"
fi

printf '\n%s\n' "🔄 You can now use the tool globally by running:"
printf '%s\n' "    $SCRIPT_NAME --help"
printf '%s\n' "    $SCRIPT_NAME --url https://example.com --engine HybridAnalysis"

printf '\n%s\n' "📌 Note: If you encounter any issues, ensure:"
printf '%s\n' "- The virtual environment exists at $PROJECT_DIR/venv."
printf '%s\n' "- The .env file at $PROJECT_DIR/.env contains the required API keys."
