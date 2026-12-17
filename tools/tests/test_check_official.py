#!/usr/bin/env python3
"""Tests of tools/check-official.py on copies of official/ with one change
each (stdlib only; run with python3 -I). No network, no cargo.

    python3 -I tools/tests/test_check_official.py
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "tools/check-official.py"
ENV = dict(re.findall(r"^([A-Z_]+)=(\S+)$", (ROOT / "tools/deckpilot.env").read_text(), re.M))
# The SDK pin of official/Cargo.toml (tools/official.sh passes it as --commit).
COMMIT = ENV["DECKPILOT_SDK_COMMIT"]
FIXTURE = "test-fixtures/example-default"
POLICY = json.loads((ROOT / "official/plugins.json").read_text())
# The five privileged plugins: released from the committed plugins.json
# (no longer held) exactly as official/privileged-policy.json reviews them.
PRIVILEGED = ["docker", "git", "projects", "workflows", "workspace"]
REVIEWED = [e for e in POLICY["plugins"] if e["path"] in PRIVILEGED]
# Of those, the ones released from the committed tree: all five, with
# deckpilot.projects at 0.3.0 (plugin API 1.13; the policy reviews 0.1.1,
# 0.2.0 and 0.3.0). The held-ahead cases hold it again in their copy.
RELEASED_PRIVILEGED = [e for e in REVIEWED if "hostApi" not in e]
# The held plugins of the committed plugins.json (source on main, never
# packaged, signed, released or listed): none since all five are released.
# The held cases hold one in their copy of official/ (hold below).
HELD = [e for e in POLICY["plugins"] if e.get("held") is not None and "hostApi" not in e]
# Plugins held ahead of the pin (check-official.py AHEAD_OF_PIN) are not
# counted: the pinned DeckPilot has no contract for them.
H = "docker"
HELD_REASON = "held by tools/tests/test_check_official.py"

passed = failed = 0


def run(root, *extra, script=CHECK):
    args = [sys.executable, "-I", str(script), "--root", str(root), "--commit", COMMIT,
            "--app-version", ENV["DECKPILOT_VERSION"], "--plugin-api", ENV["DECKPILOT_PLUGIN_API"], *extra]
    p = subprocess.run(args, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


# deckpilot.projects: the source is 0.3.0, released at plugin API 1.13
# (`repository.open`); DeckPilot 0.19.1 (the pin) bundles it, so its
# contract at the pin is the source. The earlier releases, 0.2.0 (plugin
# API 1.12) and 0.1.1, are derived from the source for the cases that hold
# a version ahead of the pin again.
PROJECTS = "projects"
PROJECTS_API = "1.13"
PROJECTS_RELEASED_ENGINES = {"deckpilot": ">=0.10.0 <1.0.0", "pluginApi": "^1.9", "sdk": "0.1.0"}
PROJECTS_PREVIOUS_ENGINES = {"deckpilot": ">=0.16.0 <1.0.0", "pluginApi": "^1.12", "sdk": "0.1.0"}
# The version DeckPilot bundles: the lowest the policy reviews (it also
# reviews 0.2.0, released from here).
PROJECTS_REVIEWED_VERSIONS = [p["version"] for p in json.loads((ROOT / "official/privileged-policy.json").read_text())["plugins"]
                              if p["id"] == "deckpilot.projects"]
PROJECTS_RELEASED_VERSION = min(PROJECTS_REVIEWED_VERSIONS, key=lambda v: tuple(int(x) for x in v.split(".")))
PROJECTS_PREVIOUS_VERSION = "0.2.0"
# The committed source: 0.3.1, the dependency-only rebuild of the bundled
# 0.3.0 (the same manifest but `version`; the policy reviews both). The
# cases of the 1.13 lane hold the source ahead again, whatever its patch.
PROJECTS_VERSION = json.loads((ROOT / "official" / PROJECTS / "manifest.json").read_text())["version"]
PV_RE = re.escape(PROJECTS_VERSION)
SOURCES_1_12 = ("host:project.repositories", "host:project.repository")
# What 0.3.0 adds at plugin API 1.13 (check-official.py AHEAD_ADDITIONS):
# the action, its error codes, `open` on `resources` with a new
# justification text, and the module's new messages.
OPEN_ACTION = "open-repository"
OPEN_CODES = ("repository-not-in-project", "repository-unbound", "not-found", "invalid-path", "ide-not-found")
OPEN_JUSTIFICATION = "permissions.resourcesOpen"
OPEN_MESSAGES = ("opened", "no-repository", "not-a-repository", "not-configured", "unbound", "folder-missing",
                 "invalid-configuration", "ide-missing", "cannot-open")


def t_keys(value):
    if isinstance(value, dict):
        return set().union(set(), *(t_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(set(), *(t_keys(v) for v in value))
    return {value[2:]} if isinstance(value, str) and value.startswith("t:") else set()


def drop_keys(data, keys):
    """Removes the dotted `keys` from a locale document, and any object left
    empty."""
    for key in keys:
        *parents, leaf = key.split(".")
        node = data
        for k in parents:
            node = node[k]
        node.pop(leaf)
        for depth in range(len(parents), 0, -1):
            node = data
            for k in parents[:depth - 1]:
                node = node[k]
            if node[parents[depth - 1]] == {}:
                node.pop(parents[depth - 1])
    return data


def projects_source(official):
    m = json.loads((Path(official) / PROJECTS / "manifest.json").read_text())
    locales = {path.name: json.loads(path.read_text())
               for path in sorted((Path(official) / PROJECTS / "locales").iterdir())}
    return m, locales


def projects_previous(official):
    """The files of deckpilot.projects 0.2.0 (the release before the
    source), derived from the source here: (manifest, {locale: data})."""
    m, locales = projects_source(official)
    if m["version"] == PROJECTS_PREVIOUS_VERSION:
        return m, locales
    named = set()
    actions = m["contributes"]["actions"]
    named |= set().union(set(), *(t_keys(a) for a in actions if a["id"] == OPEN_ACTION))
    m["contributes"]["actions"] = [a for a in actions if a["id"] != OPEN_ACTION]
    for code in OPEN_CODES:
        m["contributes"]["errorCodes"].pop(code)
        named.add(f"errors.{code}")
    resources = next(p for p in m["permissions"] if p["kind"] == "resources")
    resources.pop("open")
    named.add(resources["justification"][2:])
    resources["justification"] = "t:permissions.resources"
    m["version"], m["engines"] = PROJECTS_PREVIOUS_VERSION, dict(PROJECTS_PREVIOUS_ENGINES)
    gone = (named - t_keys(m)) | {f"messages.{k}" for k in OPEN_MESSAGES}
    return m, {name: drop_keys(data, gone) for name, data in locales.items()}


def projects_release(official):
    """The files of the deckpilot.projects release DeckPilot bundles (0.1.1),
    derived from the source here: (manifest, {locale name: data})."""
    m, locales = projects_previous(official)
    added = [v for v in m["contributes"]["variables"] if v.get("source") in SOURCES_1_12]
    m["contributes"]["variables"] = [v for v in m["contributes"]["variables"] if v not in added]
    m["version"], m["engines"] = PROJECTS_RELEASED_VERSION, dict(PROJECTS_RELEASED_ENGINES)
    keys = [v[f][2:] for v in added for f in ("name", "description") if str(v.get(f, "")).startswith("t:")]
    return m, {name: drop_keys(data, keys) for name, data in locales.items()}


def write_files(directory, m, locales):
    (directory / "manifest.json").write_text(json.dumps(m, indent=2) + "\n")
    for name, data in locales.items():
        (directory / "locales" / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def contracts_of(official, dp):
    """DeckPilot's contracts (plugins/first-party/contracts/<id>/): each
    plugin's release files but the module, as the pinned DeckPilot keeps
    them for the release it bundles."""
    for e in POLICY["plugins"]:
        if ("hostApi" in e and e["path"] != PROJECTS) or e["path"] in (SCRIPTS, KEY_EFFECTS_PATH):
            # Scripts: DeckPilot has its reviewed files (below), no contract
            # until bundled.json carries its release. Key Effects: neither,
            # official ahead of its bundled release (below).
            continue
        src, dst = Path(official) / e["path"], dp / "plugins/first-party/contracts" / e["id"]
        dst.mkdir(parents=True)
        for name in ("manifest.json", "LICENSE"):
            shutil.copy(src / name, dst / name)
        for sub in ("assets", "locales"):
            if (src / sub).is_dir():
                shutil.copytree(src / sub, dst / sub)
        # deckpilot.projects: DeckPilot bundles 0.3.0, the source (its
        # contract), as at the pin (DeckPilot 0.19.1).
    # deckpilot.scripts, held ahead of the pin: DeckPilot does not bundle
    # it, but its privileged policy reviewed 0.1.0 before its release and
    # keeps those files under publisher/reviewed/ (as at the pin, #576).
    src = Path(official) / SCRIPTS
    m = json.loads((src / "manifest.json").read_text())
    dst = dp / REVIEWED_DIR / f"{m['id']}-{m['version']}"
    dst.mkdir(parents=True)
    for name in ("manifest.json", "LICENSE"):
        shutil.copy(src / name, dst / name)
    for sub in ("assets", "locales"):
        shutil.copytree(src / sub, dst / sub)
    # Its reviewed C code (the crates official/Cargo.lock locks, as at the pin).
    (dst / "vendored-c.json").write_text(VENDORED)
    # deckpilot.key-effects: bundled id, official before bundled.json lists
    # it (DeckPilot's OFFICIAL_AHEAD_OF_BUNDLE, #656), as at the pin.
    bundled_rs = dp / "crates/deckpilot-plugin-bundled/src/lib.rs"
    bundled_rs.parent.mkdir(parents=True)
    bundled_rs.write_text(AHEAD_OF_BUNDLE_RS)


AHEAD_OF_BUNDLE_RS = 'pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &["deckpilot.key-effects"];\n'


# What the pin's vendored-c.json names: the rquickjs crates official/Cargo.lock
# locks (a crate missing there leaves it out, and the cases then fail).
VENDORED = json.dumps({"rquickjs": {"version": "0.15.0", "crates": {
    p["name"]: p.get("checksum") for p in __import__("tomllib").loads((ROOT / "official/Cargo.lock").read_text())["package"]
    if p["name"] in ("rquickjs", "rquickjs-core", "rquickjs-sys") and p.get("version") == "0.15.0"}}})


REVIEWED_DIR = Path("crates/deckpilot-plugin-registry/publisher/reviewed")
SCRIPTS = "scripts"
KEY_EFFECTS_PATH = "key-effects"
KEY_EFFECTS_REASON = "held again by tools/tests/test_check_official.py (a pin before plugin API 1.15)"


def rehold_key_effects(root):
    """The copy holds Key Effects ahead of the pin again, as at any pin
    before plugin API 1.15 (case does it for those pins)."""
    policy(lambda d: [e.update(held=KEY_EFFECTS_REASON, hostApi="1.15") for e in d["plugins"]
                      if e["path"] == KEY_EFFECTS_PATH])(root)


def pin_api(extra):
    """The plugin API of the pin a case runs against: the last
    --plugin-api of `extra`, else the committed pin's."""
    apis = [extra[i + 1] for i, a in enumerate(extra[:-1]) if a == "--plugin-api"]
    return tuple(int(x) for x in (apis[-1] if apis else ENV["DECKPILOT_PLUGIN_API"]).split("."))
# The reviewed files of the committed deckpilot.scripts version (0.1.1, the
# dependency-only rebuild of the bundled 0.1.0), as the stand-in keeps them.
SCRIPTS_VERSION = json.loads((ROOT / "official" / SCRIPTS / "manifest.json").read_text())["version"]
SCRIPTS_REVIEWED = REVIEWED_DIR / f"deckpilot.scripts-{SCRIPTS_VERSION}"
# A version after it that nothing reviewed.
SCRIPTS_NEXT = "0.1.{}".format(int(SCRIPTS_VERSION.split(".")[2]) + 1)


def deckpilot_of(tmp):
    """A stand-in for the pinned DeckPilot checkout: its fixture, the
    reviewed privileged policy and the contract of every bundled release."""
    dp = Path(tmp) / "deckpilot"
    shutil.copytree(ROOT / "official" / FIXTURE, dp / "plugins/first-party" / FIXTURE)
    # The reviewed privileged policy, as the pinned DeckPilot carries it.
    record = dp / "crates/deckpilot-plugin-registry/publisher/privileged-policy.json"
    record.parent.mkdir(parents=True)
    shutil.copy(ROOT / "official/privileged-policy.json", record)
    contracts_of(ROOT / "official", dp)
    return dp


def contract(fn, path=H):
    """Edits the contract manifest of official/<path> in the stand-in."""
    hid = next(e["id"] for e in POLICY["plugins"] if e["path"] == path)
    return lambda dp: edit_json(dp / "plugins/first-party/contracts" / hid / "manifest.json", fn)


def case(name, change, want_ok, message="", extra=(), deckpilot=None, patch=None):
    """`patch`: the check runs as a copy of check-official.py with this
    change of its text."""
    global passed, failed
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "official"
        shutil.copytree(ROOT / "official", root, ignore=shutil.ignore_patterns("target"))
        # The fixture's schema test reads ../../../../schemas: not needed here.
        if deckpilot is not None:
            dp = deckpilot_of(tmp)
            deckpilot(dp)
            extra = (*extra, "--deckpilot", str(dp))
        # The committed deckpilot.key-effects needs plugin API 1.15: below
        # it, the copy holds it ahead again, as such a pin would.
        if pin_api(extra) < (1, 15):
            rehold_key_effects(root)
        change(root)
        script = CHECK
        if patch is not None:
            script = Path(tmp) / "check-official-patched.py"
            script.write_text(patch(CHECK.read_text()))
        rc, out = run(root, *extra, script=script)
    ok = (rc == 0) == want_ok and re.search(message, out)
    if ok:
        passed += 1
        print(f"ok   {name}")
    else:
        failed += 1
        print(f"FAIL {name}: exit {rc}: {out.strip()}")


def edit_json(path, fn):
    data = json.loads(path.read_text())
    fn(data)
    path.write_text(json.dumps(data, indent=2) + "\n")


def manifest(fn, member=FIXTURE):
    return lambda root: edit_json(root / member / "manifest.json", fn)


def hold(*paths):
    """plugins.json of the copy marks these plugins held again."""
    return policy(lambda d: [e.update(held=HELD_REASON) for e in d["plugins"] if e["path"] in paths])


def held_entry(fn):
    return lambda root: (hold(H)(root), policy(lambda d: fn(next(e for e in d["plugins"] if e["path"] == H)))(root))


def policy(fn):
    return lambda root: edit_json(root / "plugins.json", fn)


def write(rel, text):
    return lambda r: (r / rel).write_text(text)


def append(rel, text):
    return lambda r: (r / rel).write_text((r / rel).read_text() + text)


def replace(rel, old, new):
    def change(root):
        p = root / rel
        p.write_text(p.read_text().replace(old, new))
    return change


def reviewed_sources_again(root):
    """official/reviewed-sources.json of the copy, for its bytes."""
    printed = subprocess.run([sys.executable, "-I", str(CHECK), "--root", str(root), "--print-reviewed-sources"],
                             capture_output=True, text=True, check=True).stdout
    (root / "reviewed-sources.json").write_text(printed)


case("the committed tree passes", lambda r: None, True, r"[0-9]+ member\(s\) checked")
case("--list", lambda r: None, True, r"test-fixtures/example-default deckpilot.example-default 0\.1\.0 deckpilot-example-default fixture", extra=["--list"])
case("another SDK rev", replace("Cargo.toml", COMMIT, "0" * 40), False, "must be pinned to rev")
case("a branch instead of a rev", replace("Cargo.toml", f'rev = "{COMMIT}"', 'branch = "main"'), False, "branch or tag")
case("another git repository", replace("Cargo.toml", "https://github.com/knittingcode/deckpilot\"", "https://github.com/acme/deckpilot\""), False, "only https://github.com/knittingcode/deckpilot")
case("a path dependency outside official/", replace("Cargo.toml", "[workspace.lints.rust]", 'x = { path = "../../deckpilot" }\n\n[workspace.lints.rust]'), False, "leaves official/")
case("no Cargo.lock", lambda r: (r / "Cargo.lock").unlink(), False, "Cargo.lock is missing")
case("a lock on another DeckPilot rev", replace("Cargo.lock", COMMIT, "1" * 40), False, "is not DeckPilot at")
case("a member not in plugins.json", policy(lambda d: d.update(fixtures=[])), False, "not in plugins.json")
case("a permission outside the policy", manifest(lambda m: m["permissions"].append({"kind": "storage", "justification": "x"})), False, "reviewed policy change")
case("process execution", manifest(lambda m: m["permissions"].append({"kind": "tools", "tools": [{"executable": "git"}], "justification": "x"})), False, r"process execution|privileged kind")
case("a privileged kind", manifest(lambda m: m["permissions"].append({"kind": "hostViews", "justification": "x"})), False,
     "gate is closed|does not admit it")
case("a plugin API the pin does not provide", manifest(lambda m: m["engines"].update(pluginApi="^1.99")), False, "not satisfied")
# A range that starts just above the pinned DeckPilot's version.
ABOVE_PIN = "{}.{}.0".format(*(lambda v: (v[0], v[1] + 1))([int(x) for x in ENV["DECKPILOT_VERSION"].split(".")]))
case("a DeckPilot range without the pin", manifest(lambda m: m["engines"].update(deckpilot=f">={ABOVE_PIN} <1.0.0")), False, "does not accept")
case("another publisher", manifest(lambda m: m["publisher"].update(id="acme")), False, "publisher.id")
case("a fixture with a bundled id", manifest(lambda m: m.update(id="deckpilot.github")), False, r"plugins.json's|fixture")
case("a released plugin that DeckPilot does not bundle",
     policy(lambda d: d.update(plugins=d["fixtures"], fixtures=[])), False, "not a plugin DeckPilot bundles")
case("--release refuses a fixture", lambda r: None, False, "not a released official plugin", extra=["--release", "deckpilot.example-default"])
# Held plugins: source only. Privileged usages are allowed in source for a
# held plugin and nothing else; --list marks it, --release refuses it. The
# committed plugins.json holds none: the five privileged plugins are
# released, exactly as reviewed; each case holds one again in its copy.
if not HELD and len(REVIEWED) == len(PRIVILEGED):
    passed += 1
    print("ok   the committed plugins.json holds no plugin; the five privileged plugins are released")
else:
    failed += 1
    print(f"FAIL the committed plugins.json still holds {[e['id'] for e in HELD]} or lacks a privileged plugin")
hm = json.loads((ROOT / "official" / H / "manifest.json").read_text())
case("--list marks a held plugin", hold(H), True,
     rf"(?m)^{re.escape(H)} deckpilot\.{re.escape(H)} {re.escape(hm['version'])} \S+ held$", extra=["--list"])
case(f"--list marks the reviewed plugins released, projects {PROJECTS_VERSION} among them", lambda r: None, True,
     "(?s)" + "".join(rf"(?=.*(?m:^{re.escape(x['path'])} {re.escape(x['id'])} \S+ \S+ plugin$))" for x in RELEASED_PRIVILEGED)
     + rf"(?=.*(?m:^projects deckpilot\.projects {PV_RE} \S+ plugin$))",
     extra=["--list"])
case("check prints every held plugin with its reason", hold(*PRIVILEGED), True,
     "(?s)" + "".join(rf"(?=.*held: {re.escape(x['id'])} \S+: {re.escape(HELD_REASON)})" for x in REVIEWED))
for x in RELEASED_PRIVILEGED:
    case(f"--release accepts {x['id']}: exactly the approved record", lambda r: None, True, r"member\(s\) checked",
         extra=["--release", x["id"]])
    case(f"--release refuses {x['id']} held again", hold(x["path"]), False, "not a released official plugin",
         extra=["--release", x["id"]])
    case(f"{x['id']}, its review pending, is refused",
         lambda r: edit_json(r / "privileged-policy.json", lambda d: d["review"].update(outcome="pending")),
         False, "no approved security review", extra=["--release", x["id"]])
case("held for nothing", lambda r: (held_entry(lambda e: e.update(permissions=[]))(r),
                                    manifest(lambda m: (m.update(permissions=[]), m.pop("contributes", None)), H)(r)),
     False, "nothing holds it")
case("held without a reason", held_entry(lambda e: e.update(held=True)), False, "is a reason")
case("held with an empty reason", held_entry(lambda e: e.update(held="  ")), False, "is a reason")
case("held does not widen the permission policy",
     lambda r: (hold(H)(r), manifest(lambda m: m["permissions"].append({"kind": "storage", "justification": "x"}), H)(r)),
     False, "reviewed policy change")
case("held does not widen process execution",
     lambda r: (held_entry(lambda e: e["permissions"].append("tools"))(r),
                manifest(lambda m: m["permissions"].append({"kind": "tools", "tools": [{"executable": "sh"}], "justification": "x"}), H)(r)),
     False, "process execution")
case("the source is the release DeckPilot bundles (its contract)", lambda r: None, True, r"member\(s\) checked",
     deckpilot=lambda dp: None)
case("the source is newer than the contract, from its own repository", lambda r: None, True, r"member\(s\) checked",
     deckpilot=contract(lambda m: m.update(version="0.0.9", repository={
         "type": "git", "url": "https://github.com/knittingcode/deckpilot", "directory": f"plugins/first-party/{H}"})))
case("the source is older than the contract", lambda r: None, False, "is older than DeckPilot's contract",
     deckpilot=contract(lambda m: m.update(version="9.0.0")))
case("a manifest field that differs from DeckPilot's", manifest(lambda m: m.update(keywords=["x"]), H), False,
     "`keywords` differs from DeckPilot's", deckpilot=lambda dp: None)
case("a locale that differs from DeckPilot's",
     lambda r: (r / H / "locales/pl.json").write_text((r / H / "locales/pl.json").read_text() + " "), False,
     "locales/pl.json differs", deckpilot=lambda dp: None)
case("a LICENSE that differs from DeckPilot's",
     lambda r: (r / H / "LICENSE").write_text((r / H / "LICENSE").read_text() + " "), False,
     "LICENSE differs", deckpilot=lambda dp: None)
case("a plugin without a contract at the pin fails, never skipped", lambda r: None, False,
     "has no contract plugins/first-party/contracts/deckpilot.docker",
     deckpilot=lambda dp: shutil.rmtree(dp / "plugins/first-party/contracts/deckpilot.docker"))
case("no contracts at all (a DeckPilot before #392) fails", lambda r: None, False, "has no contract",
     deckpilot=lambda dp: shutil.rmtree(dp / "plugins/first-party/contracts"))
case("a held fixture", policy(lambda d: d["fixtures"][0].update(held="x")), False, "for a plugin only")

# Held ahead of the pin (AHEAD_OF_PIN): a plugin whose plugin API the
# pinned DeckPilot lacks. Each case adds a synthetic member (a copy of the
# fixture under an AHEAD_OF_PIN id) to its copy of official/, so these
# rules are tested without either plugin's source.
AHEAD_REASON = "needs a plugin API the pin lacks (tools/tests/test_check_official.py)"


def ahead_member(pid="deckpilot.scripts", path="scripts", api="1.14", kinds=("scripts",), held=True,
                 host_api=None, edit=None):
    """Adds a synthetic member to the copy: the fixture under an id of
    AHEAD_OF_PIN, held ahead of the pin at `api`, declaring `kinds`."""
    def change(root):
        dst = root / path
        # The committed plugin of that id, if there is one, is replaced.
        policy(lambda d: d.update(plugins=[e for e in d["plugins"] if e["id"] != pid and e["path"] != path]))(root)
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(root / FIXTURE, dst)
        cargo = (dst / "Cargo.toml").read_text()
        cargo = re.sub(r'(?m)^name = "[^"]+"', f'name = "{pid.replace(".", "-")}"', cargo, count=1)
        (dst / "Cargo.toml").write_text(cargo)

        def m(man):
            man["id"] = pid
            man["engines"]["pluginApi"] = f"^{api}"
            man.setdefault("permissions", []).extend({"kind": k, "justification": "x"} for k in kinds)
            if edit:
                edit(man)
        edit_json(dst / "manifest.json", m)
        ws = root / "Cargo.toml"
        text = ws.read_text()
        block = re.search(r"(?ms)^members = \[(.*?)\]", text)
        names = sorted(set(re.findall(r'"([^"]+)"', block.group(1))) | {path})
        text = text[:block.start()] + "members = [\n" + "".join(f'    "{n}",\n' for n in names) + "]" + text[block.end():]
        ws.write_text(text)
        kinds_now = sorted({p["kind"] for p in json.loads((dst / "manifest.json").read_text())["permissions"]})
        entry = {"path": path, "id": pid, "permissions": kinds_now}
        if held:
            entry["held"] = AHEAD_REASON
        if host_api != "":
            entry["hostApi"] = host_api or api
        policy(lambda d: d["plugins"].append(entry))(root)
        # A synthetic deckpilot.scripts replaces the reviewed one: its
        # reviewed sources are recorded for its bytes.
        reviewed_sources_again(root)
    return change


def then(*changes):
    return lambda root: [c(root) for c in changes]


SCRIPTS_REASON = "held again by tools/tests/test_check_official.py"


def rehold_scripts(root):
    """The copy holds Scripts ahead of the pin again (as at an older pin)."""
    policy(lambda d: [e.update(held=SCRIPTS_REASON, hostApi="1.14") for e in d["plugins"] if e["path"] == SCRIPTS])(root)


GP = dict(pid="deckpilot.git-providers", path="git-providers", api="1.14", kinds=("connections",))
CALLS = dict(pid="deckpilot.calls", path="calls", api="1.16", kinds=("calls",))
KEY_EFFECTS = dict(pid="deckpilot.key-effects", path="key-effects", api="1.15", kinds=("keyEffects",))
# The synthetic member under deckpilot.scripts is held ahead as at a pin of
# plugin API 1.13 (before DeckPilot bundled it at 1.14): P13.
P13 = ["--plugin-api", "1.13"]


def unbundled(*ids):
    """A copy of the checker at a pin that does not bundle `ids`."""
    def patch(text):
        for pid in ids:
            assert text.count(f'"{pid}", ') == 1
            text = text.replace(f'"{pid}", ', "", 1)
        return text
    return patch


def bundles_calls(text):
    """A copy of the checker at a pin that bundles deckpilot.calls."""
    line = '"deckpilot.docker", "deckpilot.git", "deckpilot.github", '
    assert text.count(line) == 1
    return text.replace(line, '"deckpilot.calls", ' + line, 1)


case("held ahead of the pin: checked, no contract at the pin", ahead_member(), True,
     r"(?s)(?=.*official/scripts: held ahead of the pin \(plugin API 1\.14\))(?=.*held: deckpilot\.scripts 0\.1\.0: "
     + re.escape(AHEAD_REASON) + ")", deckpilot=lambda dp: shutil.rmtree(dp / SCRIPTS_REVIEWED), extra=P13,
     patch=unbundled("deckpilot.scripts"))
case("held ahead of the pin: deckpilot.git-providers at 1.14", ahead_member(**GP), True, r"held: deckpilot\.git-providers")
case("held ahead of the pin: deckpilot.calls at 1.16", ahead_member(**CALLS), True, r"held: deckpilot\.calls")
case("deckpilot.calls at another level", ahead_member(**dict(CALLS, host_api="1.15")), False, "`hostApi` is only", extra=P13)
case("a pin that reaches 1.16 but does not bundle it: still held", ahead_member(**CALLS), True, r"held: deckpilot\.calls",
     extra=["--plugin-api", "1.16"])
case("a pin that reaches 1.16 and bundles it", ahead_member(**CALLS), False, "remove `hostApi`", extra=["--plugin-api", "1.16"],
     patch=bundles_calls)
case("held ahead of the pin: deckpilot.key-effects at 1.15", ahead_member(**KEY_EFFECTS), True,
     r"held: deckpilot\.key-effects", extra=["--plugin-api", "1.14"])
case("deckpilot.key-effects at another level", ahead_member(**dict(KEY_EFFECTS, host_api="1.16")), False,
     "`hostApi` is only")
case("a pin that reaches 1.15 but does not bundle it: still held", ahead_member(**KEY_EFFECTS), True,
     r"held: deckpilot\.key-effects", extra=["--plugin-api", "1.15"], patch=unbundled("deckpilot.key-effects"))
case("a pin that reaches 1.15 and bundles it", ahead_member(**KEY_EFFECTS), False, "remove `hostApi`",
     extra=["--plugin-api", "1.15"])
case("the keyEffects kind on any other plugin",
     then(manifest(lambda m: m["permissions"].append({"kind": "keyEffects", "scope": "trigger", "justification": "x"})),
          policy(lambda d: d["fixtures"][0]["permissions"].append("keyEffects"))), False,
     r"declares \['keyEffects'\], kinds only their own plugin")
# Once a pin bundles Git Providers, `hostApi` goes; its `connections` kind
# (not mirrored in privileged_usages) still holds it, and released it is
# refused without its own policy entry.
def bundles_git_providers(text):
    line = '"deckpilot.docker", "deckpilot.git", "deckpilot.github", '
    assert text.count(line) == 1
    return text.replace(line, '"deckpilot.git-providers", ' + line, 1)


def gp_without_host_api(held):
    return policy(lambda d: [(e.pop("hostApi"), e.pop("held") if not held else None)
                             for e in d["plugins"] if e["path"] == "git-providers"])


case("git-providers bundled at 1.14: held without hostApi, its connections kind holds it", gp_without_host_api(True), True,
     r"held: deckpilot\.git-providers", patch=bundles_git_providers)
case("git-providers bundled at 1.14, released: refused without its policy entry", gp_without_host_api(False), False,
     r"official/git-providers: .*the `connections` permission: the reviewed privileged policy .* does not admit it: "
     r"the review does not cover deckpilot\.git-providers", extra=["--release", "deckpilot.git-providers"],
     patch=bundles_git_providers)
# Git Providers at the committed pin: plugin API 1.14, which it needs, but
# DeckPilot does not bundle it (no policy entry, no bundling yet): held ahead.
case("deckpilot.git-providers at a 1.14 pin that does not bundle it: held ahead", lambda r: None, True,
     r"(?sm)(?=.*^deckpilot\.git-providers 1\.14$)", extra=["--ahead"])
case("deckpilot.git-providers: --release refuses it", lambda r: None, False, "not a released official plugin",
     extra=["--release", "deckpilot.git-providers"])
case("--ahead lists them", then(ahead_member(), ahead_member(**GP)), True,
     r"(?sm)(?=.*^deckpilot\.scripts 1\.14$)(?=.*^deckpilot\.git-providers 1\.14$)", extra=[*P13, "--ahead"])
case("--list marks it held", ahead_member(), True, r"(?m)^scripts deckpilot\.scripts 0\.1\.0 deckpilot-scripts held$",
     extra=[*P13, "--list"])
case("--release refuses it", ahead_member(), False, "not a released official plugin", extra=[*P13, "--release", "deckpilot.scripts"])
case("ahead of the pin but not held", ahead_member(held=False), False, "`hostApi` is only", extra=P13)
case("ahead of the pin at another level", ahead_member(host_api="1.13"), False, "`hostApi` is only", extra=P13)
case("ahead of the pin: an id the table does not name", ahead_member(pid="deckpilot.other", path="other", kinds=()),
     False, "`hostApi` is only")
case("ahead of the pin: a released plugin", held_entry(lambda e: e.update(hostApi="1.13")), False, "`hostApi` is only")
case("without hostApi it is an unbundled plugin with an unknown API", ahead_member(**GP, host_api=""), False,
     "not a plugin DeckPilot bundles")
case("a pin that reaches its API", ahead_member(), False, "remove `hostApi`", extra=[*P13, "--plugin-api", "1.14"])
# Once the pin reaches its API and `hostApi` is removed, the plugin keeps its
# own kinds: whatever else refuses it then, never "kinds only their own".
case("a pin that reaches its API: its own kinds stay its own", ahead_member(**GP, host_api=""), False,
     r"^(?![\s\S]*kinds only their own)[\s\S]*not a plugin DeckPilot bundles", extra=["--plugin-api", "1.14"])
case("a pin that reaches its API: another plugin's kinds stay refused",
     ahead_member(host_api="", kinds=("scripts", "connections")), False, r"declares \['connections'\], kinds only their own",
     extra=[*P13, "--plugin-api", "1.14"])
case("ahead of the pin: engines.pluginApi is exactly its level",
     ahead_member(edit=lambda m: m["engines"].update(pluginApi="^1.9")), False, r"must be \^1\.14", extra=P13)
case("ahead of the pin: the permission policy still applies",
     then(ahead_member(), policy(lambda d: d["plugins"][-1]["permissions"].remove("notifications"))), False,
     "a change of permissions is a reviewed policy change", extra=P13)
case("ahead of the pin: no process execution through tools",
     ahead_member(kinds=("scripts", "tools"), edit=lambda m: m["permissions"][-1].update(tools=[{"executable": "git"}])),
     False, r"process execution \(`tools`\) is only for", extra=P13)
case("its kinds on any other plugin",
     then(manifest(lambda m: m["permissions"].append({"kind": "scripts", "fs": True, "justification": "x"})),
          policy(lambda d: d["fixtures"][0]["permissions"].append("scripts"))), False, "kinds only their own plugin")
case("another ahead plugin's kind", ahead_member(**{**GP, "kinds": ("connections", "scripts")}), False,
     r"declares \['scripts'\], kinds only their own plugin")
case("the calls kind on any other plugin",
     then(manifest(lambda m: m["permissions"].append({"kind": "calls", "control": True, "justification": "x"})),
          policy(lambda d: d["fixtures"][0]["permissions"].append("calls"))), False,
     r"declares \['calls'\], kinds only their own plugin")
case("the calls kind on another ahead plugin", ahead_member(**{**GP, "kinds": ("connections", "calls")}), False,
     r"declares \['calls'\], kinds only their own plugin")
case("ahead of the pin: a contract at the pin is compared", ahead_member(), False, "differs from DeckPilot's",
     deckpilot=lambda dp: (shutil.copytree(ROOT / "official" / FIXTURE, dp / "plugins/first-party/contracts/deckpilot.scripts"),
                           edit_json(dp / "plugins/first-party/contracts/deckpilot.scripts/manifest.json",
                                     lambda m: m.update(id="deckpilot.scripts"))), extra=P13)

# deckpilot.projects held ahead of the pin. The committed source, 0.3.0, is
# held at plugin API 1.13 (the cases after case_ahead's); case_ahead holds
# 0.2.0 at 1.12 again, as it was before its release, so the rule of
# appended variables stays tested.
PV = "contributes.variables"


def projects(fn):
    return manifest(fn, PROJECTS)


def projects_locale(name, fn):
    return lambda root: edit_json(root / PROJECTS / "locales" / name, fn)


def projects_contract(fn):
    return lambda dp: edit_json(dp / "plugins/first-party/contracts/deckpilot.projects/manifest.json", fn)


def appended(**fields):
    def fn(m):
        v = dict(m["contributes"]["variables"][-1], id="current.other")
        v.update(fields)
        for k in [k for k, x in fields.items() if x is None]:
            v.pop(k)
        m["contributes"]["variables"].append(v)
    return projects(fn)


def projects_as(root, version):
    """The copy's deckpilot.projects becomes the derived `version` (0.1.1 or
    0.2.0; the module's source stays), its reviewed sources recorded for
    those bytes."""
    m, locales = projects_previous(root) if version == PROJECTS_PREVIOUS_VERSION else projects_release(root)
    write_files(root / PROJECTS, m, locales)
    cargo = root / PROJECTS / "Cargo.toml"
    cargo.write_text(re.sub(r'(?m)^version = "[^"]+"', f'version = "{version}"', cargo.read_text(), count=1))
    reviewed_sources_again(root)


AHEAD_PROJECTS_LINE = '    "deckpilot.projects": {"api": "1.13", "kinds": []},\n'


def at_1_12(text):
    assert text.count(AHEAD_PROJECTS_LINE) == 1
    return text.replace(AHEAD_PROJECTS_LINE, AHEAD_PROJECTS_LINE.replace("1.13", "1.12"))


def case_ahead(name, change, want_ok, message="", extra=(), deckpilot=None):
    """A case of deckpilot.projects 0.2.0 held ahead of the pin at plugin API
    1.12, as it was before its release (and as any released, contract-bound
    plugin that needs the next plugin API is): its copy of official/ makes
    the source the derived 0.2.0, held with `hostApi` 1.12, checked by a
    copy of check-official.py whose AHEAD_OF_PIN names 1.12 for it, against
    a pin of plugin API 1.11 (`extra` may name another) and DeckPilot's
    0.1.1 contract."""
    def setup(root):
        rehold_scripts(root)
        projects_as(root, PROJECTS_PREVIOUS_VERSION)
        policy(lambda d: [e.update(held=HELD_REASON, hostApi="1.12") for e in d["plugins"] if e["path"] == PROJECTS])(root)
        change(root)
    def pin(dp):
        # DeckPilot bundled 0.1.1 then.
        write_files(dp / "plugins/first-party/contracts/deckpilot.projects", *projects_release(ROOT / "official"))
        deckpilot(dp)
    case(name, setup, want_ok, message, extra=("--plugin-api", "1.11", *extra),
         deckpilot=None if deckpilot is None else pin, patch=at_1_12)


ok_tree = r"(?s)^(?!.*official/projects: held ahead of the pin).*member\(s\) checked"
case_ahead("projects held ahead: its contract is compared, the 1.12 additions accepted", lambda r: None, True, ok_tree,
     deckpilot=lambda dp: None)
case_ahead("projects held ahead: --ahead lists it", lambda r: None, True, r"(?m)^deckpilot\.projects 1\.12$", extra=["--ahead"])
case_ahead("projects held ahead: --release refuses it", lambda r: None, False, "not a released official plugin",
     extra=["--release", "deckpilot.projects"])
case_ahead("projects held ahead: without its contract at the pin it fails, never skipped", lambda r: None, False,
     "has no contract plugins/first-party/contracts/deckpilot.projects",
     deckpilot=lambda dp: shutil.rmtree(dp / "plugins/first-party/contracts/deckpilot.projects"))
case_ahead("projects held ahead: a pin that reaches 1.12", lambda r: None, False, "remove `hostApi`",
     extra=["--plugin-api", "1.12"])
case_ahead("projects held ahead: hostApi without held", policy(lambda d: [e.pop("held") for e in d["plugins"] if e["path"] == PROJECTS]),
     False, "`hostApi` is only")
case_ahead("projects held ahead: hostApi at another level",
     policy(lambda d: [e.update(hostApi="1.13") for e in d["plugins"] if e["path"] == PROJECTS]), False, "`hostApi` is only")
case_ahead("projects held ahead: engines.pluginApi is exactly ^1.12", projects(lambda m: m["engines"].update(pluginApi="^1.13")),
     False, r"must be \^1\.12")
case_ahead("projects held ahead: a changed action", projects(lambda m: m["contributes"]["actions"][0]["node"].update(timeoutMs=6000)),
     False, r"`contributes\.actions` differs from DeckPilot's contract", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a changed setting",
     projects(lambda m: m["contributes"]["settings"]["fields"][0]["default"].update(value=False)),
     False, r"`contributes\.settings` differs", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a removed variable", projects(lambda m: m["contributes"]["variables"].pop(1)), False,
     r"`contributes\.variables` does not begin with DeckPilot's contract", deckpilot=lambda dp: None)
case_ahead("projects held ahead: reordered variables",
     projects(lambda m: m["contributes"]["variables"].insert(0, m["contributes"]["variables"].pop(2))), False,
     r"`contributes\.variables` does not begin with DeckPilot's contract", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a changed existing variable",
     projects(lambda m: m["contributes"]["variables"][0].update(sensitive=True)), False,
     r"`contributes\.variables` does not begin with DeckPilot's contract", deckpilot=lambda dp: None)
case_ahead("projects held ahead: an appended variable of a 1.9 source", appended(source="host:project.id", valueType={"type": "string"}),
     False, r"variables\[5\]: appended without a host source of plugin API 1\.12", deckpilot=lambda dp: None)
case_ahead("projects held ahead: an appended variable without a source", appended(source=None), False,
     r"variables\[5\]: appended without a host source of plugin API 1\.12", deckpilot=lambda dp: None)
case_ahead("projects held ahead: an appended variable of an unknown source", appended(source="host:project.secret"), False,
     r"appended without a host source of plugin API 1\.12", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a 1.12 source with another value type",
     projects(lambda m: m["contributes"]["variables"][4].update(valueType={"type": "map", "of": "repository"})), False,
     r"variables\[4\]: `host:project\.repository` takes exactly the value type", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a 1.12 source in another scope",
     projects(lambda m: m["contributes"]["variables"][3].update(scope="profile")), False,
     r"variables\[3\]: `host:project\.repositories` is a project value", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a new permission",
     then(projects(lambda m: m["permissions"].append({"kind": "notifications", "justification": "t:permissions.profile"})),
          policy(lambda d: [e["permissions"].append("notifications") for e in d["plugins"] if e["path"] == PROJECTS])),
     False, r"official/projects/manifest\.json: `permissions` differs from DeckPilot's", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a broader existing permission",
     projects(lambda m: m["permissions"][1].update(open=True)), False,
     r"official/projects/manifest\.json: `permissions` differs from DeckPilot's", deckpilot=lambda dp: None)
case_ahead("projects held ahead: another top-level field", projects(lambda m: m.update(keywords=["x"])), False,
     r"`keywords` differs from DeckPilot's", deckpilot=lambda dp: None)
case_ahead("projects held ahead: the version of the contract",
     then(projects(lambda m: m.update(version=PROJECTS_RELEASED_VERSION)),
          replace(f"{PROJECTS}/Cargo.toml", 'version = "0.2.0"', f'version = "{PROJECTS_RELEASED_VERSION}"')),
     False, "is DeckPilot's contract's; held ahead of the pin", deckpilot=lambda dp: None)
case_ahead("projects held ahead: older than the contract", lambda r: None, False, "is older than DeckPilot's contract",
     deckpilot=projects_contract(lambda m: m.update(version="9.0.0")))
case_ahead("projects held ahead: a changed existing locale text",
     projects_locale("pl.json", lambda d: d["variables"]["id"].update(name="Identyfikator")), False,
     r"locales/pl\.json: `variables\.id\.name` differs from DeckPilot's", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a removed locale text",
     projects_locale("en.json", lambda d: d["errors"].pop("no-projects")), False,
     r"locales/en\.json: `errors\.no-projects` differs from DeckPilot's", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a locale text no appended variable names",
     projects_locale("en.json", lambda d: d["variables"].update(other={"name": "x"})), False,
     r"locales/en\.json: `variables\.other\.name` is added, but no addition names it", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a missing text of an appended variable",
     projects_locale("pl.json", lambda d: d["variables"]["repository"].pop("description")), False,
     r"locales/pl\.json: `variables\.repository\.description`, a text of an addition, is missing",
     deckpilot=lambda dp: None)
case_ahead("projects held ahead: another locale file",
     lambda r: shutil.copy(r / PROJECTS / "locales/en.json", r / PROJECTS / "locales/de.json"), False,
     r"official/projects/locales: files differ", deckpilot=lambda dp: None)
case_ahead("projects held ahead: other asset bytes",
     lambda r: (r / PROJECTS / "assets/icon-128.png").write_bytes((r / PROJECTS / "assets/icon-128.png").read_bytes() + b"x"),
     False, r"assets/icon-128\.png differs from DeckPilot's", deckpilot=lambda dp: None)
case_ahead("projects held ahead: another LICENSE",
     lambda r: (r / PROJECTS / "LICENSE").write_text((r / PROJECTS / "LICENSE").read_text() + " "), False,
     "LICENSE differs", deckpilot=lambda dp: None)
# Review fixes of #98: JSON-strict top-level fields, bounded appended
# variables, locale keys reached twice, locale subdirectories, engines.
case_ahead("projects held ahead: a permission value of another JSON type (1 for true)",
     projects(lambda m: m["permissions"][0].update(select=1)), False,
     r"official/projects/manifest\.json: `permissions` differs from DeckPilot's", deckpilot=lambda dp: None)
case_ahead("projects held ahead: an appended variable marked sensitive",
     projects(lambda m: m["contributes"]["variables"][3].update(sensitive=False)), False,
     r"variables\[3\]: fields .*exactly", deckpilot=lambda dp: None)
case_ahead("projects held ahead: an appended variable marked deprecated",
     projects(lambda m: m["contributes"]["variables"][4].update(deprecated=True)), False,
     r"variables\[4\]: fields .*exactly", deckpilot=lambda dp: None)
case_ahead("projects held ahead: an appended variable with another field",
     projects(lambda m: m["contributes"]["variables"][4].update(extra="x")), False,
     r"variables\[4\]: fields .*exactly", deckpilot=lambda dp: None)
case_ahead("projects held ahead: an appended variable without its description",
     projects(lambda m: m["contributes"]["variables"][4].pop("description")), False,
     r"variables\[4\]: fields .*exactly", deckpilot=lambda dp: None)
case_ahead("projects held ahead: an appended variable that requires nothing",
     projects(lambda m: m["contributes"]["variables"][3].update(requires=[])), False,
     r"variables\[3\]: `host:project\.repositories` requires exactly", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a 1.12 source appended twice",
     projects(lambda m: m["contributes"]["variables"].append(dict(m["contributes"]["variables"][4], id="current.again"))),
     False, r"variables\[5\]: `host:project\.repository` is declared twice", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a locale key reached twice (dotted and nested)",
     projects_locale("en.json", lambda d: (d["variables"]["id"].update(name="X"), d.update({"variables.id.name": "Project id"}))),
     False, r"locales/en\.json: the keys \['variables\.id\.name'\] are reached twice", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a subdirectory under locales/",
     lambda r: ((r / PROJECTS / "locales/sub").mkdir(), shutil.copy(r / PROJECTS / "locales/en.json", r / PROJECTS / "locales/sub/en.json")),
     False, r"official/projects/locales: locales/ holds \['sub', 'sub/en\.json'\]", deckpilot=lambda dp: None)
case_ahead("projects held ahead: another engines.sdk", projects(lambda m: m["engines"].update(sdk="0.2.0")), False,
     r"`engines` differs from DeckPilot's deckpilot\.projects at the pinned commit beyond", deckpilot=lambda dp: None)
case_ahead("projects held ahead: another engines key", projects(lambda m: m["engines"].update(abi="2")), False,
     r"`engines` differs from DeckPilot's deckpilot\.projects at the pinned commit beyond", deckpilot=lambda dp: None)
case_ahead("projects held ahead: its reviewed sources still apply", lambda r: (r / PROJECTS / "src/lib.rs").write_text(
     (r / PROJECTS / "src/lib.rs").read_text() + "\n"), False, r"official/projects/src/lib\.rs differs from its reviewed bytes")
case_ahead("projects held ahead: its kinds stay the policy's",
     policy(lambda d: [e["permissions"].remove("resources") for e in d["plugins"] if e["path"] == PROJECTS]), False,
     "a change of permissions is a reviewed policy change")
# The additions are of exactly hostApi's level: the same 1.12 variables on a
# plugin held ahead at 1.14 are refused (the synthetic member under
# deckpilot.scripts, with a contract at the pin).
case("held ahead at 1.14: the 1.12 variables are not its additions",
     ahead_member(edit=lambda m: m.setdefault("contributes", {}).setdefault("variables", []).append(
         {"id": "current.repository", "name": "x", "valueType": {"type": "object", "shape": "repository"},
          "scope": "project", "requires": ["project"], "source": "host:project.repository"})),
     False, r"appended without a host source of plugin API 1\.14", extra=P13,
     deckpilot=lambda dp: (shutil.copytree(ROOT / "official" / FIXTURE, dp / "plugins/first-party/contracts/deckpilot.scripts"),
                           edit_json(dp / "plugins/first-party/contracts/deckpilot.scripts/manifest.json",
                                     lambda m: m.update(id="deckpilot.scripts"))))
# The privileged policy is the pin's: it reviews 0.1.1, 0.2.0, the bundled
# 0.3.0 and its dependency-only rebuild 0.3.1, one entry per version
# (DeckPilot's P8 changed both copies).
if PROJECTS_REVIEWED_VERSIONS == ["0.1.1", "0.2.0", "0.3.0", "0.3.1"]:
    passed += 1
    print("ok   the privileged policy reviews deckpilot.projects 0.1.1, 0.2.0, 0.3.0 and 0.3.1")
else:
    failed += 1
    print(f"FAIL the privileged policy reviews deckpilot.projects {PROJECTS_REVIEWED_VERSIONS}")
# What 0.2.0 adds that is privileged: exactly the two host sources of 1.12.
_pm = json.loads((ROOT / "official" / PROJECTS / "manifest.json").read_text())
_spec = __import__("importlib.util").util.spec_from_file_location("check_official_p4", CHECK)
_rules = __import__("importlib.util").util.module_from_spec(_spec)
_spec.loader.exec_module(_rules)
_new = sorted(set(_rules.privileged_usages(projects_previous(ROOT / "official")[0]))
              - set(_rules.privileged_usages(projects_release(ROOT / "official")[0])))
if _new == [(f"{PV}[3].source", "the host source `host:project.repositories`"),
            (f"{PV}[4].source", "the host source `host:project.repository`")]:
    passed += 1
    print("ok   projects 0.2.0 adds exactly the two 1.12 host sources as privileged usages")
else:
    failed += 1
    print(f"FAIL projects 0.2.0 adds the privileged usages {_new}")
# 0.3.0 adds none: its policy entry has 0.2.0's constructs, and only the
# `resources` permission (with `open`) differs.
if _rules.privileged_usages(_pm) == _rules.privileged_usages(projects_previous(ROOT / "official")[0]):
    passed += 1
    print("ok   projects 0.3.0 has exactly the privileged usages of 0.2.0")
else:
    failed += 1
    print("FAIL projects 0.3.0 has other privileged usages than 0.2.0")


def projects_0_3_0_entry():
    """The privileged policy entry DeckPilot's 1.13 lane adds for 0.3.0:
    0.2.0's constructs, the manifest's exact permissions."""
    constructs = []
    for path, what in _rules.privileged_usages(_pm):
        c = {"path": path, "what": what}
        if _rules.permission_index(path) is None:
            c["value"] = _rules.value_at(_pm, path)
        constructs.append(c)
    return {"id": "deckpilot.projects", "version": "0.3.0", "permissions": _pm["permissions"], "constructs": constructs}


for _version in ("0.3.0", "0.3.1"):
    _entry = [p for p in json.loads((ROOT / "official/privileged-policy.json").read_text())["plugins"]
              if p["id"] == "deckpilot.projects" and p["version"] == _version]
    if _entry and _rules.strict_equal(_entry[0], dict(projects_0_3_0_entry(), version=_version)):
        passed += 1
        print(f"ok   the policy's {_version} entry is 0.2.0's constructs with 0.3.0's exact permissions")
    else:
        failed += 1
        print(f"FAIL the policy's {_version} entry is {_entry}")


def rehold_1_13(root):
    """The copy holds 0.3.0 ahead of the pin again, as before DeckPilot
    provided 1.13 (case13 checks against a pin of 1.12)."""
    policy(lambda d: [e.update(held=HELD_REASON, hostApi=PROJECTS_API) for e in d["plugins"] if e["path"] == PROJECTS])(root)


def case13(name, change, want_ok, message="", extra=(), deckpilot=None):
    """A case of deckpilot.projects 0.3.0 held ahead at plugin API 1.13 (its
    copy holds it again), against a pin of plugin API 1.12 that bundles
    0.2.0: compared with the newest older files DeckPilot has, the 0.2.0
    contract."""
    def pin(dp):
        # DeckPilot bundled 0.2.0 then.
        write_files(dp / "plugins/first-party/contracts/deckpilot.projects", *projects_previous(ROOT / "official"))
        deckpilot(dp)
    case(name, lambda root: (rehold_scripts(root), rehold_1_13(root), change(root)), want_ok, message,
         extra=("--plugin-api", "1.12", *extra), deckpilot=None if deckpilot is None else pin)


# deckpilot.projects 0.3.0, held ahead of the pin at plugin API 1.13 (as it
# was until DeckPilot provided 1.13): compared with DeckPilot's 0.2.0 (the
# newest older version it has), only the additions of 1.13 differ.
def open_action(fn):
    return projects(lambda m: fn(next(a for a in m["contributes"]["actions"] if a["id"] == OPEN_ACTION)))


def resources_permission(fn):
    return projects(lambda m: fn(next(p for p in m["permissions"] if p["kind"] == "resources")))


NO_DP = dict(deckpilot=lambda dp: None)
case13("projects 0.3.0 held ahead: compared with the 0.2.0 contract, the 1.13 additions accepted", lambda r: None, True,
     rf"(?s)(?=.*held: deckpilot\.projects {PV_RE}: )" + ok_tree[4:], **NO_DP)
# As at the pin of #114: DeckPilot bundled 0.2.0 and kept the reviewed
# 0.3.0 files. Held ahead, 0.3.0 is compared with both: the 0.2.0 contract
# (only the 1.13 additions) and its own reviewed files exactly.
def reviewed_0_3_0(edit=None):
    def make(dp):
        dst = dp / REVIEWED_DIR / f"deckpilot.projects-{PROJECTS_VERSION}"
        dst.mkdir(parents=True)
        for name in ("manifest.json", "LICENSE"):
            shutil.copy(ROOT / "official" / PROJECTS / name, dst / name)
        for sub in ("assets", "locales"):
            shutil.copytree(ROOT / "official" / PROJECTS / sub, dst / sub)
        if edit:
            edit_json(dst / "locales/en.json", edit)
    return make


case13("projects 0.3.0 held ahead with its reviewed files at the pin: both comparisons pass", lambda r: None, True,
       rf"(?s)(?=.*held: deckpilot\.projects {PV_RE}: )" + ok_tree[4:], deckpilot=reviewed_0_3_0())
case13("projects 0.3.0 held ahead with its reviewed files at the pin: they are compared exactly", lambda r: None, False,
       r"official/projects/locales/en\.json differs from DeckPilot's",
       deckpilot=reviewed_0_3_0(lambda d: d["permissions"].update(resourcesOpen="Other")))
case13("projects 0.3.0 held ahead: --ahead lists it at 1.13", lambda r: None, True, r"(?m)^deckpilot\.projects 1\.13$",
     extra=["--ahead"])
case13("projects 0.3.0 held ahead: --release refuses it", lambda r: None, False, "not a released official plugin",
     extra=["--release", "deckpilot.projects"])
case13("projects 0.3.0 held ahead: against the 0.1.1 contract, the 1.12 variables are refused",
     lambda r: None, False, r"variables\[3\]: appended without a host source of plugin API 1\.13",
     deckpilot=lambda dp: write_files(dp / "plugins/first-party/contracts/deckpilot.projects",
                                      *projects_release(ROOT / "official")))
case13("projects 0.3.0 held ahead: a pin that reaches 1.13", lambda r: None, False, "remove `hostApi`",
     extra=["--plugin-api", "1.13"])
case13("projects 0.3.0 held ahead: hostApi 1.12", policy(lambda d: [e.update(hostApi="1.12") for e in d["plugins"]
                                                                    if e["path"] == PROJECTS]), False, "`hostApi` is only")
case13("projects 0.3.0 held ahead: engines.pluginApi is exactly ^1.13",
     projects(lambda m: m["engines"].update(pluginApi="^1.12")), False, r"must be \^1\.13")
case13("projects 0.3.0 held ahead: another appended action", projects(lambda m: m["contributes"]["actions"].append(
     dict(m["contributes"]["actions"][-1], id="open-other"))), False, r"`open-other` is appended, but", **NO_DP)
case13("projects 0.3.0 held ahead: open-repository twice", projects(lambda m: m["contributes"]["actions"].append(
     dict(m["contributes"]["actions"][-1]))), False, r"`open-repository` is declared twice", **NO_DP)
case13("projects 0.3.0 held ahead: open-repository changes the context",
     open_action(lambda a: a["node"].update(changesContext=True)), False, r"has a privileged usage", **NO_DP)
case13("projects 0.3.0 held ahead: open-repository with a resource parameter",
     open_action(lambda a: a["parameters"].append({"key": "folder", "label": "x", "required": False,
                                                   "kind": {"type": "resource", "kinds": ["directory"]}})),
     False, r"has a privileged usage", **NO_DP)
case13("projects 0.3.0 held ahead: open-repository before the release's actions",
     projects(lambda m: m["contributes"]["actions"].insert(0, m["contributes"]["actions"].pop())), False,
     r"`contributes\.actions` does not begin with", **NO_DP)
case13("projects 0.3.0 held ahead: a changed action of the release",
     projects(lambda m: m["contributes"]["actions"][0]["node"].update(timeoutMs=6000)), False,
     r"`contributes\.actions` does not begin with", **NO_DP)
case13("projects 0.3.0 held ahead: an error code of another level",
     projects(lambda m: m["contributes"]["errorCodes"].update({"other-code": "t:errors.other-code"})), False,
     r"errorCodes\.other-code is added, but", **NO_DP)
case13("projects 0.3.0 held ahead: an added error code with another text",
     projects(lambda m: m["contributes"]["errorCodes"].update({"not-found": "t:errors.no-projects"})), False,
     r"errorCodes\.not-found is `t:errors\.not-found`", **NO_DP)
case13("projects 0.3.0 held ahead: a changed error code of the release",
     projects(lambda m: m["contributes"]["errorCodes"].update({"no-projects": "t:errors.at-last-project"})), False,
     r"errorCodes\.no-projects differs", **NO_DP)
case13("projects 0.3.0 held ahead: `open` on another permission",
     projects(lambda m: m["permissions"][0].update(open=True)), False, r"`permissions` differs from DeckPilot's", **NO_DP)
case13("projects 0.3.0 held ahead: `open: 1` for true", resources_permission(lambda p: p.update(open=1)), False,
     r"`permissions` differs from DeckPilot's", **NO_DP)
case13("projects 0.3.0 held ahead: `resources` widened beyond `open`",
     resources_permission(lambda p: p.update(roles=["x"])), False, r"`permissions` differs from DeckPilot's", **NO_DP)
# Opening is consented to under exactly the new text, which DeckPilot's
# base has in no locale (the review's first LOW).
for what, text in [("an existing permission's text", "t:permissions.profile"), ("the plugin's name", "t:plugin.name"),
                   ("the unchanged text", "t:permissions.resources"), ("another new key", "t:permissions.other")]:
    case13(f"projects 0.3.0 held ahead: `open` justified by {what}",
         then(resources_permission(lambda p, text=text: p.update(justification=text)),
              *[projects_locale(n, lambda d: d["permissions"].pop("resourcesOpen")) for n in ("en.json", "pl.json")],
              reviewed_sources_again), False,
         r"its justification is exactly the new text `t:permissions\.resourcesOpen`", **NO_DP)
case13("projects 0.3.0 held ahead: the new justification text missing in a locale",
     then(projects_locale("pl.json", lambda d: d["permissions"].pop("resourcesOpen")), reviewed_sources_again), False,
     r"pl\.json: `permissions\.resourcesOpen`, a text of an addition, is missing", **NO_DP)
case13("projects 0.3.0 held ahead: the new justification key already DeckPilot's",
     reviewed_sources_again, False, r"`permissions\.resourcesOpen` is DeckPilot's already",
     deckpilot=lambda dp: [edit_json(dp / "plugins/first-party/contracts/deckpilot.projects/locales" / n,
                                     lambda d: d["permissions"].update(resourcesOpen="x")) for n in ("en.json", "pl.json")])
# The appended action is exactly its reviewed shape (the review's second
# LOW): each mutation with the reviewed sources re-hashed, so only the
# comparison refuses it.
SHAPE = r"`open-repository` is not its reviewed shape"
for what, fn in [
    ("a 1.14 script parameter", lambda a: a["parameters"].append(
        {"key": "script", "label": "t:params.repository.label", "required": False, "kind": {"type": "script"}})),
    ("node.openUrl with a url parameter", lambda a: (a["parameters"].append(
        {"key": "url", "label": "t:params.repository.label", "required": False, "kind": {"type": "text"}}),
        a["node"].update(openUrl={"param": "url"}))),
    ("an extra secret output", lambda a: a["node"]["outputs"].append(
        {"key": "token", "label": "t:outputs.ide", "kind": "secret", "always": False})),
    ("effect modifies with retrySafe", lambda a: a["node"].update(effect="modifies", retrySafe=True)),
    ("a required repository", lambda a: a["parameters"][0].update(required=True)),
    ("a longer key", lambda a: a["parameters"][0]["kind"].update(maxLength=64)),
    ("an output missing", lambda a: a["node"]["outputs"].pop()),
    ("another output kind", lambda a: a["node"]["outputs"][6].update(kind="projectKey")),
    ("a plain-text name", lambda a: a.update(name="Open repository")),
    ("controls", lambda a: a.update(controls={"key": ["press"]})),
]:
    case13(f"projects 0.3.0 held ahead: open-repository with {what}", then(open_action(fn), reviewed_sources_again),
         False, SHAPE, **NO_DP)
case13("projects 0.3.0 held ahead: open-repository's texts are free",
     then(open_action(lambda a: a.update(name="t:actions.cycle.name")),
          *[projects_locale(n, lambda d: d["actions"]["open-repository"].pop("name")) for n in ("en.json", "pl.json")],
          reviewed_sources_again), True,
     r"member\(s\) checked", **NO_DP)
case13("projects 0.3.0 held ahead: a new permission",
     then(projects(lambda m: m["permissions"].append({"kind": "notifications", "justification": "t:permissions.profile"})),
          policy(lambda d: [e["permissions"].append("notifications") for e in d["plugins"] if e["path"] == PROJECTS])),
     False, r"`permissions` differs from DeckPilot's", **NO_DP)
case13("projects 0.3.0 held ahead: a changed setting",
     projects(lambda m: m["contributes"]["settings"]["fields"][0]["default"].update(value=False)), False,
     r"`contributes\.settings` differs", **NO_DP)
case13("projects 0.3.0 held ahead: an appended variable (1.13 has no host source)",
     projects(lambda m: m["contributes"]["variables"].append(dict(m["contributes"]["variables"][4], id="current.again"))),
     False, r"appended without a host source of plugin API 1\.13", **NO_DP)
case13("projects 0.3.0 held ahead: a changed locale text of the release",
     projects_locale("pl.json", lambda d: d["permissions"].update(resources="Inny")), False,
     r"locales/pl\.json: `permissions\.resources` differs", **NO_DP)
case13("projects 0.3.0 held ahead: a locale text no addition names",
     projects_locale("en.json", lambda d: d["params"].update(other={"label": "x"})), False,
     r"`params\.other\.label` is added, but no addition names it", **NO_DP)
case13("projects 0.3.0 held ahead: a new message of the module is accepted",
     then(projects_locale("en.json", lambda d: d["messages"].update(extra="x")),
          projects_locale("pl.json", lambda d: d["messages"].update(extra="x"))), True, r"member\(s\) checked", **NO_DP)
case13("projects 0.3.0 held ahead: a missing text of the action",
     projects_locale("pl.json", lambda d: d["params"].pop("repositoryId")), False,
     r"`params\.repositoryId\.label`, a text of an addition, is missing", **NO_DP)
case13("projects 0.3.0 held ahead: a missing text of an error code",
     projects_locale("en.json", lambda d: d["errors"].pop("ide-not-found")), False,
     r"`errors\.ide-not-found`, a text of an addition, is missing", **NO_DP)
case13("projects 0.3.0 held ahead: another engines.sdk", projects(lambda m: m["engines"].update(sdk="0.2.0")), False,
     r"`engines` differs from DeckPilot's deckpilot\.projects at the pinned commit beyond", **NO_DP)
case13("projects 0.3.0 held ahead: another top-level field", projects(lambda m: m.update(keywords=["x"])), False,
     r"`keywords` differs from DeckPilot's", **NO_DP)
case13("projects 0.3.0 held ahead: other asset bytes",
     lambda r: (r / PROJECTS / "assets/icon-128.png").write_bytes((r / PROJECTS / "assets/icon-128.png").read_bytes() + b"x"),
     False, r"assets/icon-128\.png differs", **NO_DP)
case13("projects 0.3.0 held ahead: its reviewed sources still apply",
     lambda r: (r / PROJECTS / "src/open.rs").write_text((r / PROJECTS / "src/open.rs").read_text() + "\n"), False,
     r"official/projects/src/open\.rs differs from its reviewed bytes")
# Released (the committed state): the pin has plugin API 1.13, the policy
# entry of 0.3.0 and bundles 0.3.0, whose contract 0.3.0 is exactly.
case("projects 0.3.0 released: compared with DeckPilot's 0.3.0 contract", lambda r: None, True,
     r"(?s)^(?!.*official/projects: held).*member\(s\) checked", extra=["--release", "deckpilot.projects"], **NO_DP)
case("projects 0.3.0 released: the 0.2.0 contract of an older pin refuses it", lambda r: None, False,
     r"`contributes` differs from DeckPilot's deckpilot\.projects",
     deckpilot=lambda dp: write_files(dp / "plugins/first-party/contracts/deckpilot.projects",
                                      *projects_previous(ROOT / "official")))
case("projects 0.3.0 released: reviewed files of its version still come first",
     lambda r: None, False, r"locales/en\.json differs from DeckPilot's",
     deckpilot=lambda dp: (shutil.copytree(dp / "plugins/first-party/contracts/deckpilot.projects",
                                           dp / REVIEWED_DIR / f"deckpilot.projects-{PROJECTS_VERSION}"),
                           edit_json(dp / REVIEWED_DIR / f"deckpilot.projects-{PROJECTS_VERSION}/locales/en.json",
                                     lambda d: d["permissions"].update(resourcesOpen="Other"))))
case("projects 0.3.0 released: the contract is compared exactly",
     then(projects_locale("en.json", lambda d: d["permissions"].update(resourcesOpen="Other")), reviewed_sources_again),
     False, r"locales/en\.json differs from DeckPilot's", **NO_DP)
case("projects 0.3.0 released: without its policy entry it is refused",
     lambda r: edit_json(r / "privileged-policy.json", lambda d: d.update(plugins=[
         p for p in d["plugins"] if not (p["id"] == "deckpilot.projects" and p["version"] == PROJECTS_VERSION)])),
     False, rf"not {PV_RE}", extra=["--release", "deckpilot.projects"])
case("projects 0.3.0 released: a pin below 1.13 refuses it", lambda r: None, False, r"not satisfied",
     extra=["--plugin-api", "1.12"])


# deckpilot.key-effects 0.1.0 (the committed state): released, unprivileged.
# The pin (DeckPilot 0.22.0, plugin API 1.15) names it in BUNDLED_PLUGIN_IDS
# and in OFFICIAL_AHEAD_OF_BUNDLE (#656): official before its bundled.json
# lists it, so DeckPilot has neither its contract nor reviewed files, and
# its `keyEffects` kind needs no privileged-policy entry.
KE_FIRST = r"official/key-effects: official ahead of its bundled release"


def bundled_key_effects_contract(dp):
    """DeckPilot bundles it (as from 0.22.1): its contract, the source."""
    src, dst = ROOT / "official" / KEY_EFFECTS_PATH, dp / "plugins/first-party/contracts/deckpilot.key-effects"
    dst.mkdir(parents=True)
    for name in ("manifest.json", "LICENSE"):
        shutil.copy(src / name, dst / name)
    for sub in ("assets", "locales"):
        shutil.copytree(src / sub, dst / sub)


case("key-effects 0.1.0 released: its first release, nothing at the pin to compare with", lambda r: None, True,
     r"(?s)(?=.*" + KE_FIRST + r")(?!.*held: deckpilot\.key-effects).*member\(s\) checked",
     extra=["--release", "deckpilot.key-effects"], **NO_DP)
case("key-effects released (0.1.1 on main): --list marks it a plugin", lambda r: None, True,
     r"(?m)^key-effects deckpilot\.key-effects 0\.1\.1 deckpilot-key-effects plugin$", extra=["--list"])
case("key-effects 0.1.0 released: --ahead no longer lists it", lambda r: None, True,
     r"^(?![\s\S]*deckpilot\.key-effects)[\s\S]*deckpilot\.git-providers 1\.14", extra=["--ahead"])
case("key-effects 0.1.0 released: a pin below 1.15 refuses it",
     lambda r: policy(lambda d: [(e.pop("held"), e.pop("hostApi")) for e in d["plugins"] if e["path"] == KEY_EFFECTS_PATH])(r),
     False, r"official/key-effects: engines\.pluginApi \^1\.15 is not satisfied", extra=["--plugin-api", "1.14"])
case("key-effects 0.1.0 released: a pin that neither names it ahead of its bundle nor has its contract",
     lambda r: None, False, r"no contract plugins/first-party/contracts/deckpilot\.key-effects/manifest\.json",
     deckpilot=lambda dp: (dp / "crates/deckpilot-plugin-bundled/src/lib.rs").write_text(""))
case("key-effects 0.1.0 released: a pin that does not bundle it", lambda r: None, False,
     r"deckpilot\.key-effects is not a plugin DeckPilot bundles", patch=unbundled("deckpilot.key-effects"))
case("key-effects 0.1.0 released: once DeckPilot bundles it, its contract is compared", lambda r: None, True,
     r"^(?![\s\S]*" + KE_FIRST + r")[\s\S]*member\(s\) checked", deckpilot=bundled_key_effects_contract)
case("key-effects 0.1.0 released: a manifest other than its contract",
     manifest(lambda m: m.update(keywords=["other"]), KEY_EFFECTS_PATH), False,
     r"official/key-effects/manifest\.json: `keywords` differs from DeckPilot's", deckpilot=bundled_key_effects_contract)
case("key-effects 0.1.0 released: keyEffects needs no privileged-policy entry", lambda r: None, True,
     r"^(?![\s\S]*does not admit it)[\s\S]*member\(s\) checked", extra=["--release", "deckpilot.key-effects"])
def ahead_of_bundle_rs(text):
    """The stand-in pin's crates/deckpilot-plugin-bundled/src/lib.rs."""
    return lambda dp: (dp / "crates/deckpilot-plugin-bundled/src/lib.rs").write_text(text)


AHEAD_OF_BUNDLE_WORKFLOWS = ('pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &["deckpilot.key-effects", '
                             '"deckpilot.workflows"];\n')
NO_KE_CONTRACT = r"no contract plugins/first-party/contracts/deckpilot\.key-effects/manifest\.json"
# Defence in depth: OFFICIAL_AHEAD_OF_BUNDLE spares only an unprivileged
# plugin the comparison. A privileged one on that list is still compared
# with its contract, and fails without it.
case("a privileged plugin named ahead of its bundle: its contract is still compared",
     manifest(lambda m: m.update(keywords=["other"]), "workflows"), False,
     r"official/workflows/manifest\.json: `keywords` differs from DeckPilot's",
     deckpilot=ahead_of_bundle_rs(AHEAD_OF_BUNDLE_WORKFLOWS))
case("a privileged plugin named ahead of its bundle: without its contract it fails", lambda r: None, False,
     r"(?s)^(?!.*official/workflows: official ahead).*no contract plugins/first-party/contracts/deckpilot\.workflows/",
     deckpilot=lambda dp: (ahead_of_bundle_rs(AHEAD_OF_BUNDLE_WORKFLOWS)(dp),
                           shutil.rmtree(dp / "plugins/first-party/contracts/deckpilot.workflows")))
case("key-effects with a privileged usage: compared, and fails without its contract",
     then(manifest(lambda m: m["permissions"].append({"kind": "resources", "justification": "x"}), KEY_EFFECTS_PATH),
          policy(lambda d: [e["permissions"].append("resources") for e in d["plugins"] if e["path"] == KEY_EFFECTS_PATH])),
     False, r"(?s)^(?!.*" + KE_FIRST + r").*" + NO_KE_CONTRACT, **NO_DP)
# OFFICIAL_AHEAD_OF_BUNDLE is read line by line in rustfmt's forms, failing
# closed (the empty list: every plugin compared, with a note): a line naming
# it is a `//` comment line or its one definition; the list's lines are ids,
# blank or `//` comment lines; no block comment marker outside `//` lines.
KE_LINE = 'pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &["deckpilot.key-effects"];\n'
STRICT_NOTE = r"cannot be read strictly"


def empty_list(name, text, why=STRICT_NOTE):
    case(name, lambda r: None, False, r"(?s)(?=.*" + NO_KE_CONTRACT + r")(?=.*" + why + r")",
         deckpilot=ahead_of_bundle_rs(text))


def read_list(name, text, *more):
    case(name, lambda r: None, True,
         r"(?s)(?=.*" + KE_FIRST + r")" + "".join(r"(?=.*official/" + m + ": official ahead)" for m in more)
         + r"(?!.*cannot be read strictly)", deckpilot=ahead_of_bundle_rs(text))


read_list("the definition on one line, as at DeckPilot 6d04fdd1, with a doc-comment mention",
          "/// ([`OFFICIAL_AHEAD_OF_BUNDLE`]).\n" + KE_LINE)
read_list("a list of two ids over lines, with a blank and a comment line",
          'pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[\n    "deckpilot.key-effects",\n\n'
          '    // Key Effects 0.1.0\n    "deckpilot.other-plugin",\n];\n')
read_list("two ids on one line", 'pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &["deckpilot.key-effects", '
          '"deckpilot.other-plugin"];\n')
read_list("literals elsewhere in the file do not matter",
          "const Q: char = '\"';\nconst R: &str = r##\"a \"# \" raw\"##;\nfn f<'a>(x: &'a str) -> &'a str { x }\n"
          + KE_LINE + "const Z: char = '\"';\n")
case("an id commented out of the list is not on it", lambda r: None, False, NO_KE_CONTRACT,
     deckpilot=ahead_of_bundle_rs('pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[\n'
                                  '    // "deckpilot.key-effects",\n];\n'))
empty_list("an id in a block comment of the list", 'pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[/* "deckpilot.key-effects" */];\n')
empty_list("a commented-out definition (block) besides the real one",
           '// pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[];\n/* pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[]; */\n'
           + KE_LINE)
empty_list("nested block comments before the definition", "/* outer /* inner */ still a comment */\n" + KE_LINE)
empty_list("nested block comments in the definition",
           'pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[/* a /* b */ */ "deckpilot.key-effects"];\n')
empty_list("an unterminated block comment", KE_LINE + "/* never closed\n")
empty_list("a same-named constant in a test module", KE_LINE + "#[cfg(test)]\nmod tests {\n    " + KE_LINE + "}\n")
empty_list("a second definition", KE_LINE + "const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[];\n")
empty_list("an unexpected token in the list",
           'pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &["deckpilot.key-effects", OTHER_IDS];\n')
empty_list("an unexpected line in the list",
           'pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[\n    "deckpilot.key-effects",\n    OTHER_IDS,\n];\n')
empty_list("an entry that is not a deckpilot.<name> id",
           'pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &["deckpilot.key-effects", "other.x"];\n')
empty_list("a list without its closing line",
           'pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[\n    "deckpilot.key-effects",\n')
empty_list("a definition not in rustfmt's form", 'pub const OFFICIAL_AHEAD_OF_BUNDLE:&[&str]=&["deckpilot.key-effects"];\n')
# The reviews' files: a valid Rust file whose literals fooled a lexer into
# returning deckpilot.docker (1a2c534: a char '"' and a raw string; efad591:
# a raw C string cr#"…"# or b'\xFF', with `pub const/**/OFFICIAL_…`).
REVIEW_1A2C534_RS = (
    "const Q: char = '\"';\n"
    "const S1: &str = \"/*\";\n"
    "pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[\"deckpilot.key-effects\"];\n"
    "const S2: &str = r#\"*/ pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[\"deckpilot.docker\"];\"#;\n"
    "const Z: char = '\"';\n")
REVIEW_EFAD591_TAIL = (
    "pub const/**/OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[\"deckpilot.key-effects\"];\n"
    "const S: &str = r#\" pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[\"deckpilot.docker\"]; \"#;\n"
    "const Z: char = '\"';\n")
empty_list("the review's file of 1a2c534 (a char '\"', a raw string)", REVIEW_1A2C534_RS)
empty_list("the review's file of efad591 (a raw C string)", 'const C1: &core::ffi::CStr = cr#"q"q"#;\n' + REVIEW_EFAD591_TAIL)
empty_list("the review's file of efad591 (b'\\xFF')", "const T: (u8, char) = (b'\\xFF','\"');\n" + REVIEW_EFAD591_TAIL)
# The review of f574c40: a definition outside lib.rs, brought in by a glob
# re-export beside a compiled-out fake, or by include! beside a fake in a
# raw string.
empty_list("the review's file of f574c40 (glob re-export, #[cfg(any())] fake)",
           "mod ahead;\npub use ahead::*;\n\n#[cfg(any())]\n"
           'pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &["deckpilot.docker"];\n', "glob use")
empty_list("the review's file of f574c40 (include! and a fake in a raw string)",
           'include!("ahead.rs");\n\npub const FAKE: &str = r#"\npub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[\n'
           '    "deckpilot.docker",\n];\n"#;\n', r"names include")
empty_list("an attribute on the definition, above its doc comment",
           "#[cfg(not(test))]\n/// The ids.\n\n" + KE_LINE, "has an attribute")
empty_list("a glob use inside braces", "use crate::ids::{self, *};\n" + KE_LINE, "glob use")
empty_list("include ! (…) with spaces", 'include ! ("x");\n' + KE_LINE, r"names include")
empty_list("include!{…} with braces", 'include!{"x"}\n' + KE_LINE, r"names include")
empty_list("include used under another name", 'use core::include as inc;\ninc!("x");\n' + KE_LINE, r"names include")
empty_list("an inline module", "mod ahead {\n    pub const X: u8 = 1;\n}\n" + KE_LINE, r"inline mod")
empty_list("an inline module opened on the next line", "pub(crate) mod r#ahead\n{\n}\n" + KE_LINE, r"inline mod")
empty_list("the line above the definition does not end an item",
           "const IDS: &[&str] = &[\n    \"x\",\n\n" + KE_LINE, r"does not end in ; or \}")
read_list("the definition after a block, an item and at the top of the file",
          "fn f() {\n}\n\n/// The ids.\n" + KE_LINE)
read_list("the definition first in the file", KE_LINE + "mod tests;\n")
read_list("include_bytes!, include_str! and a non-glob use are fine",
          'use std::collections::BTreeMap;\nconst B: &[u8] = include_bytes!("pins.json");\n'
          'const S: &str = include_str!("x.txt");\n#[derive(Debug)]\nstruct X;\n\n/// The ids.\n' + KE_LINE)
empty_list("a definition only inside a raw string",
           'const S: &str = r##"pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &["deckpilot.key-effects"];"##;\n')
case("key-effects 0.1.0 released: a privileged kind still needs its entry",
     then(manifest(lambda m: m["permissions"].append({"kind": "resources", "justification": "x"}), KEY_EFFECTS_PATH),
          policy(lambda d: [e["permissions"].append("resources") for e in d["plugins"] if e["path"] == KEY_EFFECTS_PATH])),
     False, r"official/key-effects: .*does not admit it")


# deckpilot.scripts 0.1.0 (the committed state): released. The pin
# (DeckPilot ca33f86f, plugin API 1.14) bundles it (BUNDLED_PLUGIN_IDS) and
# keeps the files its privileged policy reviewed
# (publisher/reviewed/deckpilot.scripts-0.1.0/, #576) with its reviewed C
# code (vendored-c.json); there is no contract until DeckPilot's
# bundled.json carries the release. The source is those files exactly and
# its entry exactly. The committed source is now 0.1.1, the dependency-only
# rebuild of 0.1.0 (the same files but `version`), which the pin reviews with
# its own entry and files (publisher/reviewed/deckpilot.scripts-0.1.1/); the
# cases below run on the committed version (SCRIPTS_VERSION).
def scripts(fn):
    return manifest(fn, SCRIPTS)


case("scripts 0.1.0 released: compared with the files DeckPilot reviewed for it", lambda r: None, True,
     r"(?s)^(?!.*official/scripts: held).*member\(s\) checked", extra=["--release", "deckpilot.scripts"], **NO_DP)
case("scripts 0.1.0 released: --list marks it a plugin", lambda r: None, True,
     rf"(?m)^scripts deckpilot\.scripts {re.escape(SCRIPTS_VERSION)} deckpilot-scripts plugin$", extra=["--list"])
case("scripts 0.1.0 released: --ahead no longer lists it", lambda r: None, True,
     r"^(?![\s\S]*deckpilot\.scripts)[\s\S]*deckpilot\.git-providers 1\.14", extra=["--ahead"])
case("scripts 0.1.0 released: a pin below 1.14 refuses it", lambda r: None, False,
     r"official/scripts: engines\.pluginApi \^1\.14 is not satisfied", extra=["--plugin-api", "1.13"])
case("scripts 0.1.0 released: held again at a pin that has 1.14 and bundles it", rehold_scripts, False,
     r"official/scripts: the pinned DeckPilot's plugin API 1\.14 has 1\.14 and it bundles the plugin; remove `hostApi`",
     extra=["--plugin-api", "1.14"])
case("scripts 0.1.0 held again: --release refuses it", rehold_scripts, False, "not a released official plugin",
     extra=[*P13, "--release", "deckpilot.scripts"])
case("scripts 0.1.0 released: a locale text other than the reviewed one",
     lambda r: edit_json(r / SCRIPTS / "locales/pl.json", lambda d: d.update(extra="x")), False,
     r"official/scripts/locales/pl\.json differs from DeckPilot's", **NO_DP)
case("scripts 0.1.0 released: other asset bytes",
     lambda r: (r / SCRIPTS / "assets/icon-128.png").write_bytes((r / SCRIPTS / "assets/icon-128.png").read_bytes() + b"x"),
     False, r"official/scripts/assets/icon-128\.png differs", **NO_DP)
case("scripts 0.1.0 released: another LICENSE",
     lambda r: (r / SCRIPTS / "LICENSE").write_text((r / SCRIPTS / "LICENSE").read_text() + " "), False,
     r"official/scripts/LICENSE differs", **NO_DP)
case("scripts 0.1.0 released: a manifest other than the reviewed one",
     then(scripts(lambda m: m["runtime"].update(hostCalls=8192)), reviewed_sources_again), False,
     rf"(?s)(?=.*official/scripts/manifest\.json: `runtime` differs from DeckPilot's deckpilot\.scripts-{re.escape(SCRIPTS_VERSION)})"
     r"(?=.*runtime\.hostCalls .*differs from the reviewed value)", **NO_DP)
case("scripts 0.1.0 released: its reviewed sources apply",
     lambda r: (r / SCRIPTS / "src/lib.rs").write_text((r / SCRIPTS / "src/lib.rs").read_text() + "\n"), False,
     r"official/scripts/src/lib\.rs differs from its reviewed bytes")
case("scripts 0.1.0 released: without its policy entry it is refused",
     then(lambda r: edit_json(r / "privileged-policy.json", lambda d: d.update(
         plugins=[p for p in d["plugins"] if p["id"] != "deckpilot.scripts"])), reviewed_sources_again), False,
     r"the review does not cover deckpilot\.scripts", extra=["--release", "deckpilot.scripts"])
case("scripts 0.1.0 released: its review pending, it is refused",
     lambda r: edit_json(r / "privileged-policy.json", lambda d: d["review"].update(outcome="pending")), False,
     "no approved security review", extra=["--release", "deckpilot.scripts"])
case("scripts 0.1.0 released: a pin that does not bundle it refuses it", lambda r: None, False,
     r"deckpilot\.scripts is not a plugin DeckPilot bundles", extra=["--release", "deckpilot.scripts"],
     patch=lambda text: text.replace('"deckpilot.projects", "deckpilot.scripts", ', '"deckpilot.projects", ', 1))
case("scripts 0.1.0 released: without reviewed files or contract at the pin it fails, never skipped", lambda r: None, False,
     r"has no contract plugins/first-party/contracts/deckpilot\.scripts",
     deckpilot=lambda dp: shutil.rmtree(dp / SCRIPTS_REVIEWED))
case("scripts 0.1.0 released: the reviewed files of its version come before a contract",
     lambda r: None, False, r"official/scripts/locales/en\.json differs from DeckPilot's",
     deckpilot=lambda dp: (shutil.copytree(dp / SCRIPTS_REVIEWED, dp / "plugins/first-party/contracts/deckpilot.scripts"),
                           edit_json(dp / SCRIPTS_REVIEWED / "locales/en.json", lambda d: d.update(extra="x"))))
case("scripts 0.1.0 released: the record may come with its contract", lambda r: None, True, r"member\(s\) checked",
     extra=["--release", "deckpilot.scripts"],
     deckpilot=lambda dp: shutil.move(dp / SCRIPTS_REVIEWED, dp / "plugins/first-party/contracts/deckpilot.scripts"))
case("scripts 0.1.0 released: its contract without the record is refused", lambda r: None, False,
     rf"keeps no vendored-c\.json for deckpilot\.scripts {re.escape(SCRIPTS_VERSION)}",
     deckpilot=lambda dp: ((dp / SCRIPTS_REVIEWED / "vendored-c.json").unlink(),
                           shutil.move(dp / SCRIPTS_REVIEWED, dp / "plugins/first-party/contracts/deckpilot.scripts")))


def vendored(edit=None):
    def make(dp):
        (dp / SCRIPTS_REVIEWED / "vendored-c.json").write_text(VENDORED)
        if edit:
            edit_json(dp / SCRIPTS_REVIEWED / "vendored-c.json", edit)
    return make


case("scripts 0.1.0: Cargo.lock locks exactly the reviewed C code", lambda r: None, True,
     r"member\(s\) checked", deckpilot=vendored())
case("scripts 0.1.0: another rquickjs-sys checksum",
     lambda r: None, False, r"official/scripts: official/Cargo\.lock locks rquickjs-sys as .* the reviewed C code",
     deckpilot=vendored(lambda d: d["rquickjs"]["crates"].update({"rquickjs-sys": "0" * 64})))
case("scripts 0.1.0: another rquickjs version",
     lambda r: None, False, r"locks rquickjs .* exactly rquickjs 0\.16\.0",
     deckpilot=vendored(lambda d: d["rquickjs"].update(version="0.16.0")))
case("scripts 0.1.0: a reviewed crate missing from the lock",
     lambda r: None, False, r"locks rquickjs-extra as \[\]",
     deckpilot=vendored(lambda d: d["rquickjs"]["crates"].update({"rquickjs-extra": "1" * 64})))
case("scripts 0.1.0: reviewed without a vendored-c.json is refused", lambda r: None, False,
     rf"official/scripts: the pinned DeckPilot keeps no vendored-c\.json for deckpilot\.scripts {re.escape(SCRIPTS_VERSION)}",
     deckpilot=lambda dp: (dp / SCRIPTS_REVIEWED / "vendored-c.json").unlink())
LOCK_SYS = re.search(r'(?ms)^\[\[package\]\]\nname = "rquickjs-sys"\n.*?(?=^\[\[package\]\]|\Z)',
                     (ROOT / "official/Cargo.lock").read_text()).group(0)
case("scripts 0.1.0: rquickjs-sys from a git source",
     replace("Cargo.lock", LOCK_SYS, LOCK_SYS.replace("registry+https://github.com/rust-lang/crates.io-index",
                                                       "git+https://example.com/rquickjs#0")), False,
     r"locks rquickjs-sys as .* the reviewed C code", **NO_DP)
case("scripts 0.1.0: a second rquickjs-sys in the lock",
     append("Cargo.lock", "\n" + LOCK_SYS.replace('version = "0.15.0"', 'version = "0.15.1"')), False,
     r"locks rquickjs-sys as \[\('0\.15\.0', .*\('0\.15\.1'", **NO_DP)
case("scripts 0.1.0: a second rquickjs-sys written with single quotes",
     append("Cargo.lock", "\n[[package]]\nname = 'rquickjs-sys'\nversion = '0.15.1'\n"
            "source = 'registry+https://github.com/rust-lang/crates.io-index'\nchecksum = '" + "2" * 64 + "'\n"), False,
     r"locks rquickjs-sys as \[\('0\.15\.0', .*\('0\.15\.1'", **NO_DP)
case("scripts 0.1.0: a lock that is not TOML", append("Cargo.lock", "\n[[package\n"), False,
     r"Cargo\.lock cannot be read as TOML", **NO_DP)
case("scripts 0.1.0: a record without crates", lambda r: None, False, r"vendored-c\.json at the pin names no crates",
     deckpilot=vendored(lambda d: d.update(rquickjs={})))
# Held ahead again (as at the pin of DeckPilot 0.19.1, plugin API 1.13): the
# reviewed files of its exact version are compared, another version is not.
case("scripts held again at 1.13: compared with the files DeckPilot reviewed for it", rehold_scripts, True,
     rf"(?s)(?=.*held: deckpilot\.scripts {re.escape(SCRIPTS_VERSION)}: )(?!.*official/scripts: held ahead of the pin \(plugin API 1\.14\); "
     r"the pinned DeckPilot has no contract).*member\(s\) checked", extra=P13, **NO_DP)
case("scripts held again at 1.13: a locale text other than the reviewed one",
     then(rehold_scripts, lambda r: edit_json(r / SCRIPTS / "locales/pl.json", lambda d: d.update(extra="x"))), False,
     r"official/scripts/locales/pl\.json differs from DeckPilot's", extra=P13, **NO_DP)
case("scripts held again at 1.13: bundled, without reviewed files or contract it fails, never skipped", rehold_scripts,
     False, r"official/scripts: the pinned DeckPilot has no contract plugins/first-party/contracts/deckpilot\.scripts",
     extra=P13, deckpilot=lambda dp: shutil.rmtree(dp / SCRIPTS_REVIEWED))
case("scripts held again at 1.13: not bundled, without reviewed files it is noted", rehold_scripts, True,
     r"(?s)(?=.*official/scripts: held ahead of the pin \(plugin API 1\.14\); the pinned DeckPilot has no contract)"
     r"(?=.*member\(s\) checked)", extra=P13, deckpilot=lambda dp: shutil.rmtree(dp / SCRIPTS_REVIEWED),
     patch=lambda text: text.replace('"deckpilot.projects", "deckpilot.scripts", ', '"deckpilot.projects", ', 1))
case("scripts: another version needs its own reviewed sources",
     then(scripts(lambda m: m.update(version=SCRIPTS_NEXT)),
          replace(f"{SCRIPTS}/Cargo.toml", f'version = "{SCRIPTS_VERSION}"', f'version = "{SCRIPTS_NEXT}"')),
     False, rf"official/scripts: version '{re.escape(SCRIPTS_NEXT)}', but official/reviewed-sources\.json reviewed "
     rf"'{re.escape(SCRIPTS_VERSION)}'", **NO_DP)
case("scripts held again at 1.13: a later version is compared with its reviewed files as its base",
     then(rehold_scripts, scripts(lambda m: m.update(version=SCRIPTS_NEXT)),
          replace(f"{SCRIPTS}/Cargo.toml", f'version = "{SCRIPTS_VERSION}"', f'version = "{SCRIPTS_NEXT}"'),
          lambda r: edit_json(r / SCRIPTS / "locales/pl.json", lambda d: d.update(extra="x")), reviewed_sources_again),
     False, r"official/scripts/locales/pl\.json: `extra` is added, but no addition names it", extra=P13, **NO_DP)
for what, fn, reason in [
    ("process off", lambda m: m["permissions"][0].update(process=False), "permissions differ"),
    ("shell off", lambda m: m["permissions"][0].update(shell=False), "permissions differ"),
    ("an extra permission", lambda m: m["permissions"].append({"kind": "openUrl", "hosts": ["example.com"], "justification": "x"}),
     "permissions differ"),
    ("hostCalls 8192", lambda m: m["runtime"].update(hostCalls=8192), r"runtime\.hostCalls .*differs from the reviewed value"),
    ("continuousMs 3000", lambda m: m["runtime"]["limits"].update(continuousMs=3000),
     r"runtime\.limits .*differs from the reviewed value"),
    ("a second script parameter", lambda m: m["contributes"]["actions"][0]["parameters"].append(
        dict(m["contributes"]["actions"][0]["parameters"][0], key="second")), r"parameters\[\d+\]\.kind \(a `script` parameter\) is not reviewed"),
    ("no scripts view", lambda m: m["contributes"]["views"][0].update(kind="actions"), r"contributes\.views\[0\]\.kind is reviewed but not declared"),
]:
    _sm = json.loads((ROOT / "official" / SCRIPTS / "manifest.json").read_text())
    fn(_sm)
    _why = _rules.reviewed_reasons(json.loads((ROOT / "official/privileged-policy.json").read_text()), _sm)
    if any(re.search(reason, w) for w in _why):
        passed += 1
        print(f"ok   the scripts 0.1.0 entry refuses {what}")
    else:
        failed += 1
        print(f"FAIL the scripts 0.1.0 entry with {what}: {_why}")
# The entry is exactly the reviewed manifest: its permissions and the six
# privileged usages privileged_usages finds (the mirror of privileged.rs).
_sm = json.loads((ROOT / "official" / SCRIPTS / "manifest.json").read_text())
_se = [p for p in json.loads((ROOT / "official/privileged-policy.json").read_text())["plugins"]
       if p["id"] == "deckpilot.scripts"]
# Two entries: the bundled 0.1.0 and its dependency-only rebuild 0.1.1 (the
# source), the same permissions and constructs.
if ([p["version"] for p in _se] == ["0.1.0", "0.1.1"] and _se[1]["version"] == _sm["version"]
        and _se[0]["permissions"] == _se[1]["permissions"] and _se[0]["constructs"] == _se[1]["constructs"]
        and [(c["path"], c["what"]) for c in _se[1]["constructs"]] == _rules.privileged_usages(_sm)
        and _rules.reviewed_reasons(json.loads((ROOT / "official/privileged-policy.json").read_text()), _sm) == []):
    passed += 1
    print("ok   the policy's deckpilot.scripts 0.1.0 and 0.1.1 entries are exactly the source's six privileged usages")
else:
    failed += 1
    print(f"FAIL the policy's scripts entry {_se} against {_rules.privileged_usages(_sm)}")

# official.sh's ahead_refused itself, its functions taken from the script and
# run with a stub packager that accepts (writing the package) or refuses.
def ahead_refused(manifest_edit=None, accepts=True, gate_open=True):
    text = (ROOT / "tools/official.sh").read_text()
    functions = "".join(re.search(rf"(?ms)^{name}\(\) {{\n.*?^}}\n", text).group(0)
                        for name in ("ahead_refused",))
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "tools").mkdir()
        checker = CHECK.read_text()
        if not gate_open:
            assert checker.count(GATE_LINE_TRUE) == 1
            checker = checker.replace(GATE_LINE_TRUE, "PRIVILEGED_GATE_OPEN = False\n")
        (tmp / "tools/check-official.py").write_text(checker)
        (tmp / "tools/check-wasm-imports.py").write_text("")
        off = tmp / "official"
        shutil.copytree(ROOT / "official" / SCRIPTS, off / SCRIPTS, ignore=shutil.ignore_patterns("target"))
        shutil.copy(ROOT / "official/privileged-policy.json", off / "privileged-policy.json")
        if manifest_edit:
            edit_json(off / SCRIPTS / "manifest.json", manifest_edit)
        (tmp / "module.wasm").write_bytes(b"\0asm")
        cli = tmp / "cli"
        cli.write_text("#!/usr/bin/env bash\nwhile [ $# -gt 0 ]; do [ \"$1\" = --out ] && out=$2; shift; done\n"
                       + ('printf x >"$out"\nexit 0\n' if accepts else "echo refused >&2\nexit 1\n"))
        cli.chmod(0o755)
        script = ("set -euo pipefail\nnote() { echo \"==> $*\" >&2; }\ndie() { echo \"error: $*\" >&2; exit 1; }\n"
                  "size() { wc -c <\"$1\" | tr -d ' '; }\nMAX_MODULE=4194304\n"
                  f"REPO_ROOT={tmp}\nOFF={off}\nCLI={cli}\n" + functions
                  + f'ahead_refused "{off / SCRIPTS}" "{tmp / "module.wasm"}" "{tmp / "x.dpplugin"}" deckpilot.scripts\n'
                  + f'[ ! -e "{tmp / "x.dpplugin"}" ] || {{ echo "error: the package is left behind" >&2; exit 1; }}\n')
        p = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr


GATE_LINE_TRUE = "PRIVILEGED_GATE_OPEN = True\n"
for what, kwargs, want_ok, message in [
    # No exception since Scripts is released: even exactly a reviewed entry fails.
    ("accepted, even exactly as reviewed: fails", {}, False, r"the pinned package --first-party accepted it: the pin reached its plugin API"),
    ("accepted, not as reviewed: fails", dict(manifest_edit=lambda m: m["runtime"].update(hostCalls=8192)), False,
     r"the pinned package --first-party accepted it"),
    ("refused: as required", dict(accepts=False), True, r"package --first-party refused, as required"),
]:
    rc, out = ahead_refused(**kwargs)
    if (rc == 0) == want_ok and re.search(message, out):
        passed += 1
        print(f"ok   official.sh ahead_refused: {what}")
    else:
        failed += 1
        print(f"FAIL official.sh ahead_refused: {what}: exit {rc}: {out.strip()}")


# The reviewed code of the privileged plugins (official/reviewed-sources.json).
case("reviewed sources: unchanged", lambda r: None, True, r"member\(s\) checked")
case("reviewed sources: a new module (mod evil; src/evil.rs)",
     lambda r: (append("git/src/lib.rs", "\nmod evil;\n")(r), write("git/src/evil.rs", "pub fn x() {}\n")(r)), False,
     r"official/git/src/evil.rs is not reviewed code")
case("reviewed sources: a file in a subdirectory of src/",
     lambda r: ((r / "docker/src/a").mkdir(), (r / "docker/src/a/b.rs").write_text("\n")), False,
     r"official/docker/src/a/b.rs is not reviewed code")
case("reviewed sources: a build script", write("workspace/build.rs", "fn main() {}\n"), False,
     r"official/workspace/build.rs is not reviewed code")
case("reviewed sources: one byte of a source", append("projects/src/lib.rs", " "), False,
     r"official/projects/src/lib.rs differs from its reviewed bytes")
case("reviewed sources: Cargo.toml", append("workflows/Cargo.toml", "\n"), False,
     r"official/workflows/Cargo.toml differs from its reviewed bytes")
case("reviewed sources: a removed source", lambda r: (r / "git/src/porcelain.rs").unlink(), False,
     r"official/git/src/porcelain.rs is reviewed .* but missing")
case("reviewed sources: a privileged plugin not covered",
     lambda r: edit_json(r / "reviewed-sources.json", lambda d: d.update(plugins=[p for p in d["plugins"] if p["id"] != "deckpilot.docker"])),
     False, r"does not cover deckpilot.docker")
case("reviewed sources: another version", lambda r: edit_json(r / "reviewed-sources.json",
     lambda d: d["plugins"][0].update(version="0.1.0")), False, r"version '0.1.2', but .* reviewed '0.1.0'")
case("reviewed sources: the file missing", lambda r: (r / "reviewed-sources.json").unlink(), False, r"reviewed-sources.json")
# The same check alone (the hygiene job: stdlib only).
def run_alone(change):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "official"
        shutil.copytree(ROOT / "official", root, ignore=shutil.ignore_patterns("target"))
        change(root)
        p = subprocess.run([sys.executable, "-I", str(CHECK), "--root", str(root), "--reviewed-sources"],
                           capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr
for name, change, want_ok, message in [
    ("alone: unchanged", lambda r: None, True, r"reviewed code of 6 privileged plugin\(s\) is unchanged .*: deckpilot\.docker, deckpilot\.git, deckpilot\.projects, deckpilot\.scripts, deckpilot\.workflows, deckpilot\.workspace$"),
    ("alone: scripts dropped from the frozen sources", lambda r: edit_json(r / "reviewed-sources.json",
        lambda d: d.update(plugins=[p for p in d["plugins"] if p["id"] != "deckpilot.scripts"])), False,
     r"reviewed-sources.json does not cover deckpilot.scripts"),
    ("alone: a new module", write("git/src/evil.rs", "\n"), False, r"git/src/evil.rs is not reviewed code"),
    # The review's case: docker dropped from both files, then its code changed.
    ("alone: a plugin dropped from the policy and the frozen sources", lambda r: (
        edit_json(r / "privileged-policy.json", lambda d: d.update(plugins=[p for p in d["plugins"] if p["id"] != "deckpilot.docker"])),
        edit_json(r / "reviewed-sources.json", lambda d: d.update(plugins=[p for p in d["plugins"] if p["id"] != "deckpilot.docker"])),
        append("docker/src/lib.rs", "\n// changed\n")(r)), False,
     r"privileged-policy.json does not cover deckpilot.docker.*\n.*reviewed-sources.json does not cover deckpilot.docker"),
    ("alone: a plugin dropped from the frozen sources only", lambda r: edit_json(r / "reviewed-sources.json",
        lambda d: d.update(plugins=[p for p in d["plugins"] if p["id"] != "deckpilot.git"])), False,
     r"reviewed-sources.json does not cover deckpilot.git"),
]:
    rc, out = run_alone(change)
    if (rc == 0) == want_ok and re.search(message, out):
        passed += 1
        print(f"ok   reviewed sources {name}")
    else:
        failed += 1
        print(f"FAIL reviewed sources {name}: exit {rc}: {out.strip()}")
# A released plugin: not privileged and not held (a plugin held ahead of
# the pin, such as deckpilot.git-providers, may come first in the list).
RELEASED = next(e["path"] for e in POLICY["plugins"]
                if e["path"] not in PRIVILEGED and e.get("held") is None)
case("a privileged kind on a plugin that is not held", lambda r: (
     policy(lambda d: next(e for e in d["plugins"] if e["path"] == RELEASED)["permissions"].append("hostViews"))(r),
     manifest(lambda m: m["permissions"].append({"kind": "hostViews", "justification": "x"}), RELEASED)(r)),
     False, "gate is closed|does not admit it")
case("versions differ", replace(f"{FIXTURE}/Cargo.toml", 'version = "0.1.0"', 'version = "0.1.1"'), False, "differs from manifest.json")

# The reviewed privileged policy (official/privileged-policy.json, a copy of
# DeckPilot's). The gate is open in this repository and the committed policy
# records the approved review; the case_open cases run a copy of
# check-official.py on a tree whose policy records the test's approved
# review, with the privileged plugins not in `release` held again.
GATE_LINE = "PRIVILEGED_GATE_OPEN = True\n"
REVIEW = {"reviewer": "throwaway test reviewer", "date": "2026-11-21", "outcome": "approved",
          "record": "tools/tests/test_check_official.py"}


def run_open(root, *extra):
    script = Path(root).parent / "check-official-open.py"
    text = CHECK.read_text()
    assert text.count(GATE_LINE) == 1
    script.write_text(text)
    args = [sys.executable, "-I", str(script), "--root", str(root), "--commit", COMMIT,
            "--app-version", ENV["DECKPILOT_VERSION"], "--plugin-api", ENV["DECKPILOT_PLUGIN_API"], *extra]
    p = subprocess.run(args, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def case_open(name, change, want_ok, message="", extra=(), release=PRIVILEGED, deckpilot=None):
    """With the gate open: `release` are the privileged plugins not held;
    the others are held again."""
    global passed, failed
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "official"
        shutil.copytree(ROOT / "official", root, ignore=shutil.ignore_patterns("target"))
        edit_json(root / "privileged-policy.json", lambda d: d.update(review=dict(REVIEW)))
        # A plugin held ahead of the pin (deckpilot.projects) stays held:
        # projects_released makes it the released 0.1.1 again.
        edit_json(root / "plugins.json",
                  lambda d: [e.pop("held", None) if e["path"] in release else e.update(held=HELD_REASON)
                             for e in d["plugins"] if e["path"] in PRIVILEGED and "hostApi" not in e])
        if deckpilot is not None:
            dp = Path(tmp) / "deckpilot"
            deckpilot(root, dp)
            extra = (*extra, "--deckpilot", str(dp))
        change(root)
        rc, out = run_open(root, *extra)
    ok = (rc == 0) == want_ok and re.search(message, out)
    if ok:
        passed += 1
        print(f"ok   {name}")
    else:
        failed += 1
        print(f"FAIL {name}: exit {rc}: {out.strip()}")


def privileged_policy(fn):
    return lambda root: edit_json(root / "privileged-policy.json", fn)


def reviewed_plugin(pid, fn):
    """Edits the policy entry of `pid` at the copy's source version (each
    version has its own entry), else its first entry."""
    def change(root):
        path = next((e["path"] for e in json.loads((root / "plugins.json").read_text())["plugins"] if e["id"] == pid), None)
        version = json.loads((root / path / "manifest.json").read_text())["version"] if path else None
        privileged_policy(lambda d: fn(next((p for p in d["plugins"] if p["id"] == pid and p["version"] == version),
                                            next(p for p in d["plugins"] if p["id"] == pid))))(root)
    return change


def projects_released(root, version=None):
    """The copy's deckpilot.projects is a released version again, not held:
    the bundled 0.1.1 by default, or 0.2.0 (its manifest without the
    additions of later plugin API levels, its reviewed sources recorded for
    those bytes), so the open gate's rules apply to it exactly as to the
    other reviewed plugins."""
    policy(lambda d: [(e.pop("held", None), e.pop("hostApi", None)) for e in d["plugins"] if e["path"] == PROJECTS])(root)
    projects_as(root, version or PROJECTS_RELEASED_VERSION)


case("the gate is open, the five reviewed plugins released", lambda r: None, True, r"member")
gate = subprocess.run([sys.executable, "-I", str(CHECK), "--gate"], capture_output=True, text=True)
if gate.stdout.strip() == "open" and gate.returncode == 0:
    passed += 1
    print("ok   --gate prints open")
else:
    failed += 1
    print(f"FAIL --gate: {gate.stdout!r} {gate.returncode}")
case("the committed policy records the approved review",
     lambda r: None if json.loads((r / "privileged-policy.json").read_text())["review"]["outcome"] == "approved" else 1 / 0,
     True, "member")
case("an invalid policy: threshold 1", privileged_policy(lambda d: d.update(minThreshold=1)), False, "minThreshold")
case("an invalid policy: another plugin", reviewed_plugin("deckpilot.workflows", lambda p: p.update(id="deckpilot.github")),
     False, "not one of DeckPilot's privileged plugins")
case("an invalid policy: process execution for workflows",
     reviewed_plugin("deckpilot.workflows", lambda p: p["permissions"].append({"kind": "tools", "tools": [{"executable": "git"}]})),
     False, "may not run")
case("an invalid policy: docker for git",
     reviewed_plugin("deckpilot.git", lambda p: p["permissions"][0]["tools"][0].update(executable="docker")), False, "may not run")
case("an invalid policy: a pending review without a reviewer",
     privileged_policy(lambda d: d.update(review={**REVIEW, "reviewer": " ", "outcome": "pending"})), False, "reviewer")
case("an invalid policy: a construct without its value",
     reviewed_plugin("deckpilot.projects", lambda p: next(c for c in p["constructs"] if "value" in c).pop("value")),
     False, "value is missing")


def deckpilot_with_policy(edit=None):
    def make(root, dp):
        target = dp / "crates/deckpilot-plugin-registry/publisher/privileged-policy.json"
        target.parent.mkdir(parents=True)
        shutil.copy(root / "privileged-policy.json", target)
        if edit:
            edit(target)
        for name in [FIXTURE]:
            shutil.copytree(ROOT / "official" / name, dp / "plugins/first-party" / name)
        contracts_of(root, dp)
    return make


def other_bytes(path):
    path.write_text(path.read_text() + "\n")


# The accepted case: all five released with the gate open, exactly as reviewed.
case_open("open: the five reviewed plugins pass, exactly as reviewed", lambda r: None, True, r"member\(s\) checked")
case_open("open: held plugins stay valid", lambda r: None, True, r"held: deckpilot.git", release=["workflows"])
case_open("open: --release accepts a reviewed, no longer held plugin", lambda r: None, True, r"member",
          extra=["--release", "deckpilot.git"])
case_open("open: the copy equals DeckPilot's", lambda r: None, True, "member", deckpilot=deckpilot_with_policy())
case_open("open: a copy that differs from DeckPilot's", lambda r: None, False, "not byte-identical",
          deckpilot=deckpilot_with_policy(other_bytes))
case_open("open: a pinned DeckPilot without the policy", lambda r: None, False, "the gate cannot be open",
          deckpilot=lambda root, dp: shutil.copytree(ROOT / "official" / FIXTURE, dp / "plugins/first-party" / FIXTURE))
# Every refusal.
case_open("open: no review recorded", privileged_policy(lambda d: d.update(review=None)), False, "no approved security review")
case_open("open: a pending review", privileged_policy(lambda d: d["review"].update(outcome="pending")), False,
          "no approved security review")
case_open("open: a new construct", manifest(lambda m: m["contributes"].update(statusItems=["activeProject"]), "workflows"),
          False, r"contributes.statusItems \(`statusItems`\) is not reviewed")
case_open("open: a broader process permission",
          manifest(lambda m: m["permissions"][0]["tools"][0]["subcommands"].append({"name": "fetch"}), "git"),
          False, "permissions differ")
case_open("open: an extra executable",
          manifest(lambda m: m["permissions"][0]["tools"].append({"executable": "docker", "subcommands": [{"name": "ps"}]}), "git"),
          False, r"process execution|permissions differ")
case_open("open: a broader resources permission",
          lambda r: (projects_released(r), manifest(lambda m: m["permissions"][1].update(open=True), "projects")(r)),
          False, "permissions differ")
case_open("open: a broader resource parameter",
          manifest(lambda m: m["contributes"]["actions"][0]["parameters"][0]["kind"].update(kinds=["directory", "file"]), "git"),
          False, "differs from the reviewed value")
case_open("open: another version",
          lambda r: (manifest(lambda m: m.update(version="0.1.3"), "workspace")(r),
                     replace("workspace/Cargo.toml", 'version = "0.1.2"', 'version = "0.1.3"')(r)),
          False, r"covers deckpilot.workspace 0\.1\.1, 0\.1\.2 only")
case_open("open: a plugin the review does not cover",
          privileged_policy(lambda d: d.update(plugins=[p for p in d["plugins"] if p["id"] != "deckpilot.docker"])),
          False, "does not cover deckpilot.docker")
case_open("open: a reviewed construct no longer declared",
          reviewed_plugin("deckpilot.workflows", lambda p: p["constructs"].append(
              {"path": "contributes.statusItems", "what": "`statusItems`", "value": []})),
          False, "reviewed but not declared")

case_open("open: projects as the released 0.1.1 passes, exactly as reviewed", projects_released, True,
          r"member\(s\) checked", extra=["--release", "deckpilot.projects"])
case_open("open: projects 0.2.0 passes, exactly as its own entry reviews it",
          lambda r: projects_released(r, PROJECTS_PREVIOUS_VERSION), True,
          r"member\(s\) checked", extra=["--release", "deckpilot.projects"])
case_open("open: projects 0.2.0 under the 0.1.1 entry's constructs is refused",
          lambda r: (projects_released(r, PROJECTS_PREVIOUS_VERSION), edit_json(r / "privileged-policy.json", lambda d: d.update(
              plugins=[p for p in d["plugins"] if not (p["id"] == "deckpilot.projects" and p["version"] == "0.2.0")]))),
          False, r"covers deckpilot.projects 0\.1\.1, 0\.3\.0, 0\.3\.1 only, not 0\.2\.0", extra=["--release", "deckpilot.projects"])
case_open("open: one version listed twice is refused",
          lambda r: edit_json(r / "privileged-policy.json", lambda d: d["plugins"].append(dict(d["plugins"][0]))),
          False, r"deckpilot\.docker 0\.1\.1 is listed twice", extra=["--release", "deckpilot.docker"])


# N1: the record is compared type-strictly (JSON true is not 1), and a JSON
# object naming a key twice is refused.
def projects_changes_context_value(value):
    def fn(p):
        c = next(c for c in p["constructs"] if c["path"].endswith("node.changesContext"))
        c["value"] = value
    return lambda root: (projects_released(root), reviewed_plugin("deckpilot.projects", fn)(root))


case_open("open: a reviewed value of another JSON type (1 for true)", projects_changes_context_value(1), False,
          "differs from the reviewed value")
case_open("open: a reviewed value of another JSON type (1 for true in a reviewed permission)",
          reviewed_plugin("deckpilot.git", lambda p: p["permissions"][0]["tools"][0].update(network=1)), False,
          "permissions differ")
case_open("open: a manifest permission of another JSON type",
          manifest(lambda m: m["permissions"][1].update(paths=1), "git"), False, "permissions differ")


def duplicate_key(rel, key):
    def change(root):
        p = root / rel
        text = p.read_text()
        assert text.count("{") > 0
        p.write_text(text.replace("{", "{" + json.dumps(key) + ": 2, ", 1))
    return change


case("a duplicate key in the privileged policy", duplicate_key("privileged-policy.json", "privilegedPolicyVersion"),
     False, "duplicate key")
case("a duplicate key in plugins.json", duplicate_key("plugins.json", "officialVersion"), False, "duplicate key")
case("a duplicate key in a manifest", duplicate_key(f"{FIXTURE}/manifest.json", "id"), False, "duplicate key")


# N2: `official.sh check` with the gate open and no pinned DeckPilot
# checkout fails; with it closed it notes the missing checkout and passes.
def official_check(open_gate):
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        shutil.copytree(ROOT / "tools", repo / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "official", repo / "official", ignore=shutil.ignore_patterns("target"))
        if open_gate:
            script = repo / "tools/check-official.py"
            text = script.read_text()
            script.write_text(text.replace("PRIVILEGED_GATE_OPEN = False\n", "PRIVILEGED_GATE_OPEN = True\n")
                              .replace("PRIVILEGED_GATE_OPEN = True\n", "PRIVILEGED_GATE_OPEN = True\n"))
        env = {**os.environ, "DECKPILOT_PLUGINS_WORK": str(Path(tmp) / "work")}
        p = subprocess.run(["bash", str(repo / "tools/official.sh"), "check"], capture_output=True, text=True, env=env)
        return p.returncode, p.stdout + p.stderr


for open_gate, want_ok, message in [(True, False, "gate is open, but there is no pinned DeckPilot checkout"),
                                    (False, True, "no pinned DeckPilot checkout")]:
    rc, out = official_check(open_gate)
    if (rc == 0) == want_ok and message in out:
        passed += 1
        print(f"ok   official.sh check without a DeckPilot checkout, gate {'open' if open_gate else 'closed'}")
    elif not open_gate and "PRIVILEGED_GATE_OPEN = True" in CHECK.read_text():
        passed += 1
        print("ok   official.sh check, gate closed: not applicable (this tree's gate is open)")
    else:
        failed += 1
        print(f"FAIL official.sh check without a DeckPilot checkout, gate {'open' if open_gate else 'closed'}: "
              f"exit {rc}: {out.strip()}")

# Every privileged usage of DeckPilot's privileged.rs `usages`, one by one,
# through the whole check (the gate is closed).
def contributes(key, value):
    return manifest(lambda m: m.setdefault("contributes", {}).__setitem__(key, value))


def first_action(fn):
    return manifest(lambda m: fn(m["contributes"]["actions"][0]))


# The shapes below are the manifests' own (DeckPilot's projects, git,
# workspace and workflows manifests at the pin): ParameterKind is tagged by
# `type`, a variable source is `host:project.*`, a view has id and kind.
for name, change, path in [
    ("openUrl.fromParams", manifest(lambda m: m["permissions"].append({"kind": "openUrl", "hosts": [], "fromParams": True, "justification": "x"})), r"permissions\[1\]\.fromParams"),
    ("node.changesContext", first_action(lambda a: a.setdefault("node", {}).__setitem__("changesContext", True)), r"node\.changesContext"),
    ("a resource parameter", first_action(lambda a: a["parameters"].append({"key": "repository", "label": "Repository", "kind": {"type": "resource", "kinds": ["directory"]}})), r"parameters\[\d+\]\.kind: a `resource` parameter"),
    ("a variable host source", contributes("variables", [{"id": "current.id", "name": "Project id", "valueType": {"type": "string"}, "scope": "project", "requires": ["project"], "source": "host:project.id"}]), r"variables\[0\]\.source: the host source `host:project\.id`"),
    ("a host view", contributes("views", [{"id": "workflows", "kind": "workflows"}]), r"views\[0\]\.kind: the `workflows` view"),
    ("the scripts view (1.14)", contributes("views", [{"id": "scripts", "kind": "scripts"}]), r"views\[0\]\.kind: the `scripts` view"),
    ("a script parameter (1.14)", first_action(lambda a: a["parameters"].append({"key": "script", "label": "Script", "kind": {"type": "script"}})), r"parameters\[\d+\]\.kind: a `script` parameter"),
    ("runtime.limits (1.14)", manifest(lambda m: m.setdefault("runtime", {}).update(limits={"continuousMs": 2000})), r"runtime\.limits: `runtime\.limits`"),
    ("runtime.hostCalls (1.14)", manifest(lambda m: m.setdefault("runtime", {}).update(hostCalls=4096)), r"runtime\.hostCalls: `runtime\.hostCalls`"),
    ("statusItems, even empty", contributes("statusItems", []), r"contributes\.statusItems"),
    ("dashboardCards, even empty", contributes("dashboardCards", []), r"contributes\.dashboardCards"),
]:
    case(f"privileged: {name}", change, False, path + r".*(gate is closed|does not admit it)")
# A parameter kind that is not a resource is not one.
case("a text parameter is not privileged", first_action(lambda a: a["parameters"].append({"key": "x", "label": "X", "kind": {"type": "text"}})), True, r"member\(s\) checked")

# The mirror against the Rust validator itself, on DeckPilot's nine bundled
# manifests at the pin (the contracts of the releases it bundles): the pinned deckpilot-registry's `package` with the
# third-party rules (Manifest::validate, whatever the privileged-kinds gate:
# with it open, `--first-party` admits the reviewed manifests instead)
# reports every privileged usage as `- <path>: ... is only for DeckPilot's
# own plugins shipped inside the app`; privileged_usages must report exactly
# the same paths. In CI (CI=true) the pinned checkout and CLI are required.
spec = __import__("importlib.util").util.spec_from_file_location("check_official", CHECK)
RULES = __import__("importlib.util").util.module_from_spec(spec)
spec.loader.exec_module(RULES)
deckpilot = ROOT / ".work/deckpilot/plugins/first-party/contracts"
cli = ROOT / ".work/bin/deckpilot-registry"
RUST_USAGE = re.compile(r"^- (\S+): (.*) is only for DeckPilot's own plugins shipped inside the app", re.M)
BUNDLED = ["docker", "git", "github", "gitlab", "jira", "notifications", "projects", "workflows", "workspace"]
if deckpilot.is_dir() and cli.is_file():
    # DeckPilot's nine manifests, then every privileged plugin's manifest
    # here: what the third-party rules refuse (and only the reviewed policy
    # admits under --first-party), counted exactly as Rust does.
    targets = [(f"DeckPilot's contract of deckpilot.{name}", deckpilot / f"deckpilot.{name}",
                name in {"docker", "git", "projects", "workflows", "workspace"})
               for name in BUNDLED]
    # The released privileged plugins here, deckpilot.projects 0.3.0 among
    # them, and deckpilot.scripts 0.1.0, held ahead but reviewed.
    targets += [(f"official/{e['path']}", ROOT / "official" / e["path"], True) for e in RELEASED_PRIVILEGED]
    targets.append(("official/scripts", ROOT / "official" / SCRIPTS, True))

    def shipped(base):
        return sorted(str(p.relative_to(base)) for p in base.rglob("*")
                      if p.is_file() and p.name != "vendored-c.json" and (p.parent == base and p.name in
                      ("manifest.json", "LICENSE") or p.parent.name in ("assets", "locales")))

    # The stand-ins of these tests are the pin's files: deckpilot.projects
    # 0.3.0 is byte for byte DeckPilot's contract (it bundles 0.3.0), and
    # deckpilot.scripts byte for byte the files DeckPilot reviewed for 0.1.0:
    # publisher/reviewed/deckpilot.scripts-0.1.0/ before DeckPilot bundled
    # it, the same files moved unchanged to its contract since (#603, v0.20.0),
    # read from either place as check-official.py does.
    scripts_reviewed = next((d for d in (ROOT / ".work/deckpilot" / SCRIPTS_REVIEWED,
                                         deckpilot / "deckpilot.scripts")
                             if (d / "manifest.json").is_file()), ROOT / ".work/deckpilot" / SCRIPTS_REVIEWED)
    # deckpilot.projects 0.3.1, the dependency-only rebuild of the bundled
    # 0.3.0: the files the pin reviewed for it, else (as before) the contract.
    projects_reviewed = next((d for d in (ROOT / ".work/deckpilot" / REVIEWED_DIR / f"deckpilot.projects-{PROJECTS_VERSION}",
                                          deckpilot / "deckpilot.projects")
                              if (d / "manifest.json").is_file()), deckpilot / "deckpilot.projects")
    for label, real, ours in [(f"official/projects is the pinned DeckPilot's {PROJECTS_VERSION}",
                               projects_reviewed, ROOT / "official" / PROJECTS),
                              (f"official/scripts is the pinned DeckPilot's reviewed {SCRIPTS_VERSION}",
                               scripts_reviewed, ROOT / "official" / SCRIPTS)]:
        files = shipped(real)
        if files and files == shipped(ours) and all(
                (real / f).read_bytes() == (ours / f).read_bytes() for f in files):
            passed += 1
            print(f"ok   {label}, byte for byte ({len(files)} files)")
        else:
            failed += 1
            print(f"FAIL {label}: {files}")
    record = json.loads((scripts_reviewed / "vendored-c.json").read_text())
    if record["rquickjs"]["crates"] == json.loads(VENDORED)["rquickjs"]["crates"]:
        passed += 1
        print("ok   official/Cargo.lock locks the C code the pinned DeckPilot reviewed for deckpilot.scripts 0.1.0")
    else:
        failed += 1
        print(f"FAIL the pinned vendored-c.json names {record['rquickjs']['crates']}")
    # The pin's own OFFICIAL_AHEAD_OF_BUNDLE, if it defines one, is read
    # strictly (DeckPilot 6d04fdd1 and v0.22.0: {deckpilot.key-effects};
    # v0.22.1, which bundles it: defined as the empty list, `&[];`).
    bundled_rs = ROOT / ".work/deckpilot" / RULES.BUNDLED_RS
    rs_lines = bundled_rs.read_text().split("\n") if bundled_rs.is_file() else []
    defines = any(line.startswith("pub const OFFICIAL_AHEAD_OF_BUNDLE") for line in rs_lines)
    defined_empty = "pub const OFFICIAL_AHEAD_OF_BUNDLE: &[&str] = &[];" in rs_lines
    read = RULES.official_ahead_of_bundle(ROOT / ".work/deckpilot")
    if (bool(read) == (defines and not defined_empty)) and read <= RULES.BUNDLED_PLUGIN_IDS:
        passed += 1
        print(f"ok   the pin's OFFICIAL_AHEAD_OF_BUNDLE is read strictly: {sorted(read)}")
    else:
        failed += 1
        print(f"FAIL the pin's OFFICIAL_AHEAD_OF_BUNDLE: defined {defines}, read {sorted(read)}")
    # UNPRIVILEGED_AHEAD_KINDS never names a kind the pinned DeckPilot
    # treats as privileged (PermissionKind::is_first_party_only).
    model = (ROOT / ".work/deckpilot/crates/deckpilot-plugin-manifest/src/model.rs").read_text()
    body = re.search(r"fn is_first_party_only\(self\) -> bool \{(.*?)\n    \}", model, re.S)
    first_party_only = {v[0].lower() + v[1:] for v in re.findall(r"Self::(\w+)", body.group(1))} if body else set()
    if first_party_only and not (RULES.UNPRIVILEGED_AHEAD_KINDS & first_party_only):
        passed += 1
        print(f"ok   UNPRIVILEGED_AHEAD_KINDS names none of the pin's privileged kinds {sorted(first_party_only)}")
    else:
        failed += 1
        print(f"FAIL UNPRIVILEGED_AHEAD_KINDS {sorted(RULES.UNPRIVILEGED_AHEAD_KINDS)} against the pin's privileged "
              f"kinds {sorted(first_party_only)}")
    real_policy = ROOT / ".work/deckpilot/crates/deckpilot-plugin-registry/publisher/privileged-policy.json"
    if real_policy.read_bytes() == (ROOT / "official/privileged-policy.json").read_bytes():
        passed += 1
        print("ok   official/privileged-policy.json is byte-identical to the pinned DeckPilot's")
    else:
        failed += 1
        print("FAIL official/privileged-policy.json differs from the pinned DeckPilot's")
    for label, directory, expected_some in targets:
        with tempfile.TemporaryDirectory() as tmp:
            # The manifest is checked before the module is read: any file
            # serves as the module, and the run fails either way.
            out = subprocess.run([str(cli), "package", "--plugin-dir", str(directory), "--module",
                                  str(directory / "manifest.json"), "--out", str(Path(tmp) / "x.dpplugin")], capture_output=True, text=True)
        rust = sorted(RUST_USAGE.findall(out.stdout + out.stderr))
        ours = sorted(RULES.privileged_usages(json.loads((directory / "manifest.json").read_text())))
        if out.returncode != 0 and rust == ours and bool(rust) == expected_some:
            passed += 1
            print(f"ok   {label}: the same {len(rust)} privileged usage(s) as the Rust validator")
        else:
            failed += 1
            print(f"FAIL {label}: Rust {rust}, here {ours} (exit {out.returncode})")
elif os.environ.get("CI") == "true":
    failed += 1
    print("FAIL no pinned DeckPilot checkout and CLI (.work/deckpilot, .work/bin): run tools/build-cli.sh first")
else:
    print("note: no pinned DeckPilot checkout and CLI; the mirror is not compared with the Rust validator")

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
