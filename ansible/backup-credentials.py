#!/usr/bin/env python3
"""Bootstrap Bottega backup credentials. Plaintext never leaves RAM."""
import argparse
import configparser
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile

import yaml


def run(*args, data=None):
    return subprocess.run(args, input=data, stdout=subprocess.PIPE,
                          check=True, text=True).stdout


def save(path, values):
    encrypted = run("sops", "encrypt", "--filename-override", str(path),
                    "--input-type", "json", "--output-type", "yaml",
                    data=json.dumps(values))
    # Verify the operator can recover the keys before creating any repositories.
    recovered = run("sops", "decrypt", "--input-type", "yaml",
                    "--output-type", "json", "/dev/stdin", data=encrypted)
    if json.loads(recovered) != values:
        raise SystemExit("Failed to verify encrypted credentials")
    with path.open("x") as output:
        output.write(encrypted)
    print("Created", path)


def bootstrap(directory, path):
    key, cert = directory / "key", directory / "crt"
    run("openssl", "req", "-newkey", "rsa:3072", "-nodes", "-x509",
        "-subj", "/CN=restic.backup.svc", "-days", "1095",
        "-addext", "subjectAltName=DNS:restic.backup.svc",
        "-keyout", key, "-out", cert)
    chart = yaml.safe_load(Path("kubernetes/platform/backup/values.yaml").read_text())
    writers, htpasswd, passwords = {}, [], {}
    for name in chart["sources"]:
        password = secrets.token_hex(32)
        hashed = run("mkpasswd", "-m", "bcrypt", "-R", "10", "-s", data=password+"\n")
        htpasswd.append(name + ":" + hashed.strip())
        passwords[name] = secrets.token_hex(32)
        writers[name] = {
            "RESTIC_REST_USERNAME": name, "RESTIC_REST_PASSWORD": password,
            "RESTIC_PASSWORD": passwords[name], "ca.crt": cert.read_text(),
        }
    save(path, {"writers": writers, "passwords": passwords,
                "cloud_password": secrets.token_hex(32),
                "server": {"tls.crt": cert.read_text(), "tls.key": key.read_text(),
                           "htpasswd": "\n".join(htpasswd)+"\n"}})


def login(directory, path):
    config = directory / "rclone.conf"
    print("Create one remote named internxt, storage type internxt. Quit after login.", flush=True)
    subprocess.run(["rclone", "--config", config, "config"], check=True)
    parsed = configparser.ConfigParser(interpolation=None)
    parsed.read(config)
    if parsed.sections() != ["internxt"] or parsed["internxt"]["type"] != "internxt":
        raise SystemExit("Expected only the native [internxt] remote")
    run("rclone", "--config", config, "lsd", "internxt:")
    save(path, {"config": config.read_text()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["bootstrap", "login"])
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parents[1])
    os.umask(0o077)
    suffix = "backup" if args.action == "bootstrap" else "internxt"
    target = Path(f"ansible/secrets/bottega-{suffix}.sops.yml")
    if target.exists():
        raise SystemExit(f"Refusing to overwrite {target}")
    with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
        (bootstrap if args.action == "bootstrap" else login)(Path(tmp), target)
