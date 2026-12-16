#!/usr/bin/env python3
"""The manifests the website shows actions from (stdlib only; run with
python3 -I). _website.yml passes OUT as MANIFESTS_DIR.

    website-manifests.py OUT

For every plugin of registry/plugins/ (first-party and official alike), the
highest recorded version's manifest exactly as it was signed: the file
`<source.path>/manifest.json` at the version record's `source.commit` of
this repository (fetched with git when the checkout lacks it), written to
OUT/<id>/manifest.json. A record whose manifest cannot be read there is
skipped with a warning; one whose bytes differ from the record's
`manifest_sha256` is never written. The website shows a manifest only when
its sha256 also equals what the signed index pins for the latest version
(website/src/lib/registry.ts), so a source that moved ahead of the
published version (an unreleased bump on main) is never shown.
"""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "knittingcode/deckpilot-plugins"
ID = re.compile(r"[a-z0-9][a-z0-9-]*(\.[a-z0-9][a-z0-9-]*)+")
COMMIT = re.compile(r"[0-9a-f]{40}")
PATH = re.compile(r"(first-party|official|plugins)/[a-z0-9][a-z0-9.-]*")
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([0-9A-Za-z.-]+))?")


def semver(text):
    m = VERSION.fullmatch(text)
    pre = m.group(4)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0 if pre else 1, pre or "")


def show(commit, path):
    spec = f"{commit}:{path}"
    p = subprocess.run(["git", "-C", str(ROOT), "show", spec], capture_output=True)
    if p.returncode != 0:
        subprocess.run(["git", "-C", str(ROOT), "fetch", "-q", "--depth", "1", f"https://github.com/{REPOSITORY}.git",
                        commit], capture_output=True)
        p = subprocess.run(["git", "-C", str(ROOT), "show", spec], capture_output=True)
    return p.stdout if p.returncode == 0 else None


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    out = Path(argv[1])
    out.mkdir(parents=True, exist_ok=True)
    written = 0
    for pdir in sorted((ROOT / "registry/plugins").iterdir()):
        pid = pdir.name
        versions = [p for p in (pdir / "versions").glob("*.json") if VERSION.fullmatch(p.name[:-5])]
        if not ID.fullmatch(pid) or not versions:
            continue
        record = json.loads(max(versions, key=lambda p: semver(p.name[:-5])).read_text(encoding="utf-8"))
        source = record.get("source", {})
        commit, path = source.get("commit", ""), source.get("path", "")
        if source.get("repository") != REPOSITORY or not COMMIT.fullmatch(commit) or not PATH.fullmatch(path):
            print(f"warning: {pid}: the record's source is not a path of {REPOSITORY} at a commit", file=sys.stderr)
            continue
        data = show(commit, f"{path}/manifest.json")
        if data is None:
            print(f"warning: {pid}: {path}/manifest.json at {commit[:12]} cannot be read", file=sys.stderr)
            continue
        if hashlib.sha256(data).hexdigest() != record.get("manifest_sha256"):
            print(f"warning: {pid}: {path}/manifest.json at {commit[:12]} is not the recorded manifest", file=sys.stderr)
            continue
        (out / pid).mkdir(exist_ok=True)
        (out / pid / "manifest.json").write_bytes(data)
        written += 1
    print(f"website manifests: {written} signed manifest(s) in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
