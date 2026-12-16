#!/usr/bin/env python3
"""Unit tests of tools/website-manifests.py (stdlib only; run with
python3 -I). No network and no git: the registry tree is built in a
temporary directory and reading a manifest at a commit is replaced.

    python3 -I tools/tests/test_website_manifests.py
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("website_manifests", ROOT / "tools/website-manifests.py")
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)
passed = failed = 0
MANIFEST = b'{"id": "deckpilot.docker"}\n'
COMMIT = "a" * 40


def tree(records):
    """A temporary root whose registry/plugins/<id>/versions/<v>.json are RECORDS."""
    root = Path(tempfile.mkdtemp())
    for pid, version, record in records:
        d = root / "registry/plugins" / pid / "versions"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{version}.json").write_text(json.dumps(record), encoding="utf-8")
    return root


def record(repository=W.REPOSITORY, commit=COMMIT, path="official/docker", sha=None):
    return {"source": {"repository": repository, "commit": commit, "path": path},
            "manifest_sha256": sha or hashlib.sha256(MANIFEST).hexdigest()}


def run(records, strict, readable=True):
    W.ROOT = tree(records)
    W.show = lambda commit, path: MANIFEST if readable else None
    out = Path(tempfile.mkdtemp()) / "out"
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        rc = W.main(["website-manifests.py"] + (["--strict"] if strict else []) + [str(out)])
    return rc, sorted(p.parent.name for p in out.glob("*/manifest.json")), err.getvalue()


def case(name, got, want):
    global passed, failed
    value = got()
    if value == want:
        passed += 1
        print(f"ok   {name}")
    else:
        failed += 1
        print(f"FAIL {name}: got {value!r}, want {want!r}", file=sys.stderr)


DOCKER = ("deckpilot.docker", "0.1.1", record())
case("a readable signed manifest is written", lambda: run([DOCKER], True)[:2], (0, ["deckpilot.docker"]))
case("the highest version's record is the one read",
     lambda: run([DOCKER, ("deckpilot.docker", "0.1.10", record(sha="0" * 64))], False)[:2], (0, []))
case("unreadable on a pull request: a warning, the run passes",
     lambda: run([DOCKER], False, readable=False)[:2], (0, []))
case("unreadable on a deploy (--strict): the run fails",
     lambda: run([DOCKER], True, readable=False)[:2], (1, []))
case("other bytes than the record's on a deploy: the run fails",
     lambda: run([("deckpilot.docker", "0.1.1", record(sha="0" * 64))], True)[:2], (1, []))
case("a malformed source of this repository on a deploy: the run fails",
     lambda: run([("deckpilot.docker", "0.1.1", record(commit="main"))], True)[:2], (1, []))
case("a third-party source is skipped with a note, even on a deploy",
     lambda: (lambda r: (r[0], r[1], "note: example.plugin" in r[2]))(
         run([("example.plugin", "1.0.0", record(repository="example/plugins"))], True)), (0, [], True))


def usage(argv):
    with contextlib.redirect_stderr(io.StringIO()):
        return W.main(argv)


case("usage: no OUT", lambda: usage(["website-manifests.py", "--strict"]), 2)

print(f"website-manifests: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
