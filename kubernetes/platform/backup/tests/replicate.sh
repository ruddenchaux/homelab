#!/usr/bin/env bash
# Run the CronJob script against a disposable rclone local remote.
set -euo pipefail
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
mkdir -p "$dir"/{drive,keys,repos,tmp,stage/secrets}
openssl rand -hex 32 > "$dir/drive/password"
openssl rand -hex 32 > "$dir/keys/example"
printf '[test]\ntype = local\n' > "$dir/drive/rclone.conf"
export RESTIC_CACHE_DIR="$dir/cache"
export REMOTE="rclone:test:$dir/cloud" SOURCES=example
sed -e "s|/tmp/|$dir/tmp/|g;s|/drive/|$dir/drive/|g;s|/repos/|$dir/repos/|g;s|/keys/|$dir/keys/|g" \
    "$(dirname "$0")/../files/replicate.sh" > "$dir/replicate"
localrepo() { restic -r "$dir/repos/example" -p "$dir/keys/example" "$@"; }
cd "$dir"
localrepo init
echo example > "$dir/stage/secrets/value"
localrepo backup stage
sh "$dir/replicate"
echo changed >> "$dir/stage/secrets/value"
localrepo backup stage
sh "$dir/replicate"
restic -r "$dir/cloud/example" -p "$dir/drive/password" snapshots --json | jq -e 'length == 2'
