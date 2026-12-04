#!/usr/bin/env python3
"""Rules of official/, the plugins DeckPilot bundles (stdlib only; run with python3 -I).

    check-official.py --root official --commit SHA --app-version V --plugin-api M.N
                      [--deckpilot DIR] [--list] [--release ID]

official/ is one Cargo workspace (official/README.md). This checks what
neither cargo nor the manifest schema does:

* Layout: every workspace member is listed in official/plugins.json, once,
  as a plugin (released) or a fixture (never released), and every listed
  path is a member with manifest.json, LICENSE and Cargo.toml; a plugin's
  id is one DeckPilot bundles (BUNDLED_PLUGIN_IDS), a fixture's is
  `deckpilot.*` and not one; the same version in Cargo.toml and
  manifest.json; publisher `deckpilot`.
* Pinned SDK: every git dependency of official/Cargo.toml is
  knittingcode/deckpilot at `rev` = --commit, the SDK pin
  (DECKPILOT_SDK_COMMIT of tools/deckpilot.env), never a branch or tag; no path dependency leaves official/; Cargo.lock
  exists and names no other DeckPilot revision.
* Permission policy: the manifest's permission kinds equal the plugin's
  `permissions` in plugins.json (a new kind is a reviewed policy change).
  While the privileged-kinds gate is closed (DeckPilot
  docs/marketplace/publisher-review-request.md) no plugin may declare any
  plugin API 1.9 privileged kind (privileged_usages, exactly what the
  Rust validator reports) unless plugins.json marks it `held` (the reason,
  as text): its source may then be on main, built, tested and compared,
  but it is never packaged, signed, released or given a Marketplace entry
  (official.sh, official-entry.py). `held` is refused on a fixture,
  without a reason and on a plugin with no privileged usage; it stays
  valid with the gate open (a plugin is released one at a time, by a
  reviewed change that removes its `held`). Process execution (`tools`) is
  in any case only ever for deckpilot.git (git) and deckpilot.docker
  (docker).
* The reviewed privileged policy: official/privileged-policy.json, a byte
  copy of DeckPilot's crates/deckpilot-plugin-registry/publisher/
  privileged-policy.json (compared with --deckpilot), must be valid
  (version 1, minThreshold at least 2, only the six privileged plugins,
  each version once, process execution only as PROCESS_ALLOW_LIST allows). With
  the gate open, a plugin with privileged usages that is not held must be
  EXACTLY its entry: an approved review, the same id and version, the same
  `permissions` (JSON equality), the same privileged usages with the same
  values (reviewed_reasons; DeckPilot's privileged_policy::check is the
  same rule). Anything else fails: a new construct, a broader permission,
  an extra executable, another plugin, another version.
* Compatibility: engines.pluginApi is satisfied by the pinned DeckPilot's
  plugin API (--plugin-api) and engines.deckpilot accepts its version
  (--app-version), so `release verify` will accept the host.
* With --deckpilot DIR (a checkout of the pinned commit): every fixture is
  byte-identical to DeckPilot's plugins/first-party/test-fixtures/<name>,
  Cargo.toml excepted; and every plugin keeps its contract, the files but
  the module of the release DeckPilot bundles,
  plugins/first-party/contracts/<id>/ (DeckPilot no longer has the
  sources): the same manifest but for `version` (never older than the
  contract's) and `repository`, the same locales and assets (a plugin held
  ahead of the pin: below). A plugin without a contract there fails: the
  comparison is never skipped.

* The reviewed code of the privileged plugins (official/reviewed-sources.json,
  REVIEWED_SOURCES): for every plugin of official/privileged-policy.json,
  the sha256 of its Cargo.toml, manifest.json and every file under src/
  (recursively), and its version. Any other file there (a new module, a
  build.rs), a missing one or other bytes fail: changing the plugins'
  code means changing that file, which is reviewed like the policy.
  `check-official.py --root official --reviewed-sources` runs this check
  alone (stdlib only, no DeckPilot; validate.yml's required *Repository
  hygiene* job); `--print-reviewed-sources` prints the file for the tree
  as it is, for a reviewed update.

* Ahead of the pin (AHEAD_OF_PIN, fixed here, per id): a plugin whose
  manifest needs a plugin API the pinned DeckPilot does not have yet, with
  the new permission kinds of that API it may declare (deckpilot.scripts:
  1.14, `scripts`; deckpilot.git-providers: 1.14, `connections`;
  deckpilot.calls: 1.16, `calls`; deckpilot.key-effects: 1.15, `keyEffects`;
  deckpilot.projects: 1.13, none). Its plugins.json entry must be `held`
  and carry `hostApi`, exactly its AHEAD_OF_PIN level, and only while the
  pinned DeckPilot lacks it: its plugin API is lower, or it does not bundle
  the plugin (BUNDLED_PLUGIN_IDS; deckpilot.git-providers at the 1.14 pin).
  A pin that has both fails until `hostApi` is removed, and the plugin is
  then checked like any other. For it
  alone: it need not be one DeckPilot bundles yet, engines.pluginApi must
  be exactly `^<hostApi>` (engines.deckpilot is not compared with the
  pinned version), and it is held without a plugin API 1.9 privileged
  usage. A plugin DeckPilot does not bundle yet may have no contract at
  the pin; a contract that exists, and always that of a bundled plugin, is
  compared with only the additions of that API level allowed
  (compare_contract with `ahead_api`). What it is compared with is the
  newest version DeckPilot has the files of that is older than ours: the
  bundled release's contract, or a version its privileged policy reviewed
  before its release (REVIEWED, ahead_base). Allowed: `version` newer,
  `engines` equal but for `pluginApi` and `deckpilot`,
  `contributes.variables` the base's list unchanged and in order, then
  only variables of a host source of exactly that level (HOST_SOURCES:
  DeckPilot's VariableHostSource, its value type, scope `project`,
  `requires` ["project"], exactly the fields APPENDED_VARIABLE_FIELDS, each
  source at most once); and the additions of AHEAD_ADDITIONS of that level:
  `contributes.actions` the base's list unchanged and in order, then only
  actions of the level's ids, each once, each exactly its reviewed shape
  (ACTION_SHAPES, only its `t:` texts free), so with no privileged usage;
  `contributes.errorCodes`
  the base's codes unchanged plus only the level's codes, each
  `t:errors.<code>`; the base's `resources` permission with `open: true`
  added and its justification exactly the level's new key (in no locale
  of the base, in every locale of ours), every other permission equal;
  the locales the same files (no subdirectory) with every text of the base
  unchanged plus only the texts those additions name and, at a level that
  allows it, new `messages.*` texts of the module (a key reached twice,
  dotted and nested, refused); every other field (JSON-strict), `assets/`
  and LICENSE equal. Everything else applies (the permission set, the reviewed
  sources, and the privileged policy, which is the pin's: a privileged
  plugin held ahead is not compared with its entry, being held); and the
  kinds of AHEAD_OF_PIN are refused in every manifest but their own
  plugin's while it is held ahead. It is `held` in --list, so it is never
  packaged, signed, released or given a Marketplace entry; official.sh
  requires the pinned packager to refuse it and its module to import only
  the host ABI, within the package's module cap. deckpilot.projects 0.2.0
  (the typed repository variables) is the released, privileged case: while
  it is held, no 0.1.x patch of it is released either. 0.2.0 was released
  so (plugin API 1.12). 0.3.0 (`open-repository`, plugin API 1.13's
  `repository.open`) is held the same way, compared with the files
  DeckPilot reviewed for 0.2.0 (or its 0.2.0 contract); its release
  removes `hostApi` and `held` once the pinned DeckPilot has plugin API
  1.13, the privileged policy entry of 0.3.0 and its reviewed files
  (REVIEWED/deckpilot.projects-0.3.0/), with a release tag the owner
  authorizes; the pin of DeckPilot 0.17.0 (8c95119b) has them, so it is
  released (AHEAD_OF_PIN keeps its level for the tests that hold it
  again). deckpilot.scripts 0.1.0 is the first plugin reviewed while it is
  held ahead and before DeckPilot bundles it: the pin of DeckPilot 0.19.1
  (f98d391a, plugin API 1.13) has its policy entry and its reviewed files
  (REVIEWED/deckpilot.scripts-0.1.0/), so with --deckpilot a plugin held
  ahead whose exact version DeckPilot reviewed is also compared with those
  files exactly (compare_contract without `ahead_api`: the manifest but
  `version` and `repository`, the locales, assets and LICENSE). It stays
  held (`--release` refuses it) until the pinned DeckPilot has plugin API
  1.14 and bundles it. The pin of DeckPilot ca33f86f (#597: plugin API 1.14,
  deckpilot.scripts in BUNDLED_PLUGIN_IDS) has both, so 0.1.0 is released:
  compared with those reviewed files (contract_of; DeckPilot keeps no
  contract until its bundled.json carries the release) and admitted exactly
  as its entry reviews it. deckpilot.git-providers stays held ahead at that
  pin: it has plugin API 1.14 but DeckPilot does not bundle it.
  deckpilot.key-effects 0.1.0 is the first unprivileged plugin released
  this way: the pin of DeckPilot 0.22.0 has plugin API 1.15 and names it in
  BUNDLED_PLUGIN_IDS and in OFFICIAL_AHEAD_OF_BUNDLE (knittingcode/deckpilot
  #656): official before its bundled.json lists it. DeckPilot keeps neither
  a contract nor reviewed files of it (no policy entry: `keyEffects` is a
  kind every publisher may declare, UNPRIVILEGED_AHEAD_KINDS), so its first
  release is compared with nothing, only because it has no privileged usage
  (a privileged plugin on that list is still compared, and fails without
  its contract or reviewed files); once DeckPilot bundles it the id leaves
  that list, its contract exists and is compared as for any other plugin.

--list prints `<path> <id> <version> <package> <kind>` per member, kind
`plugin`, `held` (a plugin marked held) or `fixture`. Without --list, each
held plugin is printed with its reason.
--release ID fails unless ID is a released plugin (not held, not a fixture).
`check-official.py --gate` (alone) prints `open` or `closed`
(PRIVILEGED_GATE_OPEN).
--ahead prints `<id> <hostApi>` for each plugin held ahead of the pin.
"""

import argparse
import filecmp
import functools
import hashlib
import json
import re
import sys
from pathlib import Path

DECKPILOT_GIT = "https://github.com/knittingcode/deckpilot"
PUBLISHER = "deckpilot"
# DeckPilot's BUNDLED_PLUGIN_IDS (crates/deckpilot-plugin-bundled/src/lib.rs).
BUNDLED_PLUGIN_IDS = frozenset({
    "deckpilot.docker", "deckpilot.git", "deckpilot.github", "deckpilot.gitlab", "deckpilot.jira",
    "deckpilot.key-effects", "deckpilot.notifications", "deckpilot.projects", "deckpilot.scripts", "deckpilot.workflows",
    "deckpilot.workspace",
})
# The privileged permission kinds a reviewed policy entry may name
# (PermissionKind::is_first_party_only): plugin API 1.9's and 1.14's
# `scripts` (deckpilot.scripts, DeckPilot #576). Every privileged usage,
# permissions and the rest, is privileged_usages() below.
PRIVILEGED_KINDS = frozenset({"tools", "resources", "projectContext", "hostViews", "scripts"})
# ViewKind::is_host_view: the app's own screens (`scripts` since 1.14).
HOST_VIEW_KINDS = frozenset({"workflows", "projects", "scripts"})
# The privileged-kinds gate of DeckPilot's publisher signature. Opening it is
# a reviewed change here AND in DeckPilot (this one, pending the owner's
# approval after the independent security review). Open, it still admits
# nothing until official/privileged-policy.json records the review as
# approved (reviewed_reasons), and only once the pinned DeckPilot carries
# that same record (check --deckpilot).
PRIVILEGED_GATE_OPEN = True
# Plugins that need a plugin API newer than the pinned DeckPilot's (see the
# docstring, "Ahead of the pin"): id -> that API level and the permission
# kinds new in it that only this plugin may declare (DeckPilot
# design-projects-scripts.md P5, design-git-providers.md). Changing this is
# a change of this checker, reviewed as tooling.
AHEAD_OF_PIN = {
    # Calls (DeckPilot design-calls.md): `calls`, privileged and bundled-only
    # in DeckPilot's own rules (calls_rules.rs, with `callOverlay` and
    # `layoutTemplates`), which the pinned packager refuses as a whole.
    "deckpilot.calls": {"api": "1.16", "kinds": ["calls"]},
    "deckpilot.git-providers": {"api": "1.14", "kinds": ["connections"]},
    # Key effects (DeckPilot docs/key-effects.md): `keyEffects`, every
    # publisher in DeckPilot's own rules, but new at 1.15, which the pinned
    # packager does not know (it refuses the manifest as a whole).
    "deckpilot.key-effects": {"api": "1.15", "kinds": ["keyEffects"]},
    # Released and privileged: the files DeckPilot has of its last release
    # are compared, and only the additions of 1.13 (AHEAD_ADDITIONS) may
    # differ. 1.13 is `repository.open` alone; Scripts moved to 1.14.
    "deckpilot.projects": {"api": "1.13", "kinds": []},
    "deckpilot.scripts": {"api": "1.14", "kinds": ["scripts"]},
}
# What a released plugin held ahead of the pin at a level may add to the
# files of its last release besides the variables of that level's host
# sources (ahead_additions): actions appended by id, error codes, `open` on
# its `resources` permission (with a new justification text), and new
# `messages.*` texts of its module. Plugin API 1.13 is DeckPilot's
# `repository.open` (a repository of a project opened in its IDE, through
# the existing `resources` grant with `open`): deckpilot.projects'
# `open-repository` and the operation's error codes. Changing this is a
# change of this checker, reviewed as tooling.
# An appended action must have exactly its reviewed shape (ACTION_SHAPES):
# every field as written there, but its texts, which are any `t:` key
# (TEXT, compared by shape_of). `resourcesOpen` is the one justification key
# the widened `resources` permission must name: new (in no locale of the
# base), present in every locale.
TEXT = "<t:text>"


def _output(key, kind="text"):
    return {"key": key, "label": TEXT, "kind": kind, "always": True}


def _param(key, kind):
    return {"key": key, "label": TEXT, "description": TEXT, "required": False, "kind": kind}


ACTION_SHAPES = {
    "open-repository": {
        "id": "open-repository", "name": TEXT, "description": TEXT, "category": TEXT,
        "parameters": [
            _param("repository", {"type": "text", "multiline": False, "maxLength": 32}),
            _param("projectId", {"type": "project"}),
            _param("repositoryId", {"type": "text", "multiline": False, "maxLength": 36}),
        ],
        "node": {
            "version": 1, "icon": "folder",
            "outputs": [_output("projectId"), _output("projectKey", "projectKey"), _output("projectName"),
                        _output("repositoryId"), _output("repositoryKey"), _output("repositoryName"), _output("ide")],
            "timeoutMs": 15000, "retrySafe": False, "idempotent": False, "cancellable": False, "effect": "opens",
        },
    },
}
AHEAD_ADDITIONS = {
    "1.13": {
        "actions": frozenset(ACTION_SHAPES),
        "errorCodes": frozenset({"repository-not-in-project", "repository-unbound", "not-found", "invalid-path",
                                 "ide-not-found"}),
        "resourcesOpen": "permissions.resourcesOpen",
        "messages": True,
    },
}


def shape_of(value):
    """`value` with every `t:` text (a translated name, description, label
    or category) as TEXT, for comparison with ACTION_SHAPES."""
    if isinstance(value, dict):
        return {k: TEXT if k in ("name", "description", "label", "category") and isinstance(v, str)
                and v.startswith("t:") and len(v) > 2 else shape_of(v) for k, v in value.items()}
    if isinstance(value, list):
        return [shape_of(v) for v in value]
    return value
# The variable host sources (DeckPilot's VariableHostSource): the plugin API
# level that introduced each (`api()`) and the value type it takes
# (`value_type()`, exactly). The additions a plugin held ahead of the pin
# may make to the contract of its release are the variables of the sources
# of exactly its level, appended (compare_contract).
HOST_SOURCES = {
    "host:project.id": ("1.9", {"type": "string"}),
    "host:project.key": ("1.9", {"type": "string"}),
    "host:project.name": ("1.9", {"type": "string"}),
    "host:project.repositories": ("1.12", {"type": "map", "of": "repository"}),
    "host:project.repository": ("1.12", {"type": "object", "shape": "repository"}),
}
# Every such kind: refused in a manifest that is not its plugin, held ahead.
AHEAD_ONLY_KINDS = frozenset(k for e in AHEAD_OF_PIN.values() for k in e["kinds"])
# Of those, the kinds every publisher may declare in DeckPilot's own rules
# (not PermissionKind::is_first_party_only): released, their plugin needs no
# entry in the reviewed privileged policy. `keyEffects` (plugin API 1.15;
# DeckPilot #656: not privileged, no policy entry). Changing this is a
# change of this checker, reviewed as tooling.
UNPRIVILEGED_AHEAD_KINDS = frozenset({"keyEffects"})
# Process execution, ever: only these plugins, only these executables.
PROCESS_ALLOW_LIST = {"deckpilot.git": ["git"], "deckpilot.docker": ["docker"]}
# The reviewed privileged policy (DeckPilot privileged_policy.rs): its copy
# here, DeckPilot's at the pinned commit, and its rules.
PRIVILEGED_POLICY = "privileged-policy.json"
DECKPILOT_PRIVILEGED_POLICY = "crates/deckpilot-plugin-registry/publisher/privileged-policy.json"
PRIVILEGED_PLUGIN_IDS = ("deckpilot.docker", "deckpilot.git", "deckpilot.projects", "deckpilot.scripts",
                         "deckpilot.workflows", "deckpilot.workspace")
MIN_THRESHOLD = 2
# The policy read by main() (None: not read; official-entry.py never admits
# a privileged plugin whatever it holds).
REVIEWED_POLICY = None

problems = []


def problem(message):
    problems.append(message)
    print(f"error: {message}", file=sys.stderr)


def no_duplicate_keys(pairs):
    """object_pairs_hook: a JSON object naming a key twice is refused (a
    later value would silently win)."""
    keys = [k for k, _ in pairs]
    duplicates = sorted({k for k in keys if keys.count(k) > 1})
    if duplicates:
        raise ValueError(f"duplicate key(s) {', '.join(duplicates)}")
    return dict(pairs)


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicate_keys)
    except (OSError, ValueError) as e:
        problem(f"{path}: {e}")
        return None


def strict_equal(a, b):
    """JSON equality without Python's coercions: true is not 1, 1 is not
    1.0 (DeckPilot compares serde_json values, which keep the types)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(strict_equal(x, y) for x, y in zip(a, b))
    return a == b


def toml_value(text, key):
    m = re.search(rf'^{re.escape(key)}\s*=\s*"([^"]*)"', text, re.M)
    return m.group(1) if m else None


def members(cargo):
    m = re.search(r"^members\s*=\s*\[(.*?)\]", cargo, re.M | re.S)
    if not m:
        return []
    return re.findall(r'"([^"]+)"', m.group(1))


def check_pins(root, commit):
    cargo = (root / "Cargo.toml").read_text(encoding="utf-8")
    for line in cargo.splitlines():
        code = line.split("#", 1)[0]
        if "git" in code and "=" in code and "{" in code:
            git = re.search(r'git\s*=\s*"([^"]+)"', code)
            if not git:
                continue
            name = code.split("=", 1)[0].strip()
            if git.group(1) != DECKPILOT_GIT:
                problem(f"{root}/Cargo.toml: {name} is a git dependency on {git.group(1)}, only {DECKPILOT_GIT}")
            if re.search(r"\b(branch|tag)\s*=", code):
                problem(f"{root}/Cargo.toml: {name} names a branch or tag; pin `rev` to the commit")
            rev = re.search(r'rev\s*=\s*"([0-9a-f]{40})"', code)
            if not rev or rev.group(1) != commit:
                problem(f"{root}/Cargo.toml: {name} must be pinned to rev {commit} (tools/deckpilot.env), "
                        f"found {rev.group(1) if rev else 'no full rev'}")
        for path in re.findall(r'path\s*=\s*"([^"]+)"', code):
            target = (root / path).resolve()
            if root.resolve() not in target.parents and target != root.resolve():
                problem(f"{root}/Cargo.toml: path dependency {path} leaves official/")
    lock = root / "Cargo.lock"
    if not lock.is_file():
        problem(f"{lock} is missing: a build must be locked")
        return
    for source in re.findall(r'^source = "git\+([^"]+)"', lock.read_text(encoding="utf-8"), re.M):
        url, _, resolved = source.partition("#")
        if not url.startswith(DECKPILOT_GIT + "?rev=") or resolved != commit:
            problem(f"{lock}: git source {source} is not DeckPilot at {commit}")


def api_ok(requirement, plugin_api):
    m = re.fullmatch(r"\^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", requirement or "")
    h = re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", plugin_api)
    if not m or not h:
        return False
    return int(m.group(1)) == int(h.group(1)) and int(h.group(2)) >= int(m.group(2))


def version_key(text):
    m = re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", text)
    return tuple(int(x) for x in m.groups()) if m else None


def range_ok(text, version):
    """engines.deckpilot: one or two comparators (>=, >, <=, <, =, bare)."""
    v = version_key(version)
    if v is None or not text:
        return False
    for part in text.split(" "):
        m = re.fullmatch(r"(>=|<=|>|<|=)?(\S+)", part)
        bound = version_key(m.group(2)) if m else None
        if bound is None:
            return False
        op = m.group(1) or "="
        if not {">=": v >= bound, ">": v > bound, "<=": v <= bound, "<": v < bound, "=": v == bound}[op]:
            return False
    return True


def privileged_usages(manifest):
    """Every use of a plugin API 1.9 privileged kind, as (JSON path, what).

    Mirrors `usages` in DeckPilot's crates/deckpilot-plugin-manifest/src/
    privileged.rs at the pinned commit (each usage there reports
    IssueCode::FirstPartyOnly): privileged permission kinds,
    `openUrl.fromParams`, `node.changesContext`, `resource` and (plugin API
    1.14) `script` action parameters, variable host sources, host views,
    `runtime.limits` and `runtime.hostCalls` (1.14, the Scripts runtime),
    `statusItems` and `dashboardCards` (present at all, even empty). NOT
    mirrored, so this is not the Rust list for every manifest: the
    `connections` and `calls` permission kinds and the constructs of
    1.14's connections (connections_check.rs) and 1.16's Calls
    (calls_rules.rs). Their plugins are held ahead of the pin with no
    policy entry; a privileged plugin's manifest is in any case also
    compared JSON-strictly with its reviewed files or contract, and the
    pinned Rust packager is the authority. Mirror them with their first
    policy entry.
    The package step's
    `deckpilot-registry package --first-party` runs the Rust validator on
    the same manifest; tools/tests/test_check_official.py holds this mirror
    to DeckPilot's own manifests.
    """
    found = []
    m = manifest if isinstance(manifest, dict) else {}
    for i, p in enumerate(m.get("permissions") or []):
        if not isinstance(p, dict):
            continue
        if p.get("kind") in PRIVILEGED_KINDS:
            found.append((f"permissions[{i}]", f"the `{p['kind']}` permission"))
        elif p.get("kind") == "openUrl" and p.get("fromParams") is True:
            found.append((f"permissions[{i}].fromParams", "`openUrl.fromParams`"))
    contributes = m.get("contributes") if isinstance(m.get("contributes"), dict) else {}
    for a, action in enumerate(contributes.get("actions") or []):
        if not isinstance(action, dict):
            continue
        node = action.get("node") if isinstance(action.get("node"), dict) else {}
        if node.get("changesContext") is True:
            found.append((f"contributes.actions[{a}].node.changesContext", "`node.changesContext`"))
        for q, parameter in enumerate(action.get("parameters") or []):
            kind = parameter.get("kind") if isinstance(parameter, dict) else None
            # ParameterKind is tagged by `type`: {"type": "resource", "kinds": [...]},
            # {"type": "script"} (plugin API 1.14).
            if isinstance(kind, dict) and kind.get("type") in ("resource", "script"):
                found.append((f"contributes.actions[{a}].parameters[{q}].kind", f"a `{kind['type']}` parameter"))
    for i, variable in enumerate(contributes.get("variables") or []):
        if isinstance(variable, dict) and variable.get("source") is not None:
            found.append((f"contributes.variables[{i}].source", f"the host source `{variable['source']}`"))
    for i, view in enumerate(contributes.get("views") or []):
        if isinstance(view, dict) and view.get("kind") in HOST_VIEW_KINDS:
            found.append((f"contributes.views[{i}].kind", f"the `{view['kind']}` view"))
    # Plugin API 1.14: the Scripts plugin's runtime (scripts.rs).
    runtime = m.get("runtime") if isinstance(m.get("runtime"), dict) else {}
    if runtime.get("limits") is not None:
        found.append(("runtime.limits", "`runtime.limits`"))
    if runtime.get("hostCalls") is not None:
        found.append(("runtime.hostCalls", "`runtime.hostCalls`"))
    if contributes.get("statusItems") is not None:
        found.append(("contributes.statusItems", "`statusItems`"))
    if contributes.get("dashboardCards") is not None:
        found.append(("contributes.dashboardCards", "`dashboardCards`"))
    return found


def permission_index(path):
    m = re.fullmatch(r"permissions\[(\d+)\](\..*)?", path)
    return int(m.group(1)) if m else None


def value_at(doc, path):
    """The JSON at a usage path (`a.b[0].c`), or KeyError."""
    for segment in path.split("."):
        m = re.fullmatch(r"([A-Za-z]+)((?:\[\d+\])*)", segment)
        if not m or not isinstance(doc, dict) or m.group(1) not in doc:
            raise KeyError(path)
        doc = doc[m.group(1)]
        for i in re.findall(r"\[(\d+)\]", m.group(2)):
            if not isinstance(doc, list) or int(i) >= len(doc):
                raise KeyError(path)
            doc = doc[int(i)]
    return doc


def policy_problems(policy):
    """The reviewed privileged policy's rules (PrivilegedPolicy::validate)."""
    out = []
    if not isinstance(policy, dict):
        return ["not a JSON object"]
    allowed = {"$comment", "privilegedPolicyVersion", "review", "minThreshold", "plugins"}
    if set(policy) - allowed or not {"privilegedPolicyVersion", "review", "minThreshold", "plugins"} <= set(policy):
        out.append(f"fields {sorted(policy)}; exactly {sorted(allowed - {'$comment'})} (and $comment)")
    if policy.get("privilegedPolicyVersion") != 1:
        out.append("privilegedPolicyVersion must be 1")
    threshold = policy.get("minThreshold")
    if not isinstance(threshold, int) or isinstance(threshold, bool) or threshold < MIN_THRESHOLD:
        out.append(f"minThreshold must be at least {MIN_THRESHOLD}")
    review = policy.get("review")
    if review is not None:
        if not isinstance(review, dict) or set(review) != {"reviewer", "date", "outcome", "record"}:
            out.append("review: exactly reviewer, date, outcome and record")
        else:
            if not str(review["reviewer"]).strip() or not str(review["record"]).strip():
                out.append("review: reviewer and record must be given")
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(review["date"])):
                out.append("review: date is not YYYY-MM-DD")
            if review["outcome"] not in ("pending", "approved"):
                out.append("review: outcome is pending or approved")
    seen = set()
    for plugin in policy.get("plugins") or []:
        pid = plugin.get("id") if isinstance(plugin, dict) else None
        if pid not in PRIVILEGED_PLUGIN_IDS:
            out.append(f"{pid} is not one of DeckPilot's privileged plugins")
            continue
        if set(plugin) != {"id", "version", "permissions", "constructs"}:
            out.append(f"{pid}: exactly id, version, permissions and constructs")
            continue
        # One entry per reviewed version (DeckPilot's PrivilegedPolicy::validate).
        if (pid, plugin["version"]) in seen:
            out.append(f"{pid} {plugin['version']} is listed twice")
        seen.add((pid, plugin["version"]))
        if not version_key(str(plugin["version"])):
            out.append(f"{pid}: version {plugin['version']} is not MAJOR.MINOR.PATCH")
        permissions = plugin["permissions"] if isinstance(plugin["permissions"], list) else []
        constructs = plugin["constructs"] if isinstance(plugin["constructs"], list) else []
        if not constructs:
            out.append(f"{pid}: no privileged construct is listed")
        paths = set()
        for c in constructs:
            if not isinstance(c, dict) or not {"path", "what"} <= set(c) or set(c) - {"path", "what", "value"}:
                out.append(f"{pid}: a construct is path, what and value")
                continue
            if c["path"] in paths:
                out.append(f"{pid}: {c['path']} is listed twice")
            paths.add(c["path"])
            index = permission_index(c["path"])
            if index is not None and ("value" in c or index >= len(permissions)):
                out.append(f"{pid}: {c['path']}: a permission's construct names a listed permission, no value")
            if index is None and "value" not in c:
                out.append(f"{pid}: {c['path']}: value is missing")
        for p in permissions:
            if isinstance(p, dict) and p.get("kind") == "tools":
                names = [t.get("executable") for t in p.get("tools", []) if isinstance(t, dict)]
                if names != PROCESS_ALLOW_LIST.get(pid):
                    out.append(f"{pid} may not run {names}: process execution is only for "
                               f"{', '.join(f'{k} ({v[0]})' for k, v in PROCESS_ALLOW_LIST.items())}")
    return out


def reviewed_reasons(policy, manifest):
    """Why the open gate refuses this privileged manifest (empty: it is
    exactly the policy's entry for its id and version)."""
    if policy is None:
        return ["no reviewed privileged policy was read"]
    found = policy_problems(policy)
    if found:
        return [f"the policy is invalid: {'; '.join(found)}"]
    if (policy.get("review") or {}).get("outcome") != "approved":
        return ["the policy records no approved security review"]
    pid, version = manifest.get("id"), manifest.get("version")
    entries = [p for p in policy["plugins"] if p["id"] == pid]
    if not entries:
        return [f"the review does not cover {pid}"]
    entry = next((p for p in entries if p["version"] == version), None)
    if entry is None:
        covered = ", ".join(str(p["version"]) for p in entries)
        return [f"the review covers {pid} {covered} only, not {version}"]
    reasons = []
    if not strict_equal(manifest.get("permissions") or [], entry["permissions"]):
        reasons.append("the permissions differ from the reviewed ones")
    reviewed = {c["path"]: c for c in entry["constructs"]}
    usages = privileged_usages(manifest)
    for path, what in usages:
        c = reviewed.get(path)
        if c is None:
            reasons.append(f"{path} ({what}) is not reviewed")
        elif c["what"] != what:
            reasons.append(f"{path} is {what}, the review has {c['what']}")
        elif "value" in c:
            try:
                if not strict_equal(value_at(manifest, path), c["value"]):
                    reasons.append(f"{path} ({what}) differs from the reviewed value")
            except KeyError:
                reasons.append(f"{path} ({what}) differs from the reviewed value")
    for path in sorted(set(reviewed) - {p for p, _ in usages}):
        reasons.append(f"{path} is reviewed but not declared")
    return reasons


def ahead_kinds(manifest):
    """The permission kinds of AHEAD_OF_PIN the manifest declares (sorted)."""
    return sorted({p.get("kind") for p in manifest.get("permissions") or [] if isinstance(p, dict)}
                  & AHEAD_ONLY_KINDS)


def reviewed_ahead_kinds(manifest):
    """The kinds of ahead_kinds a release needs a policy entry for: all but
    UNPRIVILEGED_AHEAD_KINDS (sorted)."""
    return [k for k in ahead_kinds(manifest) if k not in UNPRIVILEGED_AHEAD_KINDS]


def check_permissions(where, entry, manifest, held=False):
    """The permission policy. `held` (only check-official.py's own source
    check passes it, for a plugin plugins.json marks held) allows the
    privileged usages in source; every other caller (the Marketplace entry
    rules) refuses them while the gate is closed."""
    declared = [p.get("kind") for p in manifest.get("permissions", [])]
    allowed = entry.get("permissions")
    if not isinstance(allowed, list):
        problem(f"{where}: plugins.json gives no `permissions` list")
        return
    if sorted(set(declared)) != sorted(set(allowed)):
        problem(f"{where}: declares permission kinds {sorted(set(declared))}, the policy in plugins.json "
                f"is {sorted(set(allowed))}; a change of permissions is a reviewed policy change")
    for p in manifest.get("permissions", []):
        kind = p.get("kind")
        if kind == "tools":
            names = sorted(t.get("executable", "?") for t in p.get("tools", []) if isinstance(t, dict))
            if names != PROCESS_ALLOW_LIST.get(manifest.get("id"), None):
                problem(f"{where}: process execution (`tools`) is only for "
                        f"{', '.join(f'{k} ({v[0]})' for k, v in PROCESS_ALLOW_LIST.items())}; "
                        f"{manifest.get('id')} asks for {names or 'it'}")
    if not PRIVILEGED_GATE_OPEN and not held:
        for path, what in privileged_usages(manifest):
            problem(f"{where}: {path}: {what} is a plugin API 1.9 privileged kind; a signed release "
                    "artifact cannot carry it while the gate is closed (DeckPilot "
                    "docs/marketplace/publisher-review-request.md); its source may be on main only "
                    "as a `held` plugin (plugins.json)")
    elif not held and (privileged_usages(manifest) or reviewed_ahead_kinds(manifest)):
        # The gate is open: exactly the reviewed policy, nothing more. A
        # permission kind of AHEAD_OF_PIN (`connections`, `calls`: not
        # mirrored in privileged_usages) counts too, so such a plugin is
        # never released without its policy entry; not one every publisher
        # may declare (UNPRIVILEGED_AHEAD_KINDS).
        usages = ", ".join([f"{path}: {what}" for path, what in privileged_usages(manifest)]
                           + [f"the `{k}` permission" for k in reviewed_ahead_kinds(manifest)])
        for reason in reviewed_reasons(REVIEWED_POLICY, manifest):
            problem(f"{where}: {usages}: the reviewed privileged policy (official/{PRIVILEGED_POLICY}) "
                    f"does not admit it: {reason}")


REVIEWED_SOURCES = "reviewed-sources.json"
# The privileged plugins whose code is frozen, fixed here and not taken from
# the files the check reads: a pull request that drops a plugin from both
# privileged-policy.json and reviewed-sources.json still fails. Changing
# this list is a change of this checker, reviewed as tooling.
REVIEWED_PRIVILEGED_IDS = ("deckpilot.docker", "deckpilot.git", "deckpilot.projects", "deckpilot.scripts",
                           "deckpilot.workflows", "deckpilot.workspace")


def reviewed_files(directory):
    """The files of a privileged plugin its review covers: Cargo.toml,
    manifest.json, everything under src/, and a build.rs if there is one
    (never reviewed, so always a difference)."""
    names = [n for n in ("Cargo.toml", "manifest.json", "build.rs") if (directory / n).is_file()]
    src = directory / "src"
    if src.is_dir():
        names += [str(p.relative_to(directory)).replace("\\", "/") for p in src.rglob("*") if p.is_file()]
    return {n: hashlib.sha256((directory / n).read_bytes()).hexdigest() for n in sorted(names)}


def privileged_paths(root):
    """id -> (path, manifest version) of every plugin the reviewed
    privileged policy covers."""
    policy = load(root / PRIVILEGED_POLICY) or {}
    members = {e.get("id"): e.get("path") for e in (load(root / "plugins.json") or {}).get("plugins", [])}
    out = {}
    for entry in policy.get("plugins", []):
        pid = entry.get("id")
        path = members.get(pid)
        if path is None:
            problem(f"official/{PRIVILEGED_POLICY} covers {pid}, which is not a plugin of official/plugins.json")
            continue
        manifest = load(root / path / "manifest.json") or {}
        out[pid] = (path, manifest.get("version"))
    return out


def reviewed_sources_document(root):
    plugins = [{"id": pid, "path": path, "version": version, "files": reviewed_files(root / path)}
               for pid, (path, version) in sorted(privileged_paths(root).items())]
    return {"reviewedSourcesVersion": 1, "plugins": plugins}


def check_reviewed_sources(root):
    """official/reviewed-sources.json is exactly the privileged plugins'
    reviewed code as it is in the tree, for at least REVIEWED_PRIVILEGED_IDS."""
    covered = {e.get("id") for e in (load(root / PRIVILEGED_POLICY) or {}).get("plugins", []) if isinstance(e, dict)}
    for pid in REVIEWED_PRIVILEGED_IDS:
        if pid not in covered:
            problem(f"official/{PRIVILEGED_POLICY} does not cover {pid}, one of the privileged plugins "
                    "tools/check-official.py freezes (REVIEWED_PRIVILEGED_IDS)")
    frozen = load(root / REVIEWED_SOURCES)
    if frozen is None:
        return
    listed = {e.get("id") for e in frozen.get("plugins", []) if isinstance(e, dict)}
    for pid in REVIEWED_PRIVILEGED_IDS:
        if pid not in listed:
            problem(f"official/{REVIEWED_SOURCES} does not cover {pid}, one of the privileged plugins "
                    "tools/check-official.py freezes (REVIEWED_PRIVILEGED_IDS)")
    if frozen.get("reviewedSourcesVersion") != 1:
        problem(f"official/{REVIEWED_SOURCES}: reviewedSourcesVersion must be 1")
    want = {e["id"]: e for e in reviewed_sources_document(root)["plugins"]}
    have = {}
    for e in frozen.get("plugins", []):
        if not isinstance(e, dict) or not isinstance(e.get("id"), str):
            problem(f"official/{REVIEWED_SOURCES}: an entry without an id")
            continue
        if e["id"] in have:
            problem(f"official/{REVIEWED_SOURCES}: {e['id']} is listed twice")
        have[e["id"]] = e
    for pid in sorted(set(want) - set(have)):
        problem(f"official/{REVIEWED_SOURCES} does not cover {pid}, a plugin of the reviewed privileged policy")
    for pid in sorted(set(have) - set(want)):
        problem(f"official/{REVIEWED_SOURCES} covers {pid}, which the reviewed privileged policy does not")
    for pid in sorted(set(want) & set(have)):
        w, h = want[pid], have[pid]
        where = f"official/{w['path']}"
        for key in ("path", "version"):
            if h.get(key) != w[key]:
                problem(f"{where}: {key} {w[key]!r}, but official/{REVIEWED_SOURCES} reviewed {h.get(key)!r}")
        files = h.get("files") if isinstance(h.get("files"), dict) else {}
        for name in sorted(set(w["files"]) - set(files)):
            problem(f"{where}/{name} is not reviewed code (official/{REVIEWED_SOURCES}): a new file of a "
                    "privileged plugin is a reviewed change")
        for name in sorted(set(files) - set(w["files"])):
            problem(f"{where}/{name} is reviewed (official/{REVIEWED_SOURCES}) but missing")
        for name in sorted(set(files) & set(w["files"])):
            if files[name] != w["files"][name]:
                problem(f"{where}/{name} differs from its reviewed bytes (official/{REVIEWED_SOURCES}: "
                        f"sha256 {files[name]}, now {w['files'][name]})")


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--root" and sys.argv[3] in ("--reviewed-sources", "--print-reviewed-sources"):
        root = Path(sys.argv[2])
        if sys.argv[3] == "--print-reviewed-sources":
            print(json.dumps(reviewed_sources_document(root), indent=2))
            return 1 if problems else 0
        check_reviewed_sources(root)
        if problems:
            return 1
        print(f"official: the reviewed code of {len(privileged_paths(root))} privileged plugin(s) is unchanged "
              f"(official/{REVIEWED_SOURCES}): {', '.join(sorted(privileged_paths(root)))}")
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, type=Path)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--app-version", required=True)
    ap.add_argument("--plugin-api", required=True)
    ap.add_argument("--deckpilot", type=Path)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--release")
    ap.add_argument("--ahead", action="store_true")
    if sys.argv[1:] == ["--gate"]:
        print("open" if PRIVILEGED_GATE_OPEN else "closed")
        return 0
    args = ap.parse_args()
    root = args.root
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        problem(f"--commit {args.commit} is not a full commit")
        return 1

    global REVIEWED_POLICY
    REVIEWED_POLICY = load(root / PRIVILEGED_POLICY)
    for found in policy_problems(REVIEWED_POLICY) if REVIEWED_POLICY is not None else []:
        problem(f"official/{PRIVILEGED_POLICY}: {found}")
    if args.deckpilot:
        theirs = args.deckpilot / DECKPILOT_PRIVILEGED_POLICY
        if theirs.is_file():
            if not filecmp.cmp(root / PRIVILEGED_POLICY, theirs, shallow=False):
                problem(f"official/{PRIVILEGED_POLICY} is not byte-identical to DeckPilot's "
                        f"{DECKPILOT_PRIVILEGED_POLICY} at the pinned commit")
        elif PRIVILEGED_GATE_OPEN:
            problem(f"the pinned DeckPilot has no {DECKPILOT_PRIVILEGED_POLICY}: the gate cannot be open")
    check_reviewed_sources(root)
    policy = load(root / "plugins.json")
    cargo_text = (root / "Cargo.toml").read_text(encoding="utf-8")
    check_pins(root, args.commit)
    if policy is None:
        return 1
    if policy.get("officialVersion") != 1:
        problem("official/plugins.json: officialVersion must be 1")
    entries = [(e, "plugin") for e in policy.get("plugins", [])] + [(e, "fixture") for e in policy.get("fixtures", [])]
    listed = [e.get("path") for e, _ in entries]
    workspace = members(cargo_text)
    if workspace != sorted(workspace):
        problem("official/Cargo.toml: members must be sorted")
    for path in sorted(set(workspace) - set(listed)):
        problem(f"official/{path} is a workspace member but not in plugins.json")
    for path in sorted({p for p in listed if listed.count(p) > 1}):
        problem(f"official/plugins.json lists {path} twice")

    rows = []
    ahead_rows = []
    held_reasons = []
    ids = set()
    for entry, kind in entries:
        path = entry.get("path", "")
        where = f"official/{path}"
        if path not in workspace:
            problem(f"{where} is in plugins.json but not a workspace member")
        directory = root / path
        manifest = load(directory / "manifest.json")
        if manifest is None:
            continue
        for required in ("LICENSE", "Cargo.toml"):
            if not (directory / required).is_file():
                problem(f"{where}/{required} is missing")
        mid = manifest.get("id", "")
        if mid != entry.get("id"):
            problem(f"{where}: manifest id {mid} is not plugins.json's {entry.get('id')}")
        if mid in ids:
            problem(f"{mid} is listed twice")
        ids.add(mid)
        held = entry.get("held")
        host_api = entry.get("hostApi")
        ahead = False
        if host_api is not None:
            if kind != "plugin" or held is None or (AHEAD_OF_PIN.get(mid) or {}).get("api") != host_api:
                problem(f"{where}: `hostApi` is only for a held plugin of AHEAD_OF_PIN "
                        f"(tools/check-official.py), at exactly its level")
            elif api_ok(f"^{host_api}", args.plugin_api) and mid in BUNDLED_PLUGIN_IDS:
                problem(f"{where}: the pinned DeckPilot's plugin API {args.plugin_api} has {host_api} and it "
                        "bundles the plugin; remove `hostApi`, the plugin is then checked like any other")
            else:
                ahead = True
                ahead_rows.append((mid, host_api))
        declared_kinds = {p.get("kind") for p in manifest.get("permissions", []) if isinstance(p, dict)}
        # Keyed by id: once the pin reaches its API (and `hostApi` is
        # removed) the plugin still declares its own kinds.
        own = set(AHEAD_OF_PIN.get(mid, {}).get("kinds", ())) if kind == "plugin" else set()
        if (declared_kinds & AHEAD_ONLY_KINDS) - own:
            problem(f"{where}: declares {sorted((declared_kinds & AHEAD_ONLY_KINDS) - own)}, kinds only their own "
                    "plugin may declare while it is held ahead of the pin (AHEAD_OF_PIN)")
        if kind == "plugin" and mid not in BUNDLED_PLUGIN_IDS and not ahead:
            problem(f"{where}: {mid} is not a plugin DeckPilot bundles; only those are released from official/")
        if kind == "fixture" and (mid in BUNDLED_PLUGIN_IDS or not mid.startswith("deckpilot.")):
            problem(f"{where}: a fixture is a deckpilot.* id that DeckPilot does not bundle, not {mid}")
        if manifest.get("publisher", {}).get("id") != PUBLISHER:
            problem(f"{where}: publisher.id must be {PUBLISHER}")
        cargo = (directory / "Cargo.toml").read_text(encoding="utf-8") if (directory / "Cargo.toml").is_file() else ""
        package = toml_value(cargo, "name") or ""
        cargo_version = toml_value(cargo, "version")
        if cargo_version != manifest.get("version"):
            problem(f"{where}: Cargo.toml version {cargo_version} differs from manifest.json {manifest.get('version')}")
        engines = manifest.get("engines", {})
        if ahead:
            if engines.get("pluginApi") != f"^{host_api}":
                problem(f"{where}: engines.pluginApi must be ^{host_api} (its `hostApi`), not {engines.get('pluginApi')}")
            if not isinstance(engines.get("deckpilot"), str) or not engines["deckpilot"].strip():
                problem(f"{where}: engines.deckpilot is missing")
        elif not api_ok(engines.get("pluginApi"), args.plugin_api):
            problem(f"{where}: engines.pluginApi {engines.get('pluginApi')} is not satisfied by the pinned "
                    f"DeckPilot's plugin API {args.plugin_api}")
        if not ahead and not range_ok(engines.get("deckpilot", ""), args.app_version):
            problem(f"{where}: engines.deckpilot {engines.get('deckpilot')} does not accept the pinned "
                    f"DeckPilot {args.app_version}")
        if held is not None:
            if kind != "plugin" or not isinstance(held, str) or not held.strip():
                problem(f"{where}: `held` is a reason (text), for a plugin only")
            elif not privileged_usages(manifest) and not ahead_kinds(manifest) and not ahead:
                problem(f"{where}: held, but nothing holds it (no privileged usage); remove `held`")
            else:
                kind = "held"
                held_reasons.append((mid, manifest.get("version", ""), held.strip()))
        check_permissions(where, entry, manifest, held=kind == "held")
        if kind == "fixture" and args.deckpilot:
            theirs = args.deckpilot / "plugins/first-party/test-fixtures" / Path(path).name
            compare_tree(where, directory, theirs)
        if kind != "fixture" and args.deckpilot:
            # Only a plugin DeckPilot does not bundle yet may lack a contract;
            # a released one (deckpilot.projects) is always compared.
            # Held ahead, but this exact version already reviewed by the
            # pinned DeckPilot (deckpilot.scripts 0.1.0): its files are
            # exactly the reviewed ones.
            reviewed = args.deckpilot / REVIEWED / f"{mid}-{manifest.get('version', '')}"
            reviewed = reviewed if ahead and (reviewed / "manifest.json").is_file() else None
            # Held ahead without a contract at the pin: compared with the
            # reviewed files of its version if the pin has them, else only
            # a plugin the pin does not bundle may go uncompared.
            no_contract = not (args.deckpilot / CONTRACTS / mid / "manifest.json").is_file()
            # Named by the pin as official before its bundled release
            # (OFFICIAL_AHEAD_OF_BUNDLE), and unprivileged: no privileged
            # usage, no kind needing a policy entry (defence in depth: a
            # privileged plugin is always compared, and fails without its
            # contract or reviewed files).
            ahead_of_bundle = (mid in official_ahead_of_bundle(args.deckpilot) and not privileged_usages(manifest)
                               and not reviewed_ahead_kinds(manifest))
            # Released before DeckPilot bundles it (deckpilot.key-effects
            # 0.1.0): bundled id, no contract and no reviewed files of this
            # version, and ahead_of_bundle.
            first_release = (not ahead and kind == "plugin" and no_contract and mid in BUNDLED_PLUGIN_IDS
                             and ahead_of_bundle
                             and not (contract_of(args.deckpilot, mid, manifest) / "manifest.json").is_file())
            if ahead and no_contract and (mid not in BUNDLED_PLUGIN_IDS or reviewed is not None or ahead_of_bundle):
                if reviewed is None:
                    print(f"{where}: held ahead of the pin (plugin API {host_api}); the pinned DeckPilot has no "
                          "contract for it yet", file=sys.stderr)
            elif first_release:
                print(f"{where}: official ahead of its bundled release (the pinned DeckPilot's "
                      "OFFICIAL_AHEAD_OF_BUNDLE); no contract to compare its first release with yet",
                      file=sys.stderr)
            else:
                theirs = ahead_base(args.deckpilot, mid, manifest) if ahead else contract_of(args.deckpilot, mid, manifest)
                compare_contract(where, directory, manifest, theirs, ahead_api=host_api if ahead else None)
            if reviewed is not None:
                compare_contract(where, directory, manifest, reviewed)
            # The reviewed C code of that version (DeckPilot's
            # vendored-c.json): official/Cargo.lock names exactly its crates.
            # Required for a plugin that links reviewed C code
            # (VENDORED_C_IDS) unless it is held ahead at a version the pin
            # has not reviewed (never released so): from its reviewed files,
            # else from its contract.
            records = [args.deckpilot / REVIEWED / f"{mid}-{manifest.get('version', '')}" / VENDORED_C,
                       args.deckpilot / CONTRACTS / mid / VENDORED_C]
            record = next((r for r in records if r.is_file()), None)
            if record is not None:
                check_vendored_c(where, root / "Cargo.lock", load(record))
            elif mid in VENDORED_C_IDS and (not ahead or reviewed is not None):
                problem(f"{where}: the pinned DeckPilot keeps no {VENDORED_C} for {mid} "
                        f"{manifest.get('version')} (its reviewed files or contract): the C code it links is "
                        "reviewed code, and its release is compared with that record")
        rows.append((path, mid, manifest.get("version", ""), package, kind))

    if args.release is not None:
        released = {mid for (_, mid, _, _, kind) in rows if kind == "plugin"}
        if args.release not in released:
            problem(f"{args.release} is not a released official plugin (plugins.json `plugins`)")

    if problems:
        return 1
    if args.ahead:
        for mid, api in ahead_rows:
            print(f"{mid} {api}")
        return 0
    if args.list:
        for row in rows:
            print(" ".join(row))
    else:
        print(f"official: {len(rows)} member(s) checked, SDK pinned to {args.commit[:12]}")
        for mid, version, reason in held_reasons:
            print(f"held: {mid} {version}: {reason}")
    return 0


# Fields a moved plugin's manifest may change: its version (the bundled
# release's or a newer one, official/README.md) and where its source lives.
MOVED_FIELDS = ("version", "repository")
# Where the pinned DeckPilot keeps the contract of each bundled release:
# its files but the module (DeckPilot #392).
CONTRACTS = Path("plugins/first-party/contracts")
# A version DeckPilot's privileged policy reviewed before its release is
# locked: its files but the module, shaped like a contract, at the pin.
REVIEWED = Path("crates/deckpilot-plugin-registry/publisher/reviewed")
# Where the pinned DeckPilot lists the bundled ids (BUNDLED_PLUGIN_IDS) and,
# since #656, OFFICIAL_AHEAD_OF_BUNDLE: the ids official before bundled.json
# lists them, so before DeckPilot has their contract.
BUNDLED_RS = Path("crates/deckpilot-plugin-bundled/src/lib.rs")


# OFFICIAL_AHEAD_OF_BUNDLE is read line by line, in exactly the forms
# rustfmt writes it, never lexed: a line naming it is a `//` comment line or
# the one definition, on one line (`&["deckpilot.a", "deckpilot.b"];`, or
# `&[];`) or opening a list (`&[`) whose lines up to `];` are each one
# `"deckpilot.<name>",`, a blank line or a `//` comment line. No block
# comment marker (`/*`, `*/`) may appear outside a `//` comment line: a
# block comment could hide what the lines say. Nor may the file pull code
# from elsewhere where a definition of the same name could live (the word
# `include` at all, so `include ! (`, `include!{` and a renamed
# `use core::include as inc;` too, but not `include_bytes!`/`include_str!`;
# a glob `use …::*`; an inline `mod <name> {`), and the definition follows
# a finished item: the nearest line above it that is not blank or a `//`
# comment ends in `;` or `}` (so no attribute, `#[cfg(...)]` could compile
# it out).
#
# Accepted residual risk: reading text cannot see code that build.rs
# generates, a module moved by `#[path]`, a proc macro's output or a
# `macro_rules!` defined in another module that expands to a definition.
# Each would have to land on DeckPilot's main through its review;
# DeckPilot's own test (OFFICIAL_AHEAD_OF_BUNDLE against bundled.json) and
# the contract comparison of every bundled plugin once DeckPilot bundles it
# cover them, and a privileged plugin is never spared the comparison here.
AHEAD_OF_BUNDLE_NAME = "OFFICIAL_AHEAD_OF_BUNDLE"
AHEAD_OF_BUNDLE_ID = r'"deckpilot\.[a-z0-9]+(?:-[a-z0-9]+)*"'
AHEAD_OF_BUNDLE_HEAD = r"pub const OFFICIAL_AHEAD_OF_BUNDLE: &\[&str\] = &\["
AHEAD_OF_BUNDLE_ONE_LINE = re.compile(rf"{AHEAD_OF_BUNDLE_HEAD}((?:{AHEAD_OF_BUNDLE_ID}(?:, {AHEAD_OF_BUNDLE_ID})*)?)\];")
AHEAD_OF_BUNDLE_OPEN = re.compile(rf"{AHEAD_OF_BUNDLE_HEAD}")
AHEAD_OF_BUNDLE_ENTRY = re.compile(rf"\s*({AHEAD_OF_BUNDLE_ID}),\s*")
RUST_COMMENT_LINE = re.compile(r"\s*//.*")


@functools.lru_cache(maxsize=None)
def official_ahead_of_bundle(deckpilot):
    """DeckPilot's OFFICIAL_AHEAD_OF_BUNDLE at the pin (empty at a pin
    before it existed): read from the checkout, never mirrored here, so a
    plugin goes uncompared only while the pinned DeckPilot itself says it
    has no bundled release of it. Read strictly, line by line, failing
    closed: any line naming it that is neither a `//` comment line nor its
    one definition, a second definition, a block comment marker anywhere
    outside a `//` comment line, or a line of the list that is not one id,
    blank or a comment gives the empty list (every plugin is then
    compared with its contract), with a note saying why."""
    path = deckpilot / BUNDLED_RS
    if not path.is_file():
        return frozenset()
    lines = path.read_text(encoding="utf-8").split("\n")

    def unreadable(why):
        print(f"note: {BUNDLED_RS}: {AHEAD_OF_BUNDLE_NAME} at the pin cannot be read strictly ({why}); "
              "it is taken as empty, so every bundled plugin is compared with its contract", file=sys.stderr)
        return frozenset()

    code = [(n, line) for n, line in enumerate(lines) if not RUST_COMMENT_LINE.fullmatch(line)]
    named = [n for n, line in code if AHEAD_OF_BUNDLE_NAME in line]
    if not named:
        return frozenset()
    joined = "\n".join(line for _, line in code)
    if re.search(r"\binclude\b", joined):
        return unreadable("the file names include (include!, or a use of it)")
    if re.search(r"\bmod\s+(?:r#)?\w+\s*\{", joined):
        return unreadable("the file has an inline mod <name> {")
    if re.search(r"\buse\b[^;]*\*", joined):
        return unreadable("the file has a glob use (…::*)")
    blocks = [n for n, line in code if "/*" in line or "*/" in line]
    if blocks:
        lines_at = ", ".join(str(n + 1) for n in blocks)
        return unreadable(f"a block comment marker outside a // comment line, line(s) {lines_at}")
    if len(named) > 1:
        return unreadable(f"lines {', '.join(str(n + 1) for n in named)} name it outside a // comment line")
    at = named[0]
    above = next((line for line in reversed(lines[:at]) if line.strip() and not RUST_COMMENT_LINE.fullmatch(line)), "")
    if above.lstrip().startswith("#["):
        return unreadable(f"its definition on line {at + 1} has an attribute")
    if above and not above.rstrip().endswith((";", "}")):
        return unreadable(f"the code line above its definition on line {at + 1} does not end in ; or }}")
    one_line = AHEAD_OF_BUNDLE_ONE_LINE.fullmatch(lines[at])
    if one_line is not None:
        return frozenset(re.findall(r'"([^"]+)"', one_line.group(1)))
    if not AHEAD_OF_BUNDLE_OPEN.fullmatch(lines[at]):
        return unreadable(f"line {at + 1} is not its definition in rustfmt's form")
    ids = []
    for n in range(at + 1, len(lines)):
        line = lines[n]
        if line.strip() == "];":
            return frozenset(ids)
        entry = AHEAD_OF_BUNDLE_ENTRY.fullmatch(line)
        if entry is not None:
            ids.append(entry.group(1)[1:-1])
        elif line.strip() and not RUST_COMMENT_LINE.fullmatch(line):
            return unreadable(f"line {n + 1} is not one \"deckpilot.<name>\", entry, blank or a // comment")
    return unreadable("its list has no closing ];")


# The record of the third-party C code a reviewed version links
# (deckpilot.scripts 0.1.0: QuickJS-NG through rquickjs-sys, with its
# vendored wasi-libc libc.a), kept with its reviewed files at the pin.
VENDORED_C = "vendored-c.json"
# The plugins that link third-party C code, fixed here: each needs that
# record (changing this is a change of this checker, reviewed as tooling).
VENDORED_C_IDS = frozenset({"deckpilot.scripts"})


def check_vendored_c(where, lock, record):
    """Cargo.lock locks each crate of the record at exactly its version and
    checksum (the crate's bytes, so also the C sources and the libc.a it
    vendors), once."""
    rq = (record or {}).get("rquickjs") if isinstance(record, dict) else None
    crates = rq.get("crates") if isinstance(rq, dict) else None
    if not isinstance(crates, dict) or not crates or not isinstance(rq.get("version"), str):
        problem(f"{where}: DeckPilot's {VENDORED_C} at the pin names no crates")
        return
    import tomllib  # Python 3.11+, only here: importers of this checker need not have it
    try:
        packages = tomllib.loads(lock.read_text(encoding="utf-8")).get("package", [])
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as err:
        problem(f"{where}: official/Cargo.lock cannot be read as TOML: {err}")
        return
    packages = [p for p in packages if isinstance(p, dict)] if isinstance(packages, list) else []
    for name, checksum in sorted(crates.items()):
        locked = [p for p in packages if p.get("name") == name]
        if [(p.get("version"), p.get("source"), p.get("checksum")) for p in locked] != \
                [(rq["version"], "registry+https://github.com/rust-lang/crates.io-index", checksum)]:
            problem(f"{where}: official/Cargo.lock locks {name} as "
                    f"{[(p.get('version'), p.get('checksum')) for p in locked]}, but the reviewed C code "
                    f"({VENDORED_C} at the pin) is exactly {name} {rq['version']} with checksum {checksum}")


def contract_of(deckpilot, mid, manifest):
    """What a plugin not held ahead of the pin is compared with: the files
    DeckPilot reviewed for exactly this version before its release
    (REVIEWED/<id>-<version>/, compared like a contract of that version:
    deckpilot.projects 0.2.0 while DeckPilot bundles 0.1.1), else the
    contract of the release DeckPilot bundles. A plugin held ahead is always
    compared with the bundled release's contract (compare_contract with
    `ahead_api`)."""
    reviewed = deckpilot / REVIEWED / f"{mid}-{manifest.get('version', '')}"
    if (reviewed / "manifest.json").is_file():
        return reviewed
    return deckpilot / CONTRACTS / mid


def ahead_base(deckpilot, mid, manifest):
    """What a plugin held ahead of the pin is compared with: of the files
    the pinned DeckPilot has of it (the bundled release's contract,
    CONTRACTS/<id>, and the versions its privileged policy reviewed before
    their release, REVIEWED/<id>-<version>), the newest version older than
    ours (deckpilot.projects 0.3.0 at a pin that bundles 0.1.1 and reviewed
    0.2.0: 0.2.0); the contract when none is older (and the version check
    then fails)."""
    ours = version_key(manifest.get("version", ""))
    contract = deckpilot / CONTRACTS / mid
    candidates = [contract] + sorted((deckpilot / REVIEWED).glob(f"{mid}-*")) if (deckpilot / REVIEWED).is_dir() else [contract]
    best, best_version = contract, None
    for directory in candidates:
        found = load(directory / "manifest.json") if (directory / "manifest.json").is_file() else None
        if not isinstance(found, dict) or found.get("id") != mid:
            continue
        version = version_key(found.get("version", ""))
        if version is None or ours is None or version >= ours:
            continue
        if best_version is None or version > best_version:
            best, best_version = directory, version
    return best


def flat_strings(doc, prefix="", out=None, collisions=None):
    """A locale file as {dotted key: value}, objects walked. A dotted key
    reached twice (`{"a": {"b": x}, "a.b": y}`) is recorded in `collisions`
    (and the first value kept), never silently merged."""
    out = {} if out is None else out
    if isinstance(doc, dict):
        for k, v in doc.items():
            flat_strings(v, f"{prefix}.{k}" if prefix else k, out, collisions)
    elif prefix in out:
        if collisions is not None:
            collisions.append(prefix)
    else:
        out[prefix] = doc
    return out


# The fields of a variable an ahead plugin may append: exactly these, so no
# `sensitive`, `deprecated` or other field rides along.
APPENDED_VARIABLE_FIELDS = frozenset({"id", "name", "description", "valueType", "scope", "requires", "source"})


def ahead_additions(where, manifest, original, api):
    """What a plugin held ahead of the pin at `api` adds to the files of its
    last release (`original`, ahead_base): `contributes.variables` must be
    the base's list, unchanged and in order, then only variables of a host
    source of exactly that level (with its value type, scope `project`,
    `requires` ["project"], exactly APPENDED_VARIABLE_FIELDS, each source
    once); the additions of AHEAD_ADDITIONS[api] (appended_actions,
    appended_error_codes, widened_resources). Returns the locale keys those
    additions name (`t:`), the only keys the locales may add; every other
    difference is a problem."""
    allowed = AHEAD_ADDITIONS.get(api, {})
    contributes = manifest.get("contributes") if isinstance(manifest.get("contributes"), dict) else {}
    theirs = original.get("contributes") if isinstance(original.get("contributes"), dict) else {}
    may_differ = {"variables"} | ({"actions"} if allowed.get("actions") else set()) \
        | ({"errorCodes"} if allowed.get("errorCodes") else set())
    for key in sorted(set(contributes) | set(theirs)):
        if key not in may_differ and not strict_equal(contributes.get(key), theirs.get(key)):
            problem(f"{where}/manifest.json: `contributes.{key}` differs from DeckPilot's contract at the "
                    f"pinned commit; held ahead of the pin (plugin API {api}), it may only append variables "
                    f"of the host sources of {api}" + (", the actions and error codes of " + api if allowed else ""))
    keys = appended_variables(where, contributes, theirs, api)
    if allowed.get("actions"):
        keys |= appended_actions(where, contributes, theirs, api, allowed["actions"])
    if allowed.get("errorCodes"):
        keys |= appended_error_codes(where, contributes, theirs, api, allowed["errorCodes"])
    keys |= widened_resources(where, manifest, original, api, allowed.get("resourcesOpen"))
    return keys


def appended_variables(where, contributes, theirs, api):
    """The variables appended to the base's, each of a host source of
    exactly `api`; returns the locale keys they name."""
    ours_vars = contributes.get("variables") or []
    base = theirs.get("variables") or []
    if not isinstance(ours_vars, list) or not isinstance(base, list) or len(ours_vars) < len(base) \
            or not strict_equal(ours_vars[:len(base)], base):
        problem(f"{where}/manifest.json: `contributes.variables` does not begin with DeckPilot's contract "
                "unchanged and in order; a variable of the release is never changed, removed or moved")
        return set()
    keys = set()
    seen = {v.get("source") for v in base if isinstance(v, dict)}
    for i, v in enumerate(ours_vars[len(base):], start=len(base)):
        at = f"{where}/manifest.json: contributes.variables[{i}]"
        source = v.get("source") if isinstance(v, dict) else None
        level, value_type = HOST_SOURCES.get(source, (None, None))
        if level != api:
            problem(f"{at}: appended without a host source of plugin API {api} (it has {source!r}); held "
                    f"ahead of the pin, only the variables of {api}'s host sources may be added")
            continue
        if set(v) != APPENDED_VARIABLE_FIELDS:
            problem(f"{at}: fields {sorted(v)}; an appended variable has exactly "
                    f"{sorted(APPENDED_VARIABLE_FIELDS)} (no `sensitive`, `deprecated` or other field)")
        if source in seen:
            problem(f"{at}: `{source}` is declared twice; each host source is appended at most once")
        seen.add(source)
        if not strict_equal(v.get("valueType"), value_type):
            problem(f"{at}: `{source}` takes exactly the value type {json.dumps(value_type)}")
        if v.get("scope") != "project":
            problem(f"{at}: `{source}` is a project value: its scope is `project`")
        if not strict_equal(v.get("requires"), ["project"]):
            problem(f"{at}: `{source}` requires exactly [\"project\"]")
        for field in ("name", "description"):
            text = v.get(field)
            if isinstance(text, str) and text.startswith("t:"):
                keys.add(text[2:])
    return keys


def t_keys(value):
    """Every `t:` text anywhere in a JSON value, as locale keys."""
    if isinstance(value, dict):
        return set().union(*(t_keys(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(t_keys(v) for v in value)) if value else set()
    return {value[2:]} if isinstance(value, str) and value.startswith("t:") else set()


def appended_actions(where, contributes, theirs, api, ids):
    """The actions appended to the base's: the base's list unchanged and in
    order, then only actions of `ids` (each once), none with a privileged
    usage (`node.changesContext`, a `resource` parameter): an action of a
    newer plugin API widens nothing the privileged policy reviews. Returns
    the locale keys they name."""
    ours = contributes.get("actions") or []
    base = theirs.get("actions") or []
    if not isinstance(ours, list) or not isinstance(base, list) or len(ours) < len(base) \
            or not strict_equal(ours[:len(base)], base):
        problem(f"{where}/manifest.json: `contributes.actions` does not begin with DeckPilot's contract "
                "unchanged and in order; an action of the release is never changed, removed or moved")
        return set()
    keys, seen = set(), {a.get("id") for a in base if isinstance(a, dict)}
    for i, action in enumerate(ours[len(base):], start=len(base)):
        at = f"{where}/manifest.json: contributes.actions[{i}]"
        aid = action.get("id") if isinstance(action, dict) else None
        if aid not in ids:
            problem(f"{at}: `{aid}` is appended, but held ahead of the pin (plugin API {api}) only "
                    f"{sorted(ids)} may be")
            continue
        if aid in seen:
            problem(f"{at}: `{aid}` is declared twice")
        seen.add(aid)
        usages = [path for path, _ in privileged_usages({"contributes": {"actions": [action]}})]
        if usages:
            problem(f"{at}: `{aid}` has a privileged usage ({', '.join(usages)}); an appended action has none")
        if aid in ACTION_SHAPES and not strict_equal(shape_of(action), ACTION_SHAPES[aid]):
            problem(f"{at}: `{aid}` is not its reviewed shape (ACTION_SHAPES: exactly these parameters, outputs "
                    "and node fields, only its texts free)")
        keys |= t_keys(action)
    return keys


def appended_error_codes(where, contributes, theirs, api, codes):
    """The error codes added to the base's: the base's unchanged, plus only
    `codes`, each `t:errors.<code>`. Returns the locale keys they name."""
    ours = contributes.get("errorCodes") or {}
    base = theirs.get("errorCodes") or {}
    if not isinstance(ours, dict) or not isinstance(base, dict):
        problem(f"{where}/manifest.json: `contributes.errorCodes` is not an object")
        return set()
    for code in sorted(base):
        if code not in ours or not strict_equal(ours[code], base[code]):
            problem(f"{where}/manifest.json: contributes.errorCodes.{code} differs from DeckPilot's contract "
                    "(an error code of the release is never changed or removed)")
    keys = set()
    for code in sorted(set(ours) - set(base)):
        if code not in codes:
            problem(f"{where}/manifest.json: contributes.errorCodes.{code} is added, but held ahead of the pin "
                    f"(plugin API {api}) only {sorted(codes)} may be")
        elif ours[code] != f"t:errors.{code}":
            problem(f"{where}/manifest.json: contributes.errorCodes.{code} is `t:errors.{code}`")
        else:
            keys.add(f"errors.{code}")
    return keys


def widened_resources(where, manifest, original, api, allowed):
    """`permissions`: the base's, but at a level that allows it (`allowed`:
    the level's justification key), its `resources` permission may add
    `open: true`, and then names exactly that justification, `t:<allowed>`
    (compare_ahead_locales requires the key in no locale of the base and
    in every locale of ours; the base's text stays, unchanged). Returns
    that key."""
    ours, base = manifest.get("permissions"), original.get("permissions")
    if strict_equal(ours, base):
        return set()
    def fail():
        problem(f"{where}/manifest.json: `permissions` differs from DeckPilot's contract at the pinned commit"
                + (f"; held ahead of the pin (plugin API {api}), only `open` may be added to `resources`"
                   if allowed else ""))
        return set()
    if not allowed or not isinstance(ours, list) or not isinstance(base, list) or len(ours) != len(base):
        return fail()
    keys = set()
    for mine, theirs in zip(ours, base):
        if strict_equal(mine, theirs):
            continue
        if not isinstance(mine, dict) or not isinstance(theirs, dict) or theirs.get("kind") != "resources" \
                or "open" in theirs or mine.get("open") is not True:
            return fail()
        rest = {k: v for k, v in mine.items() if k not in ("open", "justification")}
        if not strict_equal(rest, {k: v for k, v in theirs.items() if k != "justification"}):
            return fail()
        if mine.get("justification") != f"t:{allowed}" or theirs.get("justification") == f"t:{allowed}":
            problem(f"{where}/manifest.json: the `resources` permission adds `open`, so its justification is "
                    f"exactly the new text `t:{allowed}` (what the consent shows for opening), not "
                    f"{mine.get('justification')!r}")
            return set()
        keys.add(allowed)
    return keys


def compare_ahead_locales(where, ours, theirs, added, messages=False, fresh=frozenset()):
    """The locales of a plugin held ahead of the pin: the same files as the
    base; every key of the base with the same value; new keys only those
    its additions name and, with `messages`, `messages.*` texts of the
    module; the keys of `fresh` in no locale of the base."""
    def names(base):
        return sorted(str(p.relative_to(base)) for p in base.rglob("*")) if base.is_dir() else []
    a, b = names(ours / "locales"), names(theirs / "locales")
    for side, base, found in (("", ours, a), ("DeckPilot's ", theirs, b)):
        nested = [n for n in found if not (base / "locales" / n).is_file() or "/" in n]
        if nested:
            problem(f"{where}/locales: {side}locales/ holds {nested}; only files, no subdirectory")
            return
    if a != b:
        problem(f"{where}/locales: files differ from DeckPilot's: {sorted(set(a) ^ set(b))}")
        return
    for name in a:
        mine, original = load(ours / "locales" / name), load(theirs / "locales" / name)
        if mine is None or original is None:
            continue
        collisions = []
        mine = flat_strings(mine, collisions=collisions)
        original = flat_strings(original, collisions=collisions)
        if collisions:
            problem(f"{where}/locales/{name}: the keys {sorted(set(collisions))} are reached twice (a dotted "
                    "key and a nested one); a locale key is named once")
            continue
        for key in sorted(original):
            if key not in mine or not strict_equal(mine[key], original[key]):
                problem(f"{where}/locales/{name}: `{key}` differs from DeckPilot's at the pinned commit (an "
                        "existing text is never changed or removed)")
        for key in sorted(set(mine) - set(original)):
            if key not in added and not (messages and key.startswith("messages.")):
                problem(f"{where}/locales/{name}: `{key}` is added, but no addition names it; held "
                        "ahead of the pin, the locales only add the texts of the additions")
        for key in sorted(added - set(mine)):
            problem(f"{where}/locales/{name}: `{key}`, a text of an addition, is missing")
        for key in sorted(set(fresh) & set(original)):
            problem(f"{where}/locales/{name}: `{key}` is DeckPilot's already; a widened permission names a new text")


def compare_contract(where, ours, manifest, theirs, ahead_api=None):
    """A moved plugin keeps the contract of the release DeckPilot bundles.

    `ahead_api` (a plugin held ahead of the pin at that level whose release
    DeckPilot bundles): `engines.pluginApi` and `engines.deckpilot` may
    differ, `version` must be newer, and
    the only other differences are the additions of that API level
    (ahead_additions, compare_ahead_locales)."""
    if not (theirs / "manifest.json").is_file():
        problem(f"{where}: the pinned DeckPilot has no contract {CONTRACTS}/{theirs.name}/manifest.json; "
                "every official plugin is compared with the release DeckPilot bundles")
        return
    original = load(theirs / "manifest.json")
    if original is None:
        return
    ours_v, theirs_v = version_key(manifest.get("version", "")), version_key(original.get("version", ""))
    if ours_v is None or theirs_v is None or ours_v < theirs_v:
        problem(f"{where}/manifest.json: version {manifest.get('version')} is older than DeckPilot's contract "
                f"{original.get('version')} (the bundled release); a source here is that release or a newer one")
    elif ahead_api is not None and ours_v == theirs_v:
        problem(f"{where}/manifest.json: version {manifest.get('version')} is DeckPilot's contract's; held ahead "
                f"of the pin (plugin API {ahead_api}), it is a newer version")
    moved = MOVED_FIELDS if ahead_api is None else (*MOVED_FIELDS, "engines", "contributes", "permissions")
    for key in sorted(set(manifest) | set(original)):
        if key not in moved and not strict_equal(manifest.get(key), original.get(key)):
            problem(f"{where}/manifest.json: `{key}` differs from DeckPilot's {theirs.name} at the pinned "
                    "commit; ids, actions, settings, permissions and views are its contract")
    if ahead_api is not None:
        # Only the host the plugin needs may change: engines.pluginApi and
        # engines.deckpilot. engines.sdk and every other key stay the contract's.
        def rest(engines):
            return {k: v for k, v in engines.items() if k not in ("pluginApi", "deckpilot")} \
                if isinstance(engines, dict) else engines
        if not strict_equal(rest(manifest.get("engines")), rest(original.get("engines"))):
            problem(f"{where}/manifest.json: `engines` differs from DeckPilot's {theirs.name} at the pinned "
                    "commit beyond `pluginApi` and `deckpilot`")
    added = ahead_additions(where, manifest, original, ahead_api) if ahead_api is not None else set()
    if ahead_api is not None:
        level = AHEAD_ADDITIONS.get(ahead_api, {})
        compare_ahead_locales(where, ours, theirs, added, messages=bool(level.get("messages")),
                              fresh={level["resourcesOpen"]} & added if level.get("resourcesOpen") else set())

    def files(base):
        return sorted(str(p.relative_to(base)) for p in base.rglob("*") if p.is_file()) if base.is_dir() else []

    for sub in ("locales", "assets") if ahead_api is None else ("assets",):
        a, b = ours / sub, theirs / sub
        if files(a) != files(b):
            problem(f"{where}/{sub}: files differ from DeckPilot's: {sorted(set(files(a)) ^ set(files(b)))}")
            continue
        for rel in files(a):
            if not filecmp.cmp(a / rel, b / rel, shallow=False):
                problem(f"{where}/{sub}/{rel} differs from DeckPilot's at the pinned commit")
    if not (ours / "LICENSE").is_file() or not (theirs / "LICENSE").is_file() or \
            not filecmp.cmp(ours / "LICENSE", theirs / "LICENSE", shallow=False):
        problem(f"{where}/LICENSE differs from DeckPilot's contract at the pinned commit")


def compare_tree(where, ours, theirs):
    if not theirs.is_dir():
        problem(f"{where}: DeckPilot has no {theirs}")
        return
    def files(base):
        return sorted(str(p.relative_to(base)) for p in base.rglob("*") if p.is_file())
    a, b = files(ours), files(theirs)
    if a != b:
        problem(f"{where}: files differ from DeckPilot's: {sorted(set(a) ^ set(b))}")
        return
    for rel in a:
        if rel == "Cargo.toml":
            continue
        if not filecmp.cmp(ours / rel, theirs / rel, shallow=False):
            problem(f"{where}/{rel} differs from DeckPilot's at the pinned commit")


if __name__ == "__main__":
    sys.exit(main())
