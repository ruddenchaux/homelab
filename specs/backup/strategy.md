# Bottega application backups

Recover individual services on a rebuilt cluster using Git, the Bottega age
identity and a Restic snapshot. Bottega is the only participating site. There
is no Casa storage, inbound endpoint, new subnet or VPN change.

* Take PostgreSQL logical dumps of Authentik, Ghostfolio, Immich and Paperless
  and a MariaDB dump of AnySub every six hours. At the daily run include the
  corresponding file volumes after the dump. Keep the app secrets needed to
  reconstruct each instance inside its encrypted snapshot. Include Home
  Assistant and service settings daily. Preserve personal photos and videos.
* Only enumerate named application claims. Never mount media-library,
  jellyfin-transcode, downloads, movie, TV or music libraries, caches of ML
  models, live database server directories or the workers' parent directory.
* Use a local append-only HTTPS endpoint, authenticated per namespace. Keep
  maintenance access and the Internxt Drive Ultimate 5 TB credential separate
  from writers. Copy completed snapshots to independent encrypted repositories
  every six hours. Never mirror deletions. Persist new credentials only via
  Bottega SOPS + age. Keep an offline recovery copy of the age identity.
* Maintain six-hour points for seven days, 14 daily, eight weekly and 12 monthly
  points off-site. Keep a shorter local window on the shared thin-provisioned
  ZFS pool. The local PVC is a recovery convenience on the same physical
  server. Independent local hardware remains a gap in 3-2-1 coverage.
* Alert on failed or stale jobs, sample remote data weekly and perform a
  verified restore monthly. Keep cloud retention independent of local loss.
  Keep a separate, dated SOPS archive of Bottega recovery keys, local Terraform
  state and the router export. Refresh it from the workstation after changes.
  VM images and observability history remain outside the application jobs.

## Acceptance

1. Render and lint both charts. Compare claim names and placement with the
   running cluster. Check physical pool headroom before the first full run.
2. With disposable data, prove HTTPS authentication, isolation, two snapshots,
   incremental copy, a failed login, an integrity check and a verified restore.
3. On deployment verify successful jobs for each source and the replicated
   snapshot IDs. Restore into an isolated location without the local PVC.
   Confirm scheduled logins continue after token expiry. Test an application
   import before relying on recovery. See [the runbook](recovery.md).
