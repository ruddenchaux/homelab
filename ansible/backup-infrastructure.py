#!/usr/bin/env python3
"""Archive the Bottega recovery material on demand, outside the cluster."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile


def capture(*args, data=None):
    return subprocess.run(args, input=data, stdout=subprocess.PIPE,
                          check=True, text=True).stdout


def main():
    os.umask(0o077)
    os.chdir(Path(__file__).resolve().parents[1])
    site = Path("ansible/secrets/bottega.sops.yml")
    keys = Path("ansible/secrets/bottega-backup.sops.yml")
    state = Path("terraform/kubernetes/terraform.tfstate")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destination = f"internxt:homelab/bottega-recovery/{stamp}.sops.yml"
    for path in (site, keys):
        if not json.loads(capture("sops", "filestatus", path))["encrypted"]:
            raise SystemExit(f"Expected encrypted {path}")
    values = {str(path): path.read_text() for path in (site, keys, state)}
    json.loads(values[str(state)])
    # RouterOS v7 hides sensitive fields in the default export. Require the
    # expected site before including the output. Never change router state.
    router = capture("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
                     "admin@192.168.88.1", "/export terse")
    if "Bottega phase" not in router or "/ip firewall" not in router:
        raise SystemExit("Missing Bottega markers in router export. Upload cancelled.")
    values["bottega.rsc"] = router
    encrypted = capture("sops", "encrypt", "--filename-override", site,
                        "--input-type", "json", "--output-type", "yaml",
                        data=json.dumps(values))
    with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
        bundle, login = Path(tmp) / "bundle.sops.yml", Path(tmp) / "rclone.conf"
        bundle.write_text(encrypted)
        if json.loads(capture("sops", "decrypt", "--output-type", "json", bundle)) != values:
            raise SystemExit("Archive verification failed before upload")
        login.write_text(json.loads(capture("sops", "decrypt", "--output-type", "json",
                                           "ansible/secrets/bottega-internxt.sops.yml"))["config"])
        command = ["rclone", "--config", login, "--internxt-skip-hash-validation=false"]
        capture(*command, "copyto", "--immutable", bundle, destination)
        if capture(*command, "cat", destination) != encrypted:
            raise SystemExit("Remote archive verification failed")
        print("Verified", destination)


if __name__ == "__main__":
    main()
