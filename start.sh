#!/usr/bin/env sh
set -eu

cd "$(dirname "$0")"
port=
mirror=default
browser=yes
mobile=no
offline=no
lan_host=""
tls_cert=""
tls_key=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --port) [ "$#" -ge 2 ] || { printf '%s\n' '--port requires a value.' >&2; exit 2; }; port="$2"; shift 2 ;;
        --mirror) [ "$#" -ge 2 ] || { printf '%s\n' '--mirror requires a value.' >&2; exit 2; }; mirror="$2"; shift 2 ;;
        --no-browser) browser=no; shift ;;
        --offline) offline=yes; shift ;;
        --mobile|--lan) mobile=yes; shift ;;
        --lan-host) [ "$#" -ge 2 ] || { printf '%s\n' '--lan-host requires a value.' >&2; exit 2; }; lan_host="$2"; shift 2 ;;
        --tls-cert) [ "$#" -ge 2 ] || { printf '%s\n' '--tls-cert requires a value.' >&2; exit 2; }; tls_cert="$2"; shift 2 ;;
        --tls-key) [ "$#" -ge 2 ] || { printf '%s\n' '--tls-key requires a value.' >&2; exit 2; }; tls_key="$2"; shift 2 ;;
        *) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
    esac
done
case "$mirror" in default|cn) ;; *) printf '%s\n' 'Mirror must be default or cn.' >&2; exit 2 ;; esac
case "$port" in *[!0-9]*) printf '%s\n' 'Port must be an integer.' >&2; exit 2 ;; esac
if [ -n "$port" ] && { [ "$port" -lt 1 ] || [ "$port" -gt 65535 ]; }; then
    printf '%s\n' 'Port must be between 1 and 65535.' >&2
    exit 2
fi
case "${COMPANION_OFFLINE:-}" in
    1|true|TRUE|True|yes|YES|Yes|on|ON|On) offline=yes ;;
esac

venv_python=.venv/bin/python
if [ ! -x "$venv_python" ]; then
    if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
        printf '%s\n' 'Install Python 3.12 or later, then start again.' >&2
        exit 1
    fi
    if command -v uv >/dev/null 2>&1; then
        uv venv --python "$(command -v python3)" .venv
    else
        python3 -m venv .venv
    fi
fi
if ! "$venv_python" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    printf '%s\n' '.venv requires Python 3.12 or later. Recreate the environment before starting.' >&2
    exit 1
fi

# Install the locked packages, and only when the lock changed since the last start.
lock=services/api/requirements.lock
stamp=.venv/.requirements.sha256
wanted=$("$venv_python" -c 'import hashlib, pathlib; print(hashlib.sha256(pathlib.Path("services/api/requirements.lock").read_bytes()).hexdigest())')
if [ "$(cat "$stamp" 2>/dev/null || true)" != "$wanted" ] || ! "$venv_python" -c 'import fastapi, uvicorn' 2>/dev/null; then
    if [ "$offline" = yes ]; then
        printf '%s\n' 'Start once without --offline to install the Python packages.' >&2
        exit 1
    fi
    set -- --require-hashes -r "$lock"
    if [ "$mirror" = cn ]; then set -- "$@" --index-url https://pypi.tuna.tsinghua.edu.cn/simple; fi
    if command -v uv >/dev/null 2>&1; then
        uv pip install --python "$venv_python" "$@"
    else
        "$venv_python" -m pip install "$@"
    fi
    printf '%s' "$wanted" > "$stamp"
fi

if [ ! -f apps/web/dist/index.html ]; then
    if [ "$offline" = yes ]; then
        printf '%s\n' 'Start once without --offline to build the web app.' >&2
        exit 1
    fi
    if ! command -v npx >/dev/null 2>&1; then
        printf '%s\n' 'Install Node.js 24 to build the web app from source.' >&2
        exit 1
    fi
    npx --yes npm@11.21.2 ci
    npx --yes npm@11.21.2 run build --workspace web
fi

# The launcher owns everything from here on: port, browser, phone mode and HTTPS.
PYTHONPATH="$(pwd)/services/api"
export PYTHONPATH
set -- -m app.launch
if [ -n "$port" ]; then set -- "$@" --port "$port"; fi
if [ "$browser" = no ]; then set -- "$@" --no-browser; fi
if [ "$mobile" = yes ]; then set -- "$@" --mobile; fi
if [ "$offline" = yes ]; then set -- "$@" --offline; fi
if [ -n "$lan_host" ]; then set -- "$@" --lan-host "$lan_host"; fi
if [ -n "$tls_cert" ]; then set -- "$@" --tls-cert "$tls_cert"; fi
if [ -n "$tls_key" ]; then set -- "$@" --tls-key "$tls_key"; fi
exec "$venv_python" "$@"
