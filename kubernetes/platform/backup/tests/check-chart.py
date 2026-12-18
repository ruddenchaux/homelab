"""Validate the rendered inventory and the boundary around the media library."""
import ast
import json
from pathlib import Path
import subprocess

import yaml


chart = Path(__file__).resolve().parents[1]
output = subprocess.check_output(["helm", "template", "backup", chart, "-n", "backup"])
docs = list(yaml.safe_load_all(output))
jobs = [d for d in docs if d["kind"] == "CronJob"]
assert len({job["metadata"]["name"] for job in jobs}) == 13
sources = yaml.safe_load((chart / "values.yaml").read_text())["sources"]
copied = []
for job in jobs:
    name = job["metadata"]["name"]
    ns = job["metadata"]["namespace"]
    spec = job["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    assert spec["automountServiceAccountToken"] is False
    if name.startswith("backup-internxt"):
        assert ns == "backup"
        copied.extend(next(e["value"] for e in spec["containers"][0]["env"]
                           if e["name"] == "SOURCES").split())
    if ns == "backup":
        continue
    assert ns in sources
    assert not any("hostPath" in v for v in spec["volumes"])
    assert not any(v.get("secret", {}).get("secretName") == "restic-internxt"
                   for v in spec["volumes"])
    claims = [v["persistentVolumeClaim"] for v in spec["volumes"] if "persistentVolumeClaim" in v]
    expected = sources[ns].get("claims", []) if name.endswith("-daily") else []
    assert [claim["claimName"] for claim in claims] == expected
    assert all(c["readOnly"] and c["claimName"] not in ("media-library", "jellyfin-transcode")
               for c in claims)
    if ns == "media":
        assert all(c["claimName"].endswith("-config") for c in claims)
    ast.parse(spec["initContainers"][-1]["args"][0])
    subprocess.run(["sh", "-n", "-c", spec["containers"][0]["args"][0]], check=True)
assert sorted(copied) == sorted(sources)
dashboard = next(d for d in docs if d["metadata"]["name"] == "grafana-dashboard-bottega-backups")
json.loads(dashboard["data"]["bottega-backups.json"])
bad = subprocess.run(["helm", "template", "backup", chart, "--set",
                      "sources.media.claims[0]=media-library"], capture_output=True)
assert bad.returncode and b"Only config claims" in bad.stderr
print("Validated schedules, source coverage, credential scope, scripts, dashboard and media exclusions")
