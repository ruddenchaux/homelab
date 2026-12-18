#!/usr/bin/env python3
"""List or restore Bottega snapshots from Internxt without Kubernetes."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

import yaml


ROOT = Path(__file__).resolve().parents[1]


def decrypt(name):
    data = subprocess.check_output([
        "sops", "decrypt", "--output-type", "json",
        ROOT / f"ansible/secrets/bottega-{name}.sops.yml",
    ])
    return json.loads(data)


def main():
    chart = yaml.safe_load((ROOT / "kubernetes/platform/backup/values.yaml").read_text())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=chart["sources"])
    parser.add_argument("--snapshot", help="Snapshot ID from the listing")
    parser.add_argument("--target", type=Path, help="New directory for the restored data")
    args = parser.parse_args()
    if bool(args.snapshot) != bool(args.target):
        parser.error("Pass --snapshot and --target together, or neither to list")
    if args.snapshot and (args.snapshot.startswith("-") or args.snapshot == "latest"):
        parser.error("Select an explicit ID. The latest snapshot can be database-only.")

    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
        config = Path(tmp) / "rclone.conf"
        config.write_text(decrypt("internxt")["config"])
        password = Path(tmp) / "password"
        password.write_text(decrypt("backup")["cloud_password"])
        command = ["restic", "-r", f"{chart['cloud']['repository']}/{args.source}",
                   "--password-file", str(password)]
        if args.target:
            args.target.mkdir(mode=0o700, exist_ok=False)
            command += ["restore", args.snapshot, "--target", str(args.target), "--verify"]
        else:
            command += ["snapshots"]
        subprocess.run(command, env={**os.environ, "RCLONE_CONFIG": str(config),
                                    "RCLONE_INTERNXT_SKIP_HASH_VALIDATION": "false"},
                       check=True)


if __name__ == "__main__":
    main()
