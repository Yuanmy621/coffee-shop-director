#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if command -v pnpm >/dev/null 2>&1; then
    pnpm_cmd=(pnpm)
elif command -v corepack >/dev/null 2>&1; then
    pnpm_cmd=(corepack pnpm)
else
    echo "缺少必需命令：pnpm（或启用 corepack）" >&2
    exit 1
fi
server_dir="$root/coffee-director-server"
configured_port="$(cd "$server_dir" && uv run --locked --no-sync python -c 'from app.config import Settings; print(Settings().client_port)')"
client_port="${PORT:-$configured_port}"
server_pid=""
client_pid=""

cleanup() {
    [ -z "$server_pid" ] || kill "$server_pid" 2>/dev/null || true
    [ -z "$client_pid" ] || kill "$client_pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

(
    cd "$server_dir"
    exec uv run --locked --no-sync python -m app.main
) &
server_pid=$!
(
    cd "$root/client"
    exec "${pnpm_cmd[@]}" dev --host 127.0.0.1 --port "$client_port"
) &
client_pid=$!

while kill -0 "$server_pid" 2>/dev/null && kill -0 "$client_pid" 2>/dev/null; do
    sleep 1
done
if ! kill -0 "$server_pid" 2>/dev/null; then
    wait "$server_pid"
else
    wait "$client_pid"
fi
