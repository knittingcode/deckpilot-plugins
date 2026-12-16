#!/usr/bin/env python3
"""Unit tests of tools/check-docs.py (stdlib only; run with python3 -I).
Offline; the pin cases use the pinned DeckPilot checkout when it is there
(`tools/official.sh fetch-deckpilot`) and are skipped otherwise.

    python3 -I tools/tests/test_check_docs.py
"""

import importlib.util
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_docs", ROOT / "tools/check-docs.py")
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)
WORK = ROOT / ".work/test-check-docs"
passed = failed = skipped = 0


def case(name, got, want):
    global passed, failed
    try:
        value = got()
        ok = want(value) if callable(want) else value == want
    except Exception as e:  # noqa: BLE001 - a test reports every failure
        ok, value = False, f"{type(e).__name__}: {e}"
    if ok:
        passed += 1
        print(f"ok   {name}")
    else:
        failed += 1
        print(f"FAIL {name}: {value!r}", file=sys.stderr)


def write(name, text):
    path = WORK / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path.relative_to(ROOT))


def rules(text, released=None):
    f = write("doc.md", text)
    return [r for _, _, r, _ in C.prose_findings([f], released)]


shutil.rmtree(WORK, ignore_errors=True)
PIN = C.SYNC.env()["DECKPILOT_VERSION"]
API = C.SYNC.env()["DECKPILOT_PLUGIN_API"]
ABOVE_API = f"{API.split('.')[0]}.{int(API.split('.')[1]) + 1}"

# A version claimed as current.
case("current claim: a literal current release", lambda: rules("DeckPilot 0.10.0 is the current release.\n"), ["current-claim"])
case("current claim: Polish", lambda: rules("DeckPilot 0.10.0 to bieżące wydanie.\n"), ["current-claim"])
case("current claim: plugin API now", lambda: rules("The pin now provides plugin API 1.13.\n"), ["current-claim"])
case("current claim: in a table row", lambda: rules("| Fact | Today |\n| --- | --- |\n| Release | DeckPilot 0.10.0, the current one |\n"),
     ["current-claim"])
case("current claim: through a fact", lambda: rules(
    "DeckPilot 0.7.0 was the first; <!--fact:deckpilot.current-->0.22.1<!--/fact--> is the current release.\n"), [])
case("current claim: history without 'current'", lambda: rules("DeckPilot 0.8.0 first provides plugin API 1.3.\n"), [])
case("current claim: 'Currently' at the start of a sentence",
     lambda: rules("Currently DeckPilot 0.10.0 provides plugin API 1.9.\n"), ["current-claim"])
case("current claim: 'Latest:' as a label", lambda: rules("Latest: DeckPilot 0.21.0.\n"), ["current-claim"])
case("current claim: words between DeckPilot and the version",
     lambda: rules("DeckPilot's current release is 0.21.0.\n"), ["current-claim"])
case("current claim: 'newest'", lambda: rules("Install DeckPilot 0.22.0, the newest release.\n"), ["current-claim"])
case("current claim: Polish 'najnowsze' and words between",
     lambda: rules("Najnowsze wydanie to DeckPilot w wersji 0.21.0.\n"), ["current-claim"])
case("current claim: a verb between DeckPilot and a plugin's version is not a DeckPilot version",
     lambda: rules("The newest files DeckPilot bundles 0.2.0 of.\n"), [])
case("current claim: a literal range an SDK implements",
     lambda: rules("The crate implements plugin API 1.0 to 1.9 and guest ABI 1.\n"), ["current-claim"])
case("current claim: a Polish range", lambda: rules("Crate implementuje API wtyczek od 1.0 do 1.9.\n"), ["current-claim"])
case("current claim: a range whose top is a fact",
     lambda: rules("The crate implements plugin API 1.0 to <!--fact:sdk.latest-api-->1.15<!--/fact-->.\n"), [])
case("current claim: a range in history", lambda: rules("DeckPilot 0.10.0 had plugin API 1.0 to 1.9.\n"), [])
case("above pin: the top of a range", lambda: rules(f"Plugin API 1.0 to {ABOVE_API} came later.\n"), ["above-pin"])
case("current claim: a word in code is not a claim", lambda: rules("Plugin API 1.1 adds `Context::now`.\n"), [])
case("current claim: in a fenced block", lambda: rules("```text\nDeckPilot 0.10.0 is the current release\n```\n"), [])

# Above the pin.
case("above pin: a DeckPilot version", lambda: rules("Needs DeckPilot 9.0.0.\n"), ["above-pin"])
case("above pin: a plugin API level", lambda: rules(f"Needs plugin API {ABOVE_API}.\n"), ["above-pin"])
case("above pin: the pinned values", lambda: rules(f"Needs DeckPilot {PIN} and plugin API {API}.\n"), [])

# Unreleased official plugin versions.
REL = {"deckpilot.github": "0.2.1"}
case("unreleased: a version above the latest release",
     lambda: rules("Install `deckpilot.github` 0.2.2 from the Marketplace.\n", REL), ["unreleased-version"])
case("unreleased: said to be unreleased",
     lambda: rules("`deckpilot.github` 0.2.2 is unreleased.\n", REL), [])
case("unreleased: the released version", lambda: rules("`deckpilot.github` 0.2.1 is listed.\n", REL), [])

# Plugin lists.
bundled = sorted(C.known_sets()[0]["bundled"])
case("plugin list: exactly the bundled set", lambda: rules(", ".join(f"`{i}`" for i in bundled) + ".\n"), [])
case("plugin list: a stale subset of four", lambda: rules(", ".join(f"`{i}`" for i in bundled[:4]) + ".\n"), ["plugin-list"])
case("plugin list: names, a stale subset",
     lambda: rules("Git, Docker, Workspace, Projects and Workflows are bundled.\n"), ["plugin-list"])
names = [b["name"]["en"] for b in C.SYNC.load(C.SYNC.DATA)["bundled"]]
case("plugin list: names, every bundled one", lambda: rules(", ".join(names[:-1]) + " and " + names[-1] + ".\n"), [])

# The allow-list.
FINDING = [("a.md", 1, "current-claim", "DeckPilot 0.10.0 is the current release.")]
ENTRY = {"file": "a.md", "rule": "current-claim", "text": "DeckPilot 0.10.0", "reason": "why"}
case("allow-list: an entry with a reason allows the finding", lambda: C.allowlist_problems(FINDING, [ENTRY]), [])
case("allow-list: another rule does not", lambda: len(C.allowlist_problems(FINDING, [{**ENTRY, "rule": "above-pin"}])), 2)
case("allow-list: an entry without a reason",
     lambda: C.allowlist_problems(FINDING, [{**ENTRY, "reason": ""}]), lambda p: any("no reason" in x for x in p))
case("allow-list: an entry that matches nothing",
     lambda: C.allowlist_problems([], [ENTRY]), lambda p: any("matches nothing" in x for x in p))
case("allow-list: the committed list is in use and complete", lambda: C.prose_problems(), [])

# Relative links and anchors.
target = write("links/target.md", "# Title\n\n## Same\n\n## Same\n\n## `engines.pluginApi`\n\n<a id=\"custom\"></a>\n")
links = write("links/source.md", "[a](target.md) [b](target.md#same-1) [c](target.md#enginespluginapi) "
              "[d](target.md#custom) [e](https://example.com/x.md) [f](#here)\n\n## Here\n\n"
              "`[g](not-a-link.md)`\n\n```\n[h](nor-this.md)\n```\n")
case("links: files, duplicate and code headings, ids, external and own anchors", lambda: C.link_problems([links]), [])
bad = write("links/bad.md", "[a](missing.md) [b](target.md#nope) [c](../../../../outside.md)\n")
case("links: a missing file, a missing anchor, a path outside the repository",
     lambda: [p.split(": ", 1)[1].split(":")[0] for p in C.link_problems([bad])],
     ["link missing.md", "link target.md#nope", "link ../../../../outside.md leaves the repository"])
case("links: the repository's own Markdown", lambda: C.link_problems(), [])

# English and Polish.
case("parity: the committed pages", lambda: C.parity_problems(), [])
case("parity: structure ignores words and the order of facts",
     lambda: C.structure("# A\n\n| a |\n| - |\n\n<!--fact:x.en-->1<!--/fact--> <!--fact:y-->2<!--/fact-->\n", True)
     == C.structure("# B\n\n| b |\n| - |\n\n<!--fact:y-->2<!--/fact--> <!--fact:x.pl-->1<!--/fact-->\n", True), True)
case("parity: another heading level", lambda: C.structure("## A\n", False) == C.structure("### A\n", False), False)

# The pin against the pinned DeckPilot.
deckpilot = ROOT / ".work/deckpilot"
if (deckpilot / ".git").exists():
    env = C.SYNC.env()
    case("pin: tools/deckpilot.env equals the pinned DeckPilot", lambda: C.pin_problems(deckpilot), [])
    case("pin: another version", lambda: len(C.pin_problems(deckpilot, {**env, "DECKPILOT_VERSION": "0.1.0"})), 1)
    case("pin: another plugin API", lambda: len(C.pin_problems(deckpilot, {**env, "DECKPILOT_PLUGIN_API": "1.2"})), 1)
    case("pin: another commit than the checkout",
         lambda: C.pin_problems(deckpilot, {**env, "DECKPILOT_COMMIT": "0" * 40}), lambda p: "fetch-deckpilot" in p[0])

    def stale_sdk():
        data = C.SYNC.load(C.SYNC.DATA)
        stale = write("deckpilot.json", C.SYNC.dump({**data, "sdkLatestApi": "1.9"}))
        real, C.SYNC.DATA = C.SYNC.DATA, ROOT / stale
        try:
            return C.pin_problems(deckpilot)
        finally:
            C.SYNC.DATA = real

    case("pin: deckpilot.json with another SDK level than the pinned SDK's", stale_sdk,
         lambda p: len(p) == 1 and "LATEST_API_LEVEL" in p[0])
    case("shipped: every release the pinned DeckPilot bundles has a record",
         lambda: C.shipped_problems(deckpilot, C.SYNC.load(C.SYNC.OFFICIAL_RELEASES)), [])
    case("shipped: a missing record",
         lambda: len(C.shipped_problems(deckpilot, {"releases": []})) > 0, True)
else:
    skipped += 7
    print("skip pin and shipped cases: no .work/deckpilot (tools/official.sh fetch-deckpilot)")

shutil.rmtree(WORK, ignore_errors=True)
print(f"check-docs: {passed} passed, {failed} failed, {skipped} skipped")
sys.exit(1 if failed else 0)
