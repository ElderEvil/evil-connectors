#!/usr/bin/env bash
set -euo pipefail

runtime=podman
if ! command -v podman >/dev/null; then runtime=docker; fi
name=evil-connectors-rustfs
config="${XDG_CONFIG_HOME:-$HOME/.config}/evil-connectors"
credentials="$config/rustfs.env"
umask 077
mkdir -p "$config"
if "$runtime" container inspect "$name" >/dev/null 2>&1; then
    "$runtime" start "$name"
else
    if [[ ! -f "$credentials" ]]; then
        access=$(openssl rand -hex 10)
        secret=$(openssl rand -hex 20)
        printf 'RUSTFS_ACCESS_KEY=%s\nRUSTFS_SECRET_KEY=%s\n' "$access" "$secret" > "$credentials"
    fi
    volume=evil-connectors-rustfs-data:/data
    if [[ "$runtime" == podman ]]; then volume+=:U; fi
    "$runtime" run -d --name "$name" --env-file "$credentials" \
        -p 127.0.0.1:9000:9000 -p 127.0.0.1:9001:9001 \
        -v "$volume" -e RUSTFS_CONSOLE_ENABLE=true \
        docker.io/rustfs/rustfs@sha256:d56a18b722567850f35bb11f9767d145809e5a98548d4fd3b20fd77318db8774
fi
for attempt in {1..60}; do
    if curl -fsS --max-time 2 http://127.0.0.1:9000/health >/dev/null 2>&1; then
        echo "RustFS API http://127.0.0.1:9000 • Console http://127.0.0.1:9001"
        echo "Local credentials in $credentials"
        exit 0
    fi
    sleep 1
done
echo "RustFS did not become ready. Check $runtime logs $name." >&2
exit 1
