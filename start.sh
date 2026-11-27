#!/usr/bin/env sh
set -eu

cd "$(dirname "$0")"
port=8000
mirror=default
browser=yes
mobile=no
lan_host=""
tls_cert=""
tls_key=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --port) [ "$#" -ge 2 ] || { printf '%s\n' '--port requires a value.' >&2; exit 2; }; port="$2"; shift 2 ;;
        --mirror) [ "$#" -ge 2 ] || { printf '%s\n' '--mirror requires a value.' >&2; exit 2; }; mirror="$2"; shift 2 ;;
        --no-browser) browser=no; shift ;;
        --mobile|--lan) mobile=yes; shift ;;
        --lan-host) [ "$#" -ge 2 ] || { printf '%s\n' '--lan-host requires a value.' >&2; exit 2; }; lan_host="$2"; shift 2 ;;
        --tls-cert) [ "$#" -ge 2 ] || { printf '%s\n' '--tls-cert requires a value.' >&2; exit 2; }; tls_cert="$2"; shift 2 ;;
        --tls-key) [ "$#" -ge 2 ] || { printf '%s\n' '--tls-key requires a value.' >&2; exit 2; }; tls_key="$2"; shift 2 ;;
        *) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
    esac
done
case "$mirror" in default|cn) ;; *) printf '%s\n' 'Mirror must be default or cn.' >&2; exit 2 ;; esac
case "$port" in ''|*[!0-9]*) printf '%s\n' 'Port must be an integer.' >&2; exit 2 ;; esac
if [ "$port" -lt 1 ] || [ "$port" -gt 65535 ]; then
    printf '%s\n' 'Port must be between 1 and 65535.' >&2
    exit 2
fi
case "${COMPANION_LAN_ACCESS:-}" in
    1|true|TRUE|True|yes|YES|Yes|on|ON|On) mobile=yes ;;
esac
if { [ -n "$tls_cert" ] && [ -z "$tls_key" ]; } || { [ -z "$tls_cert" ] && [ -n "$tls_key" ]; }; then
    printf '%s\n' 'Provide both --tls-cert and --tls-key together to enable HTTPS.' >&2
    exit 2
fi
use_tls=no
if [ -n "$tls_cert" ] && [ -n "$tls_key" ]; then
    if [ ! -f "$tls_cert" ]; then
        printf 'TLS certificate file not found: %s\n' "$tls_cert" >&2
        exit 2
    fi
    if [ ! -f "$tls_key" ]; then
        printf 'TLS private key file not found: %s\n' "$tls_key" >&2
        exit 2
    fi
    use_tls=yes
fi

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

set -- -r services/api/requirements.txt
if [ "$mirror" = cn ]; then set -- "$@" --index-url https://pypi.tuna.tsinghua.edu.cn/simple; fi
if command -v uv >/dev/null 2>&1; then
    uv pip install --python "$venv_python" "$@"
else
    "$venv_python" -m pip install "$@"
fi

if [ ! -f apps/web/dist/index.html ]; then
    if ! command -v npx >/dev/null 2>&1; then
        printf '%s\n' 'Install Node.js 24 to build the web app from source.' >&2
        exit 1
    fi
    npx --yes npm@11.21.2 ci
    npx --yes npm@11.21.2 run build --workspace web
fi

bind_host=127.0.0.1
if [ "$mobile" = yes ]; then
    bind_host=0.0.0.0
fi

if ! "$venv_python" - "$bind_host" "$port" <<'PY'
import socket
import sys

with socket.socket() as listener:
    if sys.platform == 'win32':
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind((sys.argv[1], int(sys.argv[2])))
        listener.listen(1)
    except OSError:
        raise SystemExit(1) from None
PY
then
    if [ "$mobile" = yes ]; then
        printf 'Cannot bind LAN port %s. Close the other app or choose a different port.\n' "$port" >&2
    else
        printf 'Cannot bind loopback port %s. Close the other app or choose a different port.\n' "$port" >&2
    fi
    exit 1
fi

export PYTHONPATH="$(pwd)/services/api"
export COMPANION_PORT="$port"
if [ "$mobile" = yes ]; then
    export COMPANION_LAN_ACCESS=1
fi
if [ -n "$lan_host" ]; then
    export COMPANION_LAN_HOST="$lan_host"
fi
scheme=http
if [ "$use_tls" = yes ]; then
    export COMPANION_TLS_ENABLED=1
    scheme=https
fi

if [ "$browser" = yes ]; then
    "$venv_python" - "$scheme" "$port" <<'PY' &
import ssl
import sys
import time
import webbrowser
from urllib.error import URLError
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

address = f"{sys.argv[1]}://127.0.0.1:{sys.argv[2]}"
handlers = [ProxyHandler({})]
if address.startswith("https://"):
    handlers.append(HTTPSHandler(context=ssl._create_unverified_context()))
opener = build_opener(*handlers)
deadline = time.monotonic() + 30
while time.monotonic() < deadline:
    try:
        with opener.open(f"{address}/healthz", timeout=1) as response:
            if response.status == 200:
                webbrowser.open(address)
                break
    except URLError:
        time.sleep(0.25)
PY
fi

if [ "$mobile" = yes ]; then
    printf '[Companion Space] Mobile LAN mode enabled on %s:%s (connect phone on the same Wi-Fi; allow TCP %s in firewall).\n' "$bind_host" "$port" "$port"
fi

set -- -m uvicorn app.main:app --host "$bind_host" --port "$port" --no-proxy-headers
if [ "$use_tls" = yes ]; then
    set -- "$@" --ssl-certfile "$tls_cert" --ssl-keyfile "$tls_key"
fi
exec "$venv_python" "$@"
