#!/usr/bin/env python3
"""Unit tests of tools/sync-docs.py (stdlib only; run with python3 -I). No
network: the GitHub API shapes are built here, and the DeckPilot tags come
from a throwaway git repository.

    python3 -I tools/tests/test_sync_docs.py
"""

import base64
import copy
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("sync_docs", ROOT / "tools/sync-docs.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
passed = failed = 0


def case(name, fn, problem=None):
    global passed, failed
    try:
        fn()
        ok, detail = problem is None, "accepted"
    except S.Problem as e:
        ok, detail = problem is not None and problem in str(e), str(e)
    if ok:
        passed += 1
        print(f"ok   {name}")
    else:
        failed += 1
        print(f"FAIL {name}: {detail}", file=sys.stderr)


def minisig(key_id):
    raw = b"Ed" + int(key_id, 16).to_bytes(8, "little") + b"\0" * 64
    text = (f"untrusted comment: signature\n{base64.b64encode(raw).decode()}\n"
            f"trusted comment: test\n{base64.b64encode(b'0' * 64).decode()}\n")
    return base64.b64encode(text.encode())


KA, KB = "8C3C4E42700FA702", "BDCDC80985EB60B5"
PKG = "deckpilot.docker-0.1.1.dpplugin"


def release(**over):
    r = {"tag_name": "deckpilot.docker--v0.1.1", "draft": False, "prerelease": False,
         "published_at": "2026-11-21T22:11:50Z",
         "assets": [{"name": PKG, "size": 10, "state": "uploaded", "digest": "sha256:" + "a" * 64},
                    {"name": f"{PKG}.{KB}.minisig", "size": 5, "state": "uploaded", "digest": "sha256:" + "b" * 64},
                    {"name": f"{PKG}.{KA}.minisig", "size": 5, "state": "uploaded", "digest": "sha256:" + "c" * 64}]}
    r.update(over)
    return r


SIGS = {f"{PKG}.{KA}.minisig": minisig(KA), f"{PKG}.{KB}.minisig": minisig(KB)}


def record(rel=None, sigs=None, commit="f" * 40):
    return S.official_release_record(rel or release(), commit, SIGS if sigs is None else sigs)


def expect(got, want):
    def run():
        value = got()
        if value != want:
            raise S.Problem(f"got {value!r}, want {want!r}")
    return run


# official/releases.json records: only what a published release has.
case("release record: package, two signatures by key id, sorted",
     expect(lambda: [s["keyId"] for s in record()["signatures"]], [KA, KB]))
case("release record: the package digest", expect(lambda: record()["package"]["sha256"], "a" * 64))
case("release record: a draft is not a release", lambda: record(release(draft=True)), "not published")
case("release record: an unpublished release", lambda: record(release(published_at=None)), "not published")
case("release record: one signature", lambda: record(release(assets=release()["assets"][:2])), "1 signature(s)")
case("release record: no package", lambda: record(release(assets=release()["assets"][1:])), "no deckpilot.docker-0.1.1.dpplugin")
case("release record: an extra asset",
     lambda: record(release(assets=release()["assets"] + [{"name": "notes.txt", "size": 1, "state": "uploaded",
                                                           "digest": "sha256:" + "d" * 64}])), "unexpected asset")
case("release record: a signature by another key than its name says",
     lambda: record(sigs={**SIGS, f"{PKG}.{KA}.minisig": minisig(KB)}), "carries key id")
case("release record: a signature that is not minisign",
     lambda: record(sigs={**SIGS, f"{PKG}.{KA}.minisig": b"garbage"}), "minisig")
case("release record: an asset without a digest",
     lambda: record(release(assets=[{**release()["assets"][0], "digest": None}] + release()["assets"][1:])), "sha256 digest")
case("release record: another tag form", lambda: record(release(tag_name="v0.1.1")), "not <id>--v<version>")
case("release record: no tag commit", lambda: record(commit="main"), "tag commit")


# Facts in Markdown.
VALUES = {"deckpilot.current": "0.22.1", "bundled.count": "11"}
case("facts: a value is replaced",
     expect(lambda: S.render("x <!--fact:deckpilot.current-->0.10.0<!--/fact--> y", VALUES, "f")[0],
            "x <!--fact:deckpilot.current-->0.22.1<!--/fact--> y"))
case("facts: an unknown name is a problem",
     expect(lambda: S.render("<!--fact:nope-->1<!--/fact-->", VALUES, "f")[1], ["f: unknown fact nope"]))
case("facts: a multi-line value",
     expect(lambda: S.render("<!--fact:bundled.count-->\nold\n<!--/fact-->", VALUES, "f")[0],
            "<!--fact:bundled.count-->11<!--/fact-->"))

DATA = {"releases": [
    {"version": "0.22.1", "date": "2026-12-05", "pluginApi": "1.15", "prerelease": False},
    {"version": "0.22.0", "date": "2026-12-05", "pluginApi": "1.15", "prerelease": False},
    {"version": "0.21.0-rc.1", "date": "2026-12-04", "pluginApi": "1.14", "prerelease": True},
    {"version": "0.10.0", "date": "2026-11-21", "pluginApi": "1.9", "prerelease": False},
    {"version": "0.7.0", "date": "2026-11-18", "pluginApi": "1.2", "prerelease": False},
]}
case("facts: the current release is the newest stable one",
     expect(lambda: S.current_release(DATA)["version"], "0.22.1"))
case("facts: consecutive releases with one plugin API are grouped, pre-releases left out",
     expect(lambda: S.api_groups(DATA), [("0.7.0", "0.7.0", "1.2"), ("0.10.0", "0.10.0", "1.9"), ("0.22.0", "0.22.1", "1.15")]))
case("facts: the API table rows",
     expect(lambda: S.api_table(DATA, "en").strip().splitlines()[-1], "| 0.22.0 – 0.22.1 | 1.15 | `^1.0` to `^1.15` |"))
case("facts: no stable release", lambda: S.current_release({"releases": [DATA["releases"][2]]}), "no stable DeckPilot release")
case("facts: lists in both languages",
     expect(lambda: (S.join(["A", "B", "C"], "en"), S.join(["A", "B"], "pl")), ("A, B and C", "A i B")))


# deckpilot.json against the pin.
def data_case(mutate, want):
    def run():
        data = S.derived(copy.deepcopy(S.load(S.DATA)))
        mutate(data)
        problems = S.data_problems(data)
        if want is None and problems:
            raise S.Problem("; ".join(problems))
        if want is not None and not any(want in p for p in problems):
            raise S.Problem(f"no problem mentions {want!r}: {problems}")
    return run


case("deckpilot.json: the committed data is current", data_case(lambda d: None, None))
case("deckpilot.json: a release above the pin",
     data_case(lambda d: d["releases"].insert(0, {**d["releases"][0], "version": "9.0.0"}), "above the pin"))
case("deckpilot.json: out of order",
     data_case(lambda d: d["releases"].reverse(), "not newest first"))
case("deckpilot.json: the pinned release with another plugin API",
     data_case(lambda d: d["releases"][0].update(pluginApi="1.2"), "tools/deckpilot.env says"))
case("deckpilot.json: a stale bundled list",
     data_case(lambda d: d["bundled"].pop(), "out of date"))
case("deckpilot.json: no SDK level",
     data_case(lambda d: d.update(sdkLatestApi=""), "no sdkLatestApi"))
case("deckpilot.json: a Polish name the plugin has no locale for comes from PL_NAMES",
     expect(lambda: {b["id"]: b["name"]["pl"] for b in S.load(S.DATA)["bundled"]}["deckpilot.notifications"],
            "Powiadomienia"))
case("facts: the permissions reference is pinned to the release, not main",
     expect(lambda: f"/blob/v{S.env()['DECKPILOT_VERSION']}/docs/marketplace/sdk/permissions.md#" in
            S.facts(S.derived(S.load(S.DATA)))["link.permissions-19.en"], True))

# The SDK's LATEST_API_LEVEL.
SDK = """
pub const LATEST_API_LEVEL: ApiLevel = KEY_EFFECTS_API_LEVEL;
pub const KEY_EFFECTS_API_LEVEL: ApiLevel = ApiLevel {
    major: 1,
    minor: 15,
};
pub const DIALOGS_API_LEVEL: ApiLevel = ApiLevel::new(1, 5);
"""
case("sdk: LATEST_API_LEVEL through another constant", expect(lambda: S.sdk_latest_api(SDK), "1.15"))
case("sdk: a literal LATEST_API_LEVEL",
     expect(lambda: S.sdk_latest_api("pub const LATEST_API_LEVEL: ApiLevel = ApiLevel::new(1, 9);"), "1.9"))
case("sdk: a constant that is not defined",
     lambda: S.sdk_latest_api("pub const LATEST_API_LEVEL: ApiLevel = NOPE;"), "no NOPE")
case("sdk: no LATEST_API_LEVEL", lambda: S.sdk_latest_api("fn main() {}"), "no LATEST_API_LEVEL")
case("sdk: a cycle", lambda: S.sdk_latest_api(
    "pub const LATEST_API_LEVEL: ApiLevel = A;\npub const A: ApiLevel = LATEST_API_LEVEL;"), "in terms of itself")


# DeckPilot tags: version and PLUGIN_API read with git.
def tags_case(service, extra, want, problem=None):
    def run():
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / "apps/agent/src/plugins").mkdir(parents=True)
            (repo / "crates/deckpilot-plugin-manifest/src").mkdir(parents=True)
            (repo / "Cargo.toml").write_text('[workspace]\n[workspace.package]\nversion = "0.22.1"\n[x]\n')
            (repo / S.SERVICE).write_text(service)
            for name, text in extra.items():
                (repo / S.MANIFEST_CRATE / name).write_text(text)
            git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
            subprocess.run(git + ["add", "-A"], check=True)
            subprocess.run(git + ["commit", "-qm", "t"], check=True)
            subprocess.run(git + ["tag", "v0.22.1"], check=True)
            releases = [{"tag_name": "v0.22.1", "draft": False, "prerelease": False, "published_at": "2026-12-05T10:04:30Z"},
                        {"tag_name": "v0.23.0", "draft": False, "prerelease": False, "published_at": "2026-12-20T10:00:00Z"}]
            got = S.deckpilot_releases(repo / ".git", releases, "0.22.1")
            if got != want:
                raise S.Problem(f"got {got}")
    return run


R = [{"version": "0.22.1", "date": "2026-12-05", "pluginApi": "1.15", "prerelease": False}]
case("tags: a literal PLUGIN_API; a release above the pin left out",
     tags_case("const PLUGIN_API: ApiLevel = ApiLevel::new(1, 15);\n", {}, R))
case("tags: PLUGIN_API naming a manifest-crate constant",
     tags_case("const PLUGIN_API: ApiLevel = deckpilot_plugin_manifest::KEY_EFFECTS_API;\n",
               {"key_effects.rs": "pub const KEY_EFFECTS_API: ApiLevel = ApiLevel::new(1, 15);\n"}, R))
case("tags: a constant that does not resolve",
     tags_case("const PLUGIN_API: ApiLevel = deckpilot_plugin_manifest::NOPE;\n", {}, None), "resolves to nothing")
case("tags: no PLUGIN_API", tags_case("fn main() {}\n", {}, None), "no PLUGIN_API")
case("tags: a manifest-crate constant naming another one (PROVIDED_API = KEY_EFFECTS_API)",
     tags_case("const PLUGIN_API: ApiLevel = deckpilot_plugin_manifest::PROVIDED_API;\n",
               {"lib.rs": "pub const PROVIDED_API: ApiLevel = KEY_EFFECTS_API;\n",
                "key_effects.rs": "pub const KEY_EFFECTS_API: ApiLevel = ApiLevel::new(1, 15);\n"}, R))
case("tags: a path-qualified alias",
     tags_case("const PLUGIN_API: ApiLevel = deckpilot_plugin_manifest::PROVIDED_API;\n",
               {"lib.rs": "pub const PROVIDED_API: ApiLevel = key_effects::KEY_EFFECTS_API;\n",
                "key_effects.rs": "pub const KEY_EFFECTS_API: ApiLevel = ApiLevel::new(1, 15);\n"}, R))
case("tags: an alias to a constant that does not exist",
     tags_case("const PLUGIN_API: ApiLevel = deckpilot_plugin_manifest::PROVIDED_API;\n",
               {"lib.rs": "pub const PROVIDED_API: ApiLevel = NOPE;\n"}, None), "resolves to nothing")
case("tags: an alias cycle",
     tags_case("const PLUGIN_API: ApiLevel = deckpilot_plugin_manifest::A;\n",
               {"lib.rs": "pub const A: ApiLevel = B;\npub const B: ApiLevel = A;\n"}, None), "in terms of itself")
case("tags: two definitions of one constant",
     tags_case("const PLUGIN_API: ApiLevel = deckpilot_plugin_manifest::A;\n",
               {"a.rs": "pub const A: ApiLevel = ApiLevel::new(1, 14);\n",
                "b.rs": "pub const A: ApiLevel = ApiLevel::new(1, 15);\n"}, None), "resolves to")

print(f"sync-docs: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
