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
# Of those, the ones released today; deckpilot.projects 0.2.0 is held ahead
# of the pin (plugin API 1.12), while the policy still reviews 0.1.1.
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


def run(root, *extra):
    args = [sys.executable, "-I", str(CHECK), "--root", str(root), "--commit", COMMIT,
            "--app-version", ENV["DECKPILOT_VERSION"], "--plugin-api", ENV["DECKPILOT_PLUGIN_API"], *extra]
    p = subprocess.run(args, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


# deckpilot.projects, held ahead of the pin at plugin API 1.12, is released
# (DeckPilot bundles 0.1.1): its contract at the pin is its source without
# the additions of 1.12, at the reviewed version and the release's engines.
PROJECTS = "projects"
PROJECTS_API = "1.12"
PROJECTS_RELEASED_ENGINES = {"deckpilot": ">=0.10.0 <1.0.0", "pluginApi": "^1.9", "sdk": "0.1.0"}
# The version DeckPilot bundles: the lowest the policy reviews (it also
# reviews 0.2.0, released from here).
PROJECTS_REVIEWED_VERSIONS = [p["version"] for p in json.loads((ROOT / "official/privileged-policy.json").read_text())["plugins"]
                              if p["id"] == "deckpilot.projects"]
PROJECTS_RELEASED_VERSION = min(PROJECTS_REVIEWED_VERSIONS, key=lambda v: tuple(int(x) for x in v.split(".")))
SOURCES_1_12 = ("host:project.repositories", "host:project.repository")


def projects_release(official):
    """The files of the deckpilot.projects release DeckPilot bundles (0.1.1),
    derived from the source here: (manifest, {locale name: data})."""
    m = json.loads((Path(official) / PROJECTS / "manifest.json").read_text())
    added = [v for v in m["contributes"]["variables"] if v.get("source") in SOURCES_1_12]
    m["contributes"]["variables"] = [v for v in m["contributes"]["variables"] if v not in added]
    m["version"], m["engines"] = PROJECTS_RELEASED_VERSION, dict(PROJECTS_RELEASED_ENGINES)
    keys = [v[f][2:] for v in added for f in ("name", "description") if str(v.get(f, "")).startswith("t:")]
    locales = {}
    for path in sorted((Path(official) / PROJECTS / "locales").iterdir()):
        data = json.loads(path.read_text())
        for key in keys:
            *parents, leaf = key.split(".")
            node = data
            for k in parents:
                node = node[k]
            node.pop(leaf)
            # An object left empty goes too.
            for depth in range(len(parents), 0, -1):
                node = data
                for k in parents[:depth - 1]:
                    node = node[k]
                if node[parents[depth - 1]] == {}:
                    node.pop(parents[depth - 1])
        locales[path.name] = data
    return m, locales


def contracts_of(official, dp):
    """DeckPilot's contracts (plugins/first-party/contracts/<id>/): each
    plugin's release files but the module, as the pinned DeckPilot keeps
    them for the release it bundles."""
    for e in POLICY["plugins"]:
        if "hostApi" in e and e["path"] != PROJECTS:
            continue
        src, dst = Path(official) / e["path"], dp / "plugins/first-party/contracts" / e["id"]
        dst.mkdir(parents=True)
        for name in ("manifest.json", "LICENSE"):
            shutil.copy(src / name, dst / name)
        for sub in ("assets", "locales"):
            if (src / sub).is_dir():
                shutil.copytree(src / sub, dst / sub)
        if e["path"] == PROJECTS:
            # DeckPilot bundles 0.1.1 (its contract) and keeps the files of
            # 0.2.0, which its privileged policy reviewed before the
            # release, under publisher/reviewed/.
            reviewed = dp / REVIEWED_DIR / f"{e['id']}-{json.loads((src / 'manifest.json').read_text())['version']}"
            shutil.copytree(dst, reviewed)
            m, locales = projects_release(official)
            (dst / "manifest.json").write_text(json.dumps(m, indent=2) + "\n")
            for name, data in locales.items():
                (dst / "locales" / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


REVIEWED_DIR = Path("crates/deckpilot-plugin-registry/publisher/reviewed")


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


def case(name, change, want_ok, message="", extra=(), deckpilot=None):
    global passed, failed
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "official"
        shutil.copytree(ROOT / "official", root, ignore=shutil.ignore_patterns("target"))
        # The fixture's schema test reads ../../../../schemas: not needed here.
        if deckpilot is not None:
            dp = deckpilot_of(tmp)
            deckpilot(dp)
            extra = (*extra, "--deckpilot", str(dp))
        change(root)
        rc, out = run(root, *extra)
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


def replace(rel, old, new):
    def change(root):
        p = root / rel
        p.write_text(p.read_text().replace(old, new))
    return change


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
case("--list marks the reviewed plugins released, projects 0.2.0 among them", lambda r: None, True,
     "(?s)" + "".join(rf"(?=.*(?m:^{re.escape(x['path'])} {re.escape(x['id'])} \S+ \S+ plugin$))" for x in RELEASED_PRIVILEGED)
     + r"(?=.*(?m:^projects deckpilot\.projects 0\.2\.0 \S+ plugin$))",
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


def ahead_member(pid="deckpilot.scripts", path="scripts", api="1.13", kinds=("scripts",), held=True,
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
    return change


def then(*changes):
    return lambda root: [c(root) for c in changes]


GP = dict(pid="deckpilot.git-providers", path="git-providers", api="1.14", kinds=("connections",))
CALLS = dict(pid="deckpilot.calls", path="calls", api="1.16", kinds=("calls",))
case("held ahead of the pin: checked, no contract at the pin", ahead_member(), True,
     r"(?s)(?=.*official/scripts: held ahead of the pin \(plugin API 1\.13\))(?=.*held: deckpilot\.scripts 0\.1\.0: "
     + re.escape(AHEAD_REASON) + ")", deckpilot=lambda dp: None)
case("held ahead of the pin: deckpilot.git-providers at 1.14", ahead_member(**GP), True, r"held: deckpilot\.git-providers")
case("held ahead of the pin: deckpilot.calls at 1.16", ahead_member(**CALLS), True, r"held: deckpilot\.calls")
case("deckpilot.calls at another level", ahead_member(**dict(CALLS, host_api="1.15")), False, "`hostApi` is only")
case("a pin that reaches 1.16", ahead_member(**CALLS), False, "remove `hostApi`", extra=["--plugin-api", "1.16"])
case("--ahead lists them", then(ahead_member(), ahead_member(**GP)), True,
     r"(?sm)(?=.*^deckpilot\.scripts 1\.13$)(?=.*^deckpilot\.git-providers 1\.14$)", extra=["--ahead"])
case("--list marks it held", ahead_member(), True, r"(?m)^scripts deckpilot\.scripts 0\.1\.0 deckpilot-scripts held$",
     extra=["--list"])
case("--release refuses it", ahead_member(), False, "not a released official plugin", extra=["--release", "deckpilot.scripts"])
case("ahead of the pin but not held", ahead_member(held=False), False, "`hostApi` is only")
case("ahead of the pin at another level", ahead_member(host_api="1.14"), False, "`hostApi` is only")
case("ahead of the pin: an id the table does not name", ahead_member(pid="deckpilot.other", path="other", kinds=()),
     False, "`hostApi` is only")
case("ahead of the pin: a released plugin", held_entry(lambda e: e.update(hostApi="1.13")), False, "`hostApi` is only")
case("without hostApi it is an unbundled plugin with an unknown API", ahead_member(host_api=""), False,
     "not a plugin DeckPilot bundles")
case("a pin that reaches its API", ahead_member(), False, "remove `hostApi`", extra=["--plugin-api", "1.13"])
# Once the pin reaches its API and `hostApi` is removed, the plugin keeps its
# own kinds: whatever else refuses it then, never "kinds only their own".
case("a pin that reaches its API: its own kinds stay its own", ahead_member(host_api=""), False,
     r"^(?![\s\S]*kinds only their own)[\s\S]*not a plugin DeckPilot bundles", extra=["--plugin-api", "1.13"])
case("a pin that reaches its API: another plugin's kinds stay refused",
     ahead_member(host_api="", kinds=("scripts", "connections")), False, r"declares \['connections'\], kinds only their own",
     extra=["--plugin-api", "1.13"])
case("ahead of the pin: engines.pluginApi is exactly its level",
     ahead_member(edit=lambda m: m["engines"].update(pluginApi="^1.9")), False, r"must be \^1\.13")
case("ahead of the pin: the permission policy still applies",
     then(ahead_member(), policy(lambda d: d["plugins"][-1]["permissions"].remove("notifications"))), False,
     "a change of permissions is a reviewed policy change")
case("ahead of the pin: no process execution through tools",
     ahead_member(kinds=("scripts", "tools"), edit=lambda m: m["permissions"][-1].update(tools=[{"executable": "git"}])),
     False, r"process execution \(`tools`\) is only for")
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
                                     lambda m: m.update(id="deckpilot.scripts"))))

# deckpilot.projects 0.2.0: released and privileged, held ahead of the pin at
# plugin API 1.12. Its contract at the pin (the 0.1.1 release) exists and is
# compared: only the additions of 1.12 may differ (two appended variables of
# its host sources, their locale texts), and `engines` and a newer version.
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


def case_ahead(name, change, want_ok, message="", extra=(), deckpilot=None):
    """A case of deckpilot.projects held ahead of the pin, as it was before
    its release (and as any released, contract-bound plugin that needs the
    next plugin API is): its copy of official/ holds it again with `hostApi`
    1.12, against a pin of plugin API 1.11 (`extra` may name another)."""
    rehold = policy(lambda d: [e.update(held=HELD_REASON, hostApi=PROJECTS_API)
                               for e in d["plugins"] if e["path"] == PROJECTS])
    case(name, lambda root: (rehold(root), change(root)), want_ok, message,
         extra=("--plugin-api", "1.11", *extra), deckpilot=deckpilot)


case("projects released: compared with the files DeckPilot reviewed for 0.2.0", lambda r: None, True,
     r"(?s)^(?!.*official/projects: held).*member\(s\) checked", deckpilot=lambda dp: None)
case("projects released: --release accepts it", lambda r: None, True, r"member\(s\) checked",
     extra=["--release", "deckpilot.projects"])
case("projects released: without the reviewed files it is compared with the 0.1.1 contract", lambda r: None, False,
     r"`contributes` differs from DeckPilot's deckpilot\.projects",
     deckpilot=lambda dp: shutil.rmtree(dp / REVIEWED_DIR / "deckpilot.projects-0.2.0"))
case("projects released: the reviewed files are compared exactly",
     projects_locale("en.json", lambda d: d["variables"]["repository"].update(name="Other")), False,
     r"locales/en\.json differs from DeckPilot's", deckpilot=lambda dp: None)
case("projects released: a pin below 1.12 refuses it", lambda r: None, False, r"not satisfied",
     extra=["--plugin-api", "1.11"])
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
     r"locales/en\.json: `variables\.other\.name` is added, but no appended variable names it", deckpilot=lambda dp: None)
case_ahead("projects held ahead: a missing text of an appended variable",
     projects_locale("pl.json", lambda d: d["variables"]["repository"].pop("description")), False,
     r"locales/pl\.json: `variables\.repository\.description`, a text of an appended variable, is missing",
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
# plugin held ahead at 1.13 are refused (the synthetic member under
# deckpilot.scripts, with a contract at the pin).
case("held ahead at 1.13: the 1.12 variables are not its additions",
     ahead_member(edit=lambda m: m.setdefault("contributes", {}).setdefault("variables", []).append(
         {"id": "current.repository", "name": "x", "valueType": {"type": "object", "shape": "repository"},
          "scope": "project", "requires": ["project"], "source": "host:project.repository"})),
     False, r"appended without a host source of plugin API 1\.13",
     deckpilot=lambda dp: (shutil.copytree(ROOT / "official" / FIXTURE, dp / "plugins/first-party/contracts/deckpilot.scripts"),
                           edit_json(dp / "plugins/first-party/contracts/deckpilot.scripts/manifest.json",
                                     lambda m: m.update(id="deckpilot.scripts"))))
# The privileged policy is the pin's: it reviews the bundled 0.1.1 and
# 0.2.0, one entry per version (DeckPilot's P8 changed both copies).
if PROJECTS_REVIEWED_VERSIONS == ["0.1.1", "0.2.0"]:
    passed += 1
    print("ok   the privileged policy reviews deckpilot.projects 0.1.1 and 0.2.0")
else:
    failed += 1
    print(f"FAIL the privileged policy reviews deckpilot.projects {PROJECTS_REVIEWED_VERSIONS}")
# What 0.2.0 adds that is privileged: exactly the two host sources of 1.12.
_pm = json.loads((ROOT / "official" / PROJECTS / "manifest.json").read_text())
_spec = __import__("importlib.util").util.spec_from_file_location("check_official_p4", CHECK)
_rules = __import__("importlib.util").util.module_from_spec(_spec)
_spec.loader.exec_module(_rules)
_new = sorted(set(_rules.privileged_usages(_pm)) - set(_rules.privileged_usages(projects_release(ROOT / "official")[0])))
if _new == [(f"{PV}[3].source", "the host source `host:project.repositories`"),
            (f"{PV}[4].source", "the host source `host:project.repository`")]:
    passed += 1
    print("ok   projects 0.2.0 adds exactly the two 1.12 host sources as privileged usages")
else:
    failed += 1
    print(f"FAIL projects 0.2.0 adds the privileged usages {_new}")


# The reviewed code of the privileged plugins (official/reviewed-sources.json).
def write(rel, text):
    return lambda r: (r / rel).write_text(text)
def append(rel, text):
    return lambda r: (r / rel).write_text((r / rel).read_text() + text)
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
     lambda d: d["plugins"][0].update(version="0.1.0")), False, r"version '0.1.1', but .* reviewed '0.1.0'")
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
    ("alone: unchanged", lambda r: None, True, r"reviewed code of 5 privileged plugin\(s\) is unchanged .*: deckpilot\.docker, deckpilot\.git, deckpilot\.projects, deckpilot\.workflows, deckpilot\.workspace$"),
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
    return privileged_policy(lambda d: fn(next(p for p in d["plugins"] if p["id"] == pid)))


def projects_released(root):
    """The copy's deckpilot.projects is the released 0.1.1 again (its
    manifest without the additions of plugin API 1.12, not held, its
    reviewed sources recorded for those bytes), so the open gate's rules
    apply to it exactly as to the other reviewed plugins."""
    m, _ = projects_release(root)
    (root / PROJECTS / "manifest.json").write_text(json.dumps(m, indent=2) + "\n")
    cargo = root / PROJECTS / "Cargo.toml"
    cargo.write_text(re.sub(r'(?m)^version = "[^"]+"', f'version = "{PROJECTS_RELEASED_VERSION}"', cargo.read_text(), count=1))
    policy(lambda d: [(e.pop("held", None), e.pop("hostApi", None)) for e in d["plugins"] if e["path"] == PROJECTS])(root)
    printed = subprocess.run([sys.executable, "-I", str(CHECK), "--root", str(root), "--print-reviewed-sources"],
                             capture_output=True, text=True, check=True).stdout
    (root / "reviewed-sources.json").write_text(printed)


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
          lambda r: (manifest(lambda m: m.update(version="0.1.2"), "workspace")(r),
                     replace("workspace/Cargo.toml", 'version = "0.1.1"', 'version = "0.1.2"')(r)),
          False, "covers deckpilot.workspace 0.1.1 only")
case_open("open: a plugin the review does not cover",
          privileged_policy(lambda d: d.update(plugins=[p for p in d["plugins"] if p["id"] != "deckpilot.docker"])),
          False, "does not cover deckpilot.docker")
case_open("open: a reviewed construct no longer declared",
          reviewed_plugin("deckpilot.workflows", lambda p: p["constructs"].append(
              {"path": "contributes.statusItems", "what": "`statusItems`", "value": []})),
          False, "reviewed but not declared")

case_open("open: projects as the released 0.1.1 passes, exactly as reviewed", projects_released, True,
          r"member\(s\) checked", extra=["--release", "deckpilot.projects"])
case_open("open: projects 0.2.0 passes, exactly as its own entry reviews it", lambda r: None, True,
          r"member\(s\) checked", extra=["--release", "deckpilot.projects"])
case_open("open: projects 0.2.0 under the 0.1.1 entry's constructs is refused",
          lambda r: edit_json(r / "privileged-policy.json", lambda d: d.update(
              plugins=[p for p in d["plugins"] if not (p["id"] == "deckpilot.projects" and p["version"] == "0.2.0")])),
          False, r"covers deckpilot.projects 0\.1\.1 only, not 0\.2\.0", extra=["--release", "deckpilot.projects"])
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
RUST_USAGE = re.compile(r"^- (\S+): .* is only for DeckPilot's own plugins shipped inside the app", re.M)
BUNDLED = ["docker", "git", "github", "gitlab", "jira", "notifications", "projects", "workflows", "workspace"]
if deckpilot.is_dir() and cli.is_file():
    # DeckPilot's nine manifests, then every privileged plugin's manifest
    # here: what the third-party rules refuse (and only the reviewed policy
    # admits under --first-party), counted exactly as Rust does.
    targets = [(f"DeckPilot's contract of deckpilot.{name}", deckpilot / f"deckpilot.{name}",
                name in {"docker", "git", "projects", "workflows", "workspace"})
               for name in BUNDLED]
    # A plugin held ahead of the pin is not readable by the pinned validator
    # (deckpilot.projects 0.2.0's 1.12 variables); its 0.1.1 is DeckPilot's
    # contract above, and its additions are counted above.
    targets += [(f"official/{e['path']}", ROOT / "official" / e["path"], True) for e in RELEASED_PRIVILEGED]
    # The derived release of deckpilot.projects (the contract stand-in of
    # these tests) is the pinned DeckPilot's contract.
    m, locales = projects_release(ROOT / "official")
    real = deckpilot / "deckpilot.projects"
    same = m == json.loads((real / "manifest.json").read_text()) and all(
        data == json.loads((real / "locales" / name).read_text()) for name, data in locales.items())
    if same and sorted(locales) == sorted(p.name for p in (real / "locales").iterdir()):
        passed += 1
        print("ok   the derived deckpilot.projects 0.1.1 is the pinned DeckPilot's contract")
    else:
        failed += 1
        print("FAIL the derived deckpilot.projects 0.1.1 differs from the pinned DeckPilot's contract")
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
        ours = sorted(path for path, _ in RULES.privileged_usages(json.loads((directory / "manifest.json").read_text())))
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
