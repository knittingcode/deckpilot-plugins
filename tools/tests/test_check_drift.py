#!/usr/bin/env python3
"""Unit tests of tools/check-drift.py's rules (stdlib only; run with
python3 -I). No network: the GitHub API answers are built here.

    python3 -I tools/tests/test_check_drift.py
"""

import datetime
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_drift", ROOT / "tools/check-drift.py")
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)
passed = failed = 0


def case(name, got, want):
    global passed, failed
    value = got()
    ok = want(value) if callable(want) else value == want
    if ok:
        passed += 1
        print(f"ok   {name}")
    else:
        failed += 1
        print(f"FAIL {name}: {value!r}", file=sys.stderr)


PIN = D.SYNC.env()["DECKPILOT_VERSION"]
major, minor, patch = (int(x) for x in PIN.split("."))
ABOVE = f"{major}.{minor + 1}.0"
NOW = datetime.datetime(2026, 12, 16, tzinfo=datetime.timezone.utc)


def rel(version, days_ago, **over):
    published = (NOW - datetime.timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"tag_name": f"v{version}", "draft": False, "prerelease": False, "published_at": published, **over}


case("pin: no release above it", lambda: D.pin_lag([rel(PIN, 30)], 7, NOW)[0], [])
case("pin: a release above it within the grace", lambda: D.pin_lag([rel(ABOVE, 2)], 7, NOW)[0], [])
case("pin: a release above it beyond the grace", lambda: D.pin_lag([rel(ABOVE, 8)], 7, NOW)[0],
     lambda p: len(p) == 1 and ABOVE in p[0])
case("pin: a draft or pre-release above it does not count",
     lambda: D.pin_lag([rel(ABOVE, 30, draft=True), rel(ABOVE + "-rc.1", 30, prerelease=True)], 7, NOW)[0], [])

data = D.SYNC.load(D.SYNC.DATA)
published = [rel(r["version"], 1) for r in data["releases"]] + [rel("0.6.0", 40), rel(ABOVE, 1)]
case("release data: the committed table equals the published releases up to the pin",
     lambda: D.release_table_problems(published, data), [])
case("release data: a published release missing from the table",
     lambda: D.release_table_problems(published, {"releases": data["releases"][1:]}),
     lambda p: len(p) == 1 and f"missing {data['releases'][0]['version']}" in p[0])

A = {"tag": "deckpilot.git--v0.1.1", "package": {"sha256": "a" * 64}}
B = {"tag": "deckpilot.git--v0.1.2", "package": {"sha256": "b" * 64}}
case("records: equal", lambda: D.official_release_problems({"releases": [A]}, {"releases": [A]}), [])
case("records: a published release without a record",
     lambda: D.official_release_problems({"releases": [A, B]}, {"releases": [A]}), lambda p: "no record" in p[0])
case("records: a record without a release",
     lambda: D.official_release_problems({"releases": []}, {"releases": [A]}), lambda p: "not a published release" in p[0])
case("records: a changed release",
     lambda: D.official_release_problems({"releases": [{**A, "package": {"sha256": "c" * 64}}]}, {"releases": [A]}),
     lambda p: "differs" in p[0])

case("registry: every recorded version is live",
     lambda: D.unpublished_problems({("deckpilot.memory", "0.1.0")}, {("deckpilot.memory", "0.1.0")}), [])
case("registry: a merged version not in the live index",
     lambda: D.unpublished_problems({("deckpilot.memory", "0.1.1")}, set()), lambda p: "deckpilot.memory--v0.1.1" in p[0])
case("links: only Markdown links outside code, no placeholders",
     lambda: all(not D.NOT_LINKS.search(u) and u.startswith("http") for u in D.external_urls()), True)

print(f"check-drift: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
