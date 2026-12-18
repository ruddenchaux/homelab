# Restore a Bottega service

A working cluster is optional. On a trusted Linux machine install Restic
0.18.1 or later, rclone with native Internxt support (tested with 1.76.1),
SOPS, Python 3 and PyYAML. Recover the Bottega age identity from your offline
copy. Keep both encrypted files in `ansible/secrets/` available away from
the server. Losing the Restic password loses access to all cloud snapshots.
Never send a password, token, age private key or decrypted config through Git.

## Recover from Internxt

Run from the repo root. Restore onto an encrypted disk with enough space.
Select a snapshot tagged `daily` with both `/stage` and `/claims` for apps
with files. The `db` tag contains only the dump and credentials.

```sh
python3 ansible/restore-backup.py immich
# Replace SNAPSHOT_ID with an ID from the cloud listing. Target must be new.
python3 ansible/restore-backup.py immich --snapshot SNAPSHOT_ID --target /recovery/immich
```

The helper loads the login and password in private tmpfs files and runs
`restic restore --verify`. A failed restore can leave partial output. Use a
fresh directory for a retry. Remove sensitive recovery data after validation.
For a local restore, run Restic on a trusted maintenance pod mounting
`restic-local` PVC at `/repos` and the same-named Secret at `/keys`.
Use `restic -r /repos/immich -p /keys/immich snapshots` and then
`restore ID --verify --target /recovery` with the same repository flags
and separate scratch storage. Never restore into a running application's PVC.

1. Rebuild infrastructure from Git with application sync paused. Preserve the
   original working volumes and test on isolated, empty volumes first. Use the
   same application versions, PostgreSQL extensions and database roles.
2. Recover generated credentials before running secret-generation roles.
   Each directory in `stage/secrets` is named after its Kubernetes Secret,
   with one file per key. Use those files in the matching namespace, for
   example `kubectl -n immich create secret generic immich-db-secret --from-file=/recovery/immich/stage/secrets/immich-db-secret`.
   Reconcile any later credential rotations against Bottega SOPS.
3. Copy each `claims/<claim>` into its matching empty PVC, preserving numeric
   ownership, permissions and symlinks. Overlay `stage/sqlite/<claim>/` if
   present. Restore SQLite ownership to the app user and exclude old WAL,
   journal and SHM files. Run `PRAGMA integrity_check` on restored SQLite files.
4. For PostgreSQL use a compatible client (17 or later) and a fresh database.
   Inspect `pg_restore --list stage/dump.pg` then import with
   `pg_restore --exit-on-error --no-owner --role=ROLE --dbname=DB stage/dump.pg`
   as a role with the necessary extension privileges. Database and role names
   are in [values.yaml](../../kubernetes/platform/backup/values.yaml).
   For AnySub use `mariadb anysub < stage/dump.sql` on an isolated fresh database.
5. Check login and signing keys in Authentik, a real Immich original and album,
   a Paperless PDF and its tags, Ghostfolio accounts, AnySub uploads, Home
   Assistant automations and media service settings. Keep external automations
   and downloads disabled during drills. Re-enable sync after verification.
   The database dumps precede live file reads. They are not atomic snapshots
   across services. Use a matching daily pair and check recent file changes.

## Deploy or rebuild

* From the repo root, only on **first creation**, run
  `python3 ansible/backup-credentials.py bootstrap` (requires OpenSSL and
  mkpasswd with bcrypt support). Never regenerate keys when restoring.
* Run `python3 ansible/backup-credentials.py login` for a dedicated native
  `internxt` rclone remote. For reauthentication preserve the previous encrypted
  login outside the tree, move it away from its original path and repeat
  login. A token refresh in a job is temporary. Keep 2FA on and watch for
  expired sessions. Reapply the playbook after login. The self-signed gateway
  certificate lasts three years. Renew before expiry, updating both server
  and writer trust in Bottega SOPS and restarting the gateway.
* From `ansible/` run `ansible-playbook playbooks/backup-secrets.yml` after
  creating the application namespaces. It skips the Drive Secret without a
  login. Set `cloud.enabled=false` for local-only deployment. Check the real
  Proxmox datapool and account quota. Allow for a full copy plus growth
  and pruning space. The 250 GiB local-path request has no quota enforcement.
* Manually sync the Argo CD `backup` application after reviewing the diff.
  Alternatively use `helm template backup kubernetes/platform/backup -n backup | kubectl apply -f -`.
  Verify the backup service is ready. The media settings PVCs must be on the
  same worker. If moving one, split its job before the move.
* To seed a source or retry a failed run, use for example
  `kubectl -n paperless create job --from=cronjob/backup-paperless-daily seed-paperless-01`.
  After a successful local snapshot, replication runs automatically. For a
  manual copy use `kubectl -n backup create job --from=cronjob/backup-internxt copy-01`
  or `backup-internxt-immich` for photos. Avoid concurrent manual and scheduled
  copies to the same repository. Check `kubectl -n backup logs job/copy-01 -c copy`.
  A missing repository (exit 10) is expected only before first initialization.
* Check the **Bottega backups** Grafana dashboard, `kubectl get cronjobs -A`
  and Alertmanager. UTC database runs are at 01, 07, 13 and 19 with staggered
  minutes. File backups run at 01. Cloud copies start at 04, 10, 16 and 22,
  five minutes past for Immich and 35 minutes past for other services.
  Manual jobs do not advance CronJob metrics. The first large transfer can
  exceed a monitoring window. Inspect progress before intervening.
* Weekly local checks and pruning start Saturday 22:00 UTC. Sunday 04 UTC
  copies sample 2% of remote packs and apply remote retention. On the first
  Sunday they also restore and verify staged data, including database dumps
  and app credentials. The first copy of a new repository performs those
  checks too. A job that uploads only an Immich database snapshot does not
  prove the originals were copied. Confirm a `daily` snapshot with `/claims`
  using `python3 ansible/restore-backup.py immich`. Do a separate application
  import drill regularly. A valid file alone cannot prove application recovery.
  Drive is writable by the replication job. Keep an independent offline
  recovery copy for deletion protection.

## Outside the cluster

Keep the Git repository, encrypted Bottega credentials and age recovery keys
in independent locations. The in-cluster jobs have no SSH, router or
Terraform access.

Run `python3 ansible/backup-infrastructure.py` from the workstation after
changes. It archives the **local** Terraform state as found (which may lag the
live deployment), the Bottega site and backup SOPS files, and a RouterOS v7
default text export. It checks the site marker, encrypts the bundle with
Bottega age recipients and compares a full download with the upload. These
dated archives are retained separately in `homelab/bottega-recovery`. They
exclude the Internxt login, SSH and age private keys and any Casa secrets.
Store account recovery codes and the age identity offline.

If the workstation is lost, download the dated bundle using Drive and extract
the encrypted repository keys into a **fresh** repo checkout before login.

```sh
umask 077
sops decrypt --extract '["ansible/secrets/bottega-backup.sops.yml"]' /recovery/BUNDLE.sops.yml > ansible/secrets/bottega-backup.sops.yml
python3 ansible/backup-credentials.py login
```

Extract the other files by name as needed on a protected recovery disk.
Review the router export against the current site specs before using it.
Do not apply it blindly. It omits passwords and private keys.

## Local checks before changes

From the repository root with Helm, Python and PyYAML, jq, mkpasswd,
OpenSSL, Restic and rclone on PATH, use disposable data to test both hops.

```sh
helm lint kubernetes/apps
helm lint kubernetes/platform/backup
python3 kubernetes/platform/backup/tests/check-chart.py
bash kubernetes/platform/backup/tests/roundtrip.sh
bash kubernetes/platform/backup/tests/replicate.sh
```

The loopback test expects HTTP 401 and 403 for negative checks. The copy
test expects exit 10 during first-time repository initialization.
