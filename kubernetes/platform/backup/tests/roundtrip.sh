#!/usr/bin/env bash
# Exercise the real transport without using a Drive account or production keys.
set -euo pipefail
d=$(mktemp -d)
trap 'if [[ -n ${pid:-} ]]; then kill "$pid" || true; fi; rm -rf "$d"' EXIT
export RESTIC_CACHE_DIR="$d/cache" RCLONE_CONFIG=/dev/null
export RESTIC_PASSWORD=$(openssl rand -hex 32)
export RESTIC_REST_USERNAME=example RESTIC_REST_PASSWORD=$(openssl rand -hex 32)
printf 'example:%s\n' "$(echo "$RESTIC_REST_PASSWORD" | mkpasswd -m bcrypt -s)" > "$d/htpasswd"
openssl req -newkey rsa:2048 -nodes -x509 -subj /CN=localhost -days 1 \
  -addext subjectAltName=IP:127.0.0.1 -keyout "$d/key" -out "$d/crt" 2>/dev/null
mkdir "$d/repos"
restic -r "$d/repos/example" init
restic -r "$d/repos/other" init
rclone serve restic "$d/repos" --addr=127.0.0.1:54807 --cert="$d/crt" --key="$d/key" \
  --htpasswd="$d/htpasswd" --private-repos --append-only --cache-objects=false &
pid=$!
sleep 1
kill -0 "$pid"
base=rest:https://127.0.0.1:54807
export RESTIC_REPOSITORY=$base/example/
writer() { restic --cacert "$d/crt" "$@"; }
echo example > "$d/file"
writer backup "$d/file"
if RESTIC_REST_PASSWORD=wrong writer snapshots; then exit 1; fi
if writer -r "$base/other/" snapshots; then exit 1; fi
export RESTIC_FROM_PASSWORD="$RESTIC_PASSWORD" RESTIC_FROM_REPOSITORY="$d/repos/example"
export RCLONE_CONFIG_TEST_TYPE=local
cloud() { RESTIC_PASSWORD="$cloudkey" restic -r "rclone:test:$d/cloud" "$@"; }
cloudkey=$(openssl rand -hex 32)
cloud init --copy-chunker-params
cloud copy
echo changed >> "$d/file"
writer backup "$d/file"
cloud copy
cloud check --read-data
test "$(cloud snapshots --json | jq length)" = 2
cloud restore latest --target "$d/restore" --verify
cmp "$d/file" "$d/restore$d/file"
