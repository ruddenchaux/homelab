#!/bin/sh
set -eu
umask 077
export PATH="/tools:$PATH"
export RCLONE_CONFIG=/tmp/rclone.conf
if [ "$#" -eq 0 ]; then
  cp /drive/rclone.conf "$RCLONE_CONFIG"
  chmod 600 "$RCLONE_CONFIG"
  export WINDOW=$(date -u +%u-%H)
  export DAY=$(date -u +%d)
  # Each child uses errexit even if a different repository failed.

  failed=0
  for source in $SOURCES; do
    sh "$0" "$source" || failed=1
  done
  exit "$failed"
fi

source=$1
export RESTIC_PASSWORD_FILE=/drive/password
export RESTIC_CACHE_DIR=/tmp/cache
export RCLONE_INTERNXT_SKIP_HASH_VALIDATION=false
export RESTIC_FROM_REPOSITORY="/repos/$source" RESTIC_FROM_PASSWORD_FILE="/keys/$source"
export RESTIC_REPOSITORY="$REMOTE/$source"
echo "Copying $source"
test -f "$RESTIC_FROM_REPOSITORY/config"
restic -r "$RESTIC_FROM_REPOSITORY" -p "$RESTIC_FROM_PASSWORD_FILE" snapshots --json --latest 1 --group-by '' > /tmp/local.json
latest=$(jq -er '.[0].id' /tmp/local.json)
restic snapshots --json >/dev/null || {
  code=$?
  # Only an absent repository permits initialization. Never hide auth errors.
  [ "$code" = 10 ] || exit "$code"
  restic init --copy-chunker-params
  VERIFY=1
}
restic --retry-lock 10m copy
restic snapshots --json > /tmp/snapshots.json
jq -e --arg id "$latest" 'any(.[]; .original == $id)' /tmp/snapshots.json >/dev/null
echo "Verified replication of $latest"

# One weekly maintenance window, plus a verified sample restore on the
# first Sunday. Never run destructive retention after a failed check.
if [ "$WINDOW" = "7-04" ] || [ "${VERIFY:-}" = 1 ]; then
  restic check --read-data-subset=2%
  if [ "$DAY" -le 7 ] || [ "${VERIFY:-}" = 1 ]; then
    restic restore latest --target "/tmp/test/$source" --include /stage --verify
    test -d "/tmp/test/$source/stage/secrets"
    rm -rf "/tmp/test/$source"
  fi
  if [ "${VERIFY:-}" = 1 ]; then
    exit 0
  fi
  restic forget --group-by host,tags --keep-within 7d --keep-daily 14 --keep-weekly 8 --keep-monthly 12 --prune
fi
