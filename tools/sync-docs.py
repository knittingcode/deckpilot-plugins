#!/usr/bin/env python3
"""Published facts in the documentation and the website, generated from
their sources (stdlib only; run with python3 -I). See docs/publishing.md,
"What the documentation and the website may state".

    sync-docs.py deckpilot-releases [--git DIR]   (network: GitHub API, git)
    sync-docs.py official-releases                (network: GitHub API)
    sync-docs.py write
    sync-docs.py check

No prose states a DeckPilot version, a plugin API level or a plugin set by
hand. They come from these sources, and only through this tool:

* website/src/data/deckpilot.json (generated, committed): DeckPilot's
  published GitHub Releases that can install plugins, each with its date and
  the plugin API it provides, read from the release's tag with git (the
  `[workspace.package]` version of Cargo.toml, which must equal the tag,
  and the agent's `PLUGIN_API` constant, apps/agent/src/plugins/service.rs,
  resolved through crates/deckpilot-plugin-manifest when it names a
  constant there). Only releases at or below the pin (tools/deckpilot.env
  DECKPILOT_VERSION) are recorded: this repository's tooling is checked
  against the pin. Also the bundled plugin ids with their English and
  Polish names (tools/check-official.py BUNDLED_PLUGIN_IDS, the names of
  official/<name>/manifest.json and its locales) and the first DeckPilot
  that installs an official plugin from a registry
  (tools/official-entry.py OFFICIAL_REGISTRY_MIN_HOST).
  `deckpilot-releases` rewrites the releases; `write` the rest.
* official/releases.json (generated, committed): every published GitHub
  Release of an official plugin (official/plugins.json), its tag commit,
  its package and its publisher signatures by key id (read from each
  .minisig, which must equal the key id in the file name). Nothing that is
  not a published release is in it, so nothing derived from it presents an
  unreleased version as available. official-entry.py matrix reads it.
* Markdown facts: `<!--fact:NAME-->value<!--/fact-->` anywhere in a
  tracked .md file. `write` replaces each value with the fact's current
  value (FACTS below); `check` fails when one differs or a name is unknown.
  The markers are HTML comments, invisible on GitHub and on the website.

`check` (offline) fails when a fact, deckpilot.json or the marketplace
release records disagree with their sources; tools/check-docs.py runs it
with the prose rules.
"""

import argparse
import base64
import binascii
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "website/src/data/deckpilot.json"
OFFICIAL_RELEASES = ROOT / "official/releases.json"
WORK = ROOT / ".work"
PLUGINS_REPOSITORY = "knittingcode/deckpilot-plugins"
APP_RELEASE = "https://github.com/knittingcode/deckpilot/releases/tag/v{version}"
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([0-9A-Za-z.-]+))?")
API = re.compile(r"[1-9][0-9]*\.(0|[1-9][0-9]*)")
SHA = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
KEY_ID = re.compile(r"[0-9A-F]{16}")
FACT = re.compile(r"<!--fact:([a-z0-9.-]+)-->(.*?)<!--/fact-->", re.S)
SERVICE = "apps/agent/src/plugins/service.rs"
# The first DeckPilot release whose installers include the plugin host (its
# release builds enable the `plugins` feature; earlier tags have the
# PLUGIN_API constant in the source but ship without it). History, fixed.
FIRST_PLUGIN_RELEASE = "0.7.0"
MANIFEST_CRATE = "crates/deckpilot-plugin-manifest/src"
SDK_LIB = "plugins/runtime/guest/plugin-sdk/src/lib.rs"


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ENTRY = _module("official_entry", "tools/official-entry.py")
RULES = ENTRY.RULES
KEYID = ENTRY.KEYID


class Problem(Exception):
    pass


def env():
    return dict(re.findall(r"^([A-Z_]+)=(\S+)$", (ROOT / "tools/deckpilot.env").read_text(), re.M))


def load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Problem(f"{path}: {e}") from None


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def semver(text):
    m = VERSION.fullmatch(text or "")
    if not m:
        raise Problem(f"{text!r} is not a version")
    pre = m.group(4)
    # A pre-release sorts before its release.
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0 if pre else 1, pre or "")


def rel(path):
    return str(Path(path).relative_to(ROOT))


# ------------------------------------------------------------ DeckPilot releases

def git(gitdir, *args, check=True):
    p = subprocess.run(["git", "--git-dir", str(gitdir), *args], capture_output=True, text=True)
    if check and p.returncode != 0:
        raise Problem(f"git {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout if p.returncode == 0 else None


def gh_json(path):
    p = subprocess.run(["gh", "api", "--paginate", "--slurp", path], capture_output=True, text=True)
    if p.returncode != 0:
        raise Problem(f"gh api {path}: {p.stderr.strip()}")
    pages = json.loads(p.stdout)
    return [item for page in pages for item in (page if isinstance(page, list) else [page])]


def workspace_version(cargo_toml):
    m = re.search(r"^\[workspace\.package\]\s*$(.*?)^\[", cargo_toml + "\n[", re.M | re.S)
    v = re.search(r'^version\s*=\s*"([^"]+)"', m.group(1), re.M) if m else None
    return v.group(1) if v else None


def plugin_api(gitdir, tag):
    """The agent's PLUGIN_API at TAG as `MAJOR.MINOR`, or None (no plugin host)."""
    service = git(gitdir, "show", f"{tag}:{SERVICE}", check=False)
    if service is None:
        return None
    m = re.search(r"^\s*(?:pub(?:\([a-z]+\))?\s+)?const PLUGIN_API: ApiLevel = ([^;]+);", service, re.M)
    if not m:
        return None
    expr = m.group(1).strip()
    lit = re.fullmatch(r"ApiLevel::new\((\d+),\s*(\d+)\)", expr)
    if lit:
        return f"{lit.group(1)}.{lit.group(2)}"
    name = re.fullmatch(r"(?:deckpilot_plugin_manifest|crate)::([A-Z0-9_]+)", expr)
    if not name:
        raise Problem(f"{tag}: PLUGIN_API = {expr}: neither ApiLevel::new nor a deckpilot_plugin_manifest constant")
    files = git(gitdir, "ls-tree", "-r", "--name-only", tag, "--", MANIFEST_CRATE).split()
    # Every `pub const NAME: ApiLevel = EXPR;` of the manifest crate: EXPR is a
    # literal or another such constant (`PROVIDED_API = KEY_EFFECTS_API`,
    # DeckPilot #737), possibly path-qualified within the crate.
    defs = {}
    for path in files:
        if not path.endswith(".rs"):
            continue
        text = git(gitdir, "show", f"{tag}:{path}")
        for const, expr in re.findall(r"^\s*pub const ([A-Z0-9_]+): ApiLevel =\s*([^;]+);", text, re.M):
            defs.setdefault(const, set()).add(" ".join(expr.split()))

    def level(const, seen=()):
        if const in seen:
            raise Problem(f"{tag}: {const} is defined in terms of itself in {MANIFEST_CRATE}")
        exprs = defs.get(const, set())
        if len(exprs) != 1:
            raise Problem(f"{tag}: {name.group(1)} resolves to {sorted(exprs) or 'nothing'} in {MANIFEST_CRATE}"
                          + (f" (through {const})" if const != name.group(1) else ""))
        expr = next(iter(exprs))
        lit = re.fullmatch(r"ApiLevel::new\((\d+),\s*(\d+)\)", expr)
        if lit:
            return f"{lit.group(1)}.{lit.group(2)}"
        alias = re.fullmatch(r"(?:(?:crate|self|super|[a-z_][a-z0-9_]*)::)*([A-Z0-9_]+)", expr)
        if not alias:
            raise Problem(f"{tag}: {const} = {expr}: neither ApiLevel::new nor an ApiLevel constant of {MANIFEST_CRATE}")
        return level(alias.group(1), seen + (const,))
    return level(name.group(1))


def sdk_latest_api(text):
    """The plugin SDK's LATEST_API_LEVEL as `MAJOR.MINOR` from its lib.rs:
    a literal or another `ApiLevel` constant of the same file."""
    def level(name, seen=()):
        if name in seen:
            raise Problem(f"{SDK_LIB}: {name} is defined in terms of itself")
        m = re.search(rf"^\s*pub const {name}: ApiLevel =\s*([^;]+);", text, re.M)
        if not m:
            raise Problem(f"{SDK_LIB}: no {name}")
        expr = " ".join(m.group(1).split())
        lit = re.fullmatch(r"ApiLevel(?:::new\((\d+), (\d+)\)| \{ major: (\d+), minor: (\d+),? \})", expr)
        if lit:
            a, b = [g for g in lit.groups() if g is not None]
            return f"{a}.{b}"
        if re.fullmatch(r"[A-Z0-9_]+", expr):
            return level(expr, seen + (name,))
        raise Problem(f"{SDK_LIB}: {name} = {expr}: neither a literal nor a constant")
    return level("LATEST_API_LEVEL")


def history(args):
    """A git dir with DeckPilot's release tags (blobs fetched on demand)."""
    if args.git:
        return Path(args.git) / ".git" if (Path(args.git) / ".git").exists() else Path(args.git)
    gitdir = WORK / "deckpilot-history.git"
    if not gitdir.exists():
        subprocess.run(["git", "init", "-q", "--bare", str(gitdir)], check=True)
    repo = env()["DECKPILOT_REPOSITORY"]
    git(gitdir, "-c", "protocol.version=2", "fetch", "-q", "--force", "--filter=blob:none", "--depth=1",
        f"https://github.com/{repo}.git", "+refs/tags/v*:refs/tags/v*")
    git(gitdir, "config", "remote.origin.url", f"https://github.com/{repo}.git")
    git(gitdir, "config", "remote.origin.promisor", "true")
    git(gitdir, "config", "remote.origin.partialclonefilter", "blob:none")
    return gitdir


def deckpilot_releases(gitdir, releases, pin):
    """[{version, date, pluginApi, prerelease}], newest first: the published
    (not draft) releases from FIRST_PLUGIN_RELEASE up to the pin."""
    out = []
    for r in releases:
        tag = r.get("tag_name", "")
        if r.get("draft") or not r.get("published_at") or not tag.startswith("v"):
            continue
        version = tag[1:]
        if not VERSION.fullmatch(version) or semver(version) > semver(pin) \
                or semver(version) < semver(FIRST_PLUGIN_RELEASE):
            continue
        cargo = git(gitdir, "show", f"{tag}:Cargo.toml", check=False)
        if cargo is None:
            raise Problem(f"{tag}: no Cargo.toml at the tag")
        if workspace_version(cargo) != version:
            raise Problem(f"{tag}: Cargo.toml [workspace.package] version is {workspace_version(cargo)!r}, not {version}")
        api = plugin_api(gitdir, tag)
        if api is None:
            raise Problem(f"{tag}: no PLUGIN_API in {SERVICE}")
        if bool(r.get("prerelease")) != bool(VERSION.fullmatch(version).group(4)):
            raise Problem(f"{tag}: the pre-release flag contradicts the version")
        out.append({"version": version, "date": r["published_at"][:10], "pluginApi": api,
                    "prerelease": bool(r.get("prerelease"))})
    out.sort(key=lambda x: semver(x["version"]), reverse=True)
    return out


def cmd_deckpilot_releases(args):
    e = env()
    gitdir = history(args)
    releases = deckpilot_releases(gitdir, gh_json(f"repos/{e['DECKPILOT_REPOSITORY']}/releases?per_page=100"),
                                  e["DECKPILOT_VERSION"])
    sdk = git(gitdir, "show", f"v{e['DECKPILOT_VERSION']}:{SDK_LIB}", check=False)
    if sdk is None:
        raise Problem(f"v{e['DECKPILOT_VERSION']}: no {SDK_LIB}")
    data = load(DATA) if DATA.is_file() else {}
    data["releases"] = releases
    data["sdkLatestApi"] = sdk_latest_api(sdk)
    DATA.write_text(dump(derived(data)), encoding="utf-8")
    print(f"wrote {rel(DATA)}: {len(releases)} DeckPilot release(s) with a plugin host, up to the pin {e['DECKPILOT_VERSION']}")
    return 0


# ------------------------------------------------------------ official releases

def official_ids():
    return {p["id"] for p in load(ROOT / "official/plugins.json")["plugins"] if p.get("kind", "plugin") == "plugin"}


def official_release_record(release, commit, signature_bytes):
    """One record of official/releases.json from a GitHub Release (API
    shape), the commit its tag names and the bytes of each .minisig asset."""
    tag = release.get("tag_name", "")
    m = ENTRY.TAG.fullmatch(tag)
    if not m:
        raise Problem(f"{tag}: not <id>--v<version>")
    pid, version = m.group(1), m.group(2)
    if release.get("draft") or not release.get("published_at"):
        raise Problem(f"{tag}: not published")
    if not COMMIT.fullmatch(commit or ""):
        raise Problem(f"{tag}: tag commit {commit!r}")
    package = f"{pid}-{version}.dpplugin"
    pkg, sigs = None, []
    for a in release.get("assets", []):
        digest = (a.get("digest") or "").removeprefix("sha256:")
        if a.get("state") != "uploaded" or not SHA.fullmatch(digest):
            raise Problem(f"{tag}: asset {a.get('name')} is not uploaded with a sha256 digest")
        if a["name"] == package:
            pkg = {"name": package, "sha256": digest, "size": a["size"]}
            continue
        sm = re.fullmatch(re.escape(package) + r"\.([0-9A-F]{16})\.minisig", a["name"])
        if not sm:
            raise Problem(f"{tag}: unexpected asset {a['name']}")
        try:
            inner = KEYID.key_id(signature_bytes[a["name"]])
        except (KeyError, KEYID.NotMinisign, ValueError, binascii.Error) as err:
            raise Problem(f"{tag}: {a['name']}: {err}") from None
        if inner != sm.group(1):
            raise Problem(f"{tag}: {a['name']} carries key id {inner}, not the one its name says")
        sigs.append({"name": a["name"], "keyId": inner, "sha256": digest})
    if pkg is None:
        raise Problem(f"{tag}: no {package}")
    sigs.sort(key=lambda s: s["keyId"])
    if len({s["keyId"] for s in sigs}) < ENTRY.SIGNATURES:
        raise Problem(f"{tag}: {len(sigs)} signature(s); an official release has {ENTRY.SIGNATURES}, by distinct keys")
    return {"id": pid, "version": version, "tag": tag, "commit": commit,
            "publishedAt": release["published_at"], "prerelease": bool(release.get("prerelease")),
            "package": pkg, "signatures": sigs}


def tag_commit(tag):
    ref = json.loads(subprocess.run(["gh", "api", f"repos/{PLUGINS_REPOSITORY}/git/ref/tags/{tag}"],
                                    capture_output=True, text=True, check=True).stdout)["object"]
    while ref["type"] == "tag":
        ref = json.loads(subprocess.run(["gh", "api", f"repos/{PLUGINS_REPOSITORY}/git/tags/{ref['sha']}"],
                                        capture_output=True, text=True, check=True).stdout)["object"]
    return ref["sha"]


def fetch_official_releases():
    ids = official_ids()
    records = []
    for release in gh_json(f"repos/{PLUGINS_REPOSITORY}/releases?per_page=100"):
        m = ENTRY.TAG.fullmatch(release.get("tag_name", ""))
        if not m or m.group(1) not in ids or release.get("draft"):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["gh", "release", "download", release["tag_name"], "-R", PLUGINS_REPOSITORY,
                            "-p", "*.minisig", "-D", tmp], check=True, capture_output=True)
            sigs = {p.name: p.read_bytes() for p in Path(tmp).iterdir()}
        records.append(official_release_record(release, tag_commit(release["tag_name"]), sigs))
    records.sort(key=lambda r: (r["id"], semver(r["version"])))
    return {"$comment": "Generated by tools/sync-docs.py official-releases from the published GitHub Releases "
                        "of the official plugins; do not edit. Only what is here is released.",
            "repository": PLUGINS_REPOSITORY, "releases": records}


def cmd_official_releases(_args):
    doc = fetch_official_releases()
    OFFICIAL_RELEASES.write_text(dump(doc), encoding="utf-8")
    print(f"wrote {rel(OFFICIAL_RELEASES)}: {len(doc['releases'])} official release(s)")
    return 0


def official_release_problems(doc, marketplace=ENTRY.MARKETPLACE):
    """Offline: the records are well formed, one per tag, and every
    marketplace release record (official/marketplace/<id>/versions/
    <v>.release.json) equals its GitHub Release record."""
    problems = []
    seen = set()
    ids = official_ids()
    for r in doc.get("releases", []):
        tag = r.get("tag", "?")
        if tag in seen:
            problems.append(f"official/releases.json: {tag} twice")
        seen.add(tag)
        if r.get("id") not in ids or tag != f"{r.get('id')}--v{r.get('version')}":
            problems.append(f"official/releases.json: {tag} is not an official plugin's <id>--v<version>")
            continue
        keys = [s.get("keyId") for s in r.get("signatures", [])]
        if len(set(keys)) < ENTRY.SIGNATURES or not all(KEY_ID.fullmatch(k or "") for k in keys):
            problems.append(f"official/releases.json: {tag} has signer key ids {keys}, not {ENTRY.SIGNATURES} distinct ones")
    by_tag = {r["tag"]: r for r in doc.get("releases", []) if "tag" in r}
    for pid, versions in ENTRY.candidate_versions(marketplace).items():
        for version in versions:
            path = Path(marketplace) / pid / "versions" / f"{version}.release.json"
            record = load(path)
            mine = by_tag.get(record.get("tag"))
            if mine is None:
                problems.append(f"{rel(path)}: {record.get('tag')} is not in official/releases.json")
                continue
            if (record.get("commit"), record.get("package"),
                    sorted(record.get("signatures", []), key=lambda s: s["keyId"])) != (
                    mine["commit"], mine["package"], mine["signatures"]):
                problems.append(f"{rel(path)}: commit, package or signatures differ from official/releases.json")
    return problems


# ------------------------------------------------------------ facts

def lookup(texts, key):
    """A locale text by key: flat (`"plugin.name"`) or nested."""
    if key in texts:
        return texts[key]
    node = texts
    for part in key.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node if isinstance(node, str) else None


# Polish names for bundled plugins whose manifest has a literal name and no
# Polish locale. DeckPilot's Polish interface then shows the English name;
# the Polish documentation uses the word DeckPilot's own Polish interface
# uses for the same feature (apps/desktop/src/i18n/locales/pl/notifications.json,
# "title"). A Polish locale in the plugin, once it has one, takes precedence.
PL_NAMES = {"deckpilot.notifications": "Powiadomienia"}


def official_names():
    """id -> {en, pl}: the bundled plugins' names (manifest, locales)."""
    policy = ENTRY.official_policy(ROOT / "official")
    out = {}
    for pid in sorted(RULES.BUNDLED_PLUGIN_IDS):
        entry = policy.get(pid)
        if not entry:
            raise Problem(f"{pid} is bundled but not in official/plugins.json")
        base = ROOT / "official" / entry["path"]
        manifest = load(base / "manifest.json")
        names = {}
        for lang in ("en", "pl"):
            name = manifest.get("name", "")
            if name.startswith("t:"):
                locale = base / "locales" / f"{lang}.json"
                texts = load(locale) if locale.is_file() else {}
                name = lookup(texts, name[2:]) or (lookup(load(base / "locales/en.json"), name[2:]) if lang != "en" else None)
            elif lang == "pl":
                name = PL_NAMES.get(pid, name)
            if not name:
                raise Problem(f"{pid}: no {lang} name")
            names[lang] = name
        out[pid] = names
    return out


def derived(data):
    """deckpilot.json with everything but `releases` derived from the
    repository (offline)."""
    e = env()
    names = official_names()
    return {
        "$comment": "Generated by tools/sync-docs.py (deckpilot-releases: releases; write: the rest); do not edit.",
        "repository": e["DECKPILOT_REPOSITORY"],
        "pin": {"version": e["DECKPILOT_VERSION"], "pluginApi": e["DECKPILOT_PLUGIN_API"]},
        "releases": data.get("releases", []),
        # The plugin SDK's LATEST_API_LEVEL at the pinned release's tag
        # (deckpilot-releases).
        "sdkLatestApi": data.get("sdkLatestApi", ""),
        "bundled": [{"id": pid, "name": names[pid]} for pid in sorted(names)],
        "registryMinHost": ENTRY.OFFICIAL_REGISTRY_MIN_HOST,
    }


def join(items, lang):
    items = list(items)
    word = {"en": "and", "pl": "i"}[lang]
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {word} {items[-1]}"


def current_release(data):
    stable = [r for r in data["releases"] if not r["prerelease"]]
    if not stable:
        raise Problem(f"{rel(DATA)} has no stable DeckPilot release; run sync-docs.py deckpilot-releases")
    return stable[0]


def api_groups(data):
    """[(first, last, api)], oldest first: consecutive releases with one plugin API."""
    groups = []
    for r in sorted(data["releases"], key=lambda r: semver(r["version"])):
        if r["prerelease"]:
            continue
        if groups and groups[-1][2] == r["pluginApi"]:
            groups[-1][1] = r["version"]
        else:
            groups.append([r["version"], r["version"], r["pluginApi"]])
    return [tuple(g) for g in groups]


def api_table(data, lang):
    head = {
        "en": ["| DeckPilot | Plugin API it provides | `pluginApi` values that install |", "| --- | --- | --- |",
               "| 0.6.0 and earlier | none: no plugin support | none |"],
        "pl": ["| DeckPilot | Udostępniany poziom API wtyczek | Wartości `pluginApi`, z którymi instalacja jest możliwa |",
               "| --- | --- | --- |", "| 0.6.0 i wcześniejsze | brak: bez obsługi wtyczek | żadne |"],
    }[lang]
    rows = []
    for first, last, api in api_groups(data):
        span = first if first == last else f"{first} – {last}"
        low = f"^{api.split('.')[0]}.0"
        values = f"`{low}` to `^{api}`" if lang == "en" else f"od `{low}` do `^{api}`"
        rows.append(f"| {span} | {api} | {values} |")
    # Blank lines around it: the table is a block of its own between the
    # fact's markers (an HTML comment starts a block and ends a table).
    return "\n\n" + "\n".join(head + rows) + "\n\n"


def facts(data):
    """Every fact a Markdown file may carry, by name."""
    e = env()
    cur = current_release(data)
    names = {b["id"]: b["name"] for b in data["bundled"]}
    privileged = sorted({p["id"] for p in load(ROOT / "official/privileged-policy.json")["plugins"]})
    bundled_only = sorted(set(names) & ENTRY.BUNDLED_ONLY_IDS)
    permissions = (f"https://github.com/{e['DECKPILOT_REPOSITORY']}/blob/v{e['DECKPILOT_VERSION']}"
                   "/docs/marketplace/sdk/permissions.md")
    first = min((r for r in data["releases"] if not r["prerelease"]), key=lambda r: semver(r["version"]))
    out = {
        "deckpilot.current": cur["version"],
        "deckpilot.current.link": f"[{cur['version']}]({APP_RELEASE.format(version=cur['version'])})",
        "deckpilot.current.vlink": f"[v{cur['version']}]({APP_RELEASE.format(version=cur['version'])})",
        "deckpilot.current.date": cur["date"],
        "deckpilot.current.api": cur["pluginApi"],
        "deckpilot.first.link": f"[{first['version']}]({APP_RELEASE.format(version=first['version'])})",
        "deckpilot.first.date": first["date"],
        "pin.version": e["DECKPILOT_VERSION"],
        "pin.api": e["DECKPILOT_PLUGIN_API"],
        "pin.vlink": f"[v{e['DECKPILOT_VERSION']}]({APP_RELEASE.format(version=e['DECKPILOT_VERSION'])})",
        "sdk.latest-api": data["sdkLatestApi"],
        # The permissions reference as of the pinned release: on main it may
        # already describe levels no release provides. A whole link, since a
        # fact's markers cannot sit inside a link's destination.
        "link.permissions-19.en": f"[permissions reference]({permissions}#plugin-api-19-first-party-bundled-plugins-only)",
        "link.permissions-19.pl": f"[dokumentacji uprawnień]({permissions}#plugin-api-19-first-party-bundled-plugins-only)",
        "registry.min-host": ENTRY.OFFICIAL_REGISTRY_MIN_HOST,
        "bundled.count": str(len(names)),
        "bundled.ids": join([f"`{pid}`" for pid in sorted(names)], "en"),
        "bundled.ids.pl": join([f"`{pid}`" for pid in sorted(names)], "pl"),
        "privileged.count": str(len(privileged)),
        "privileged.ids": join([f"`{pid}`" for pid in privileged], "en"),
        "privileged.ids.pl": join([f"`{pid}`" for pid in privileged], "pl"),
        "bundled-only.ids": join([f"`{pid}`" for pid in bundled_only], "en"),
        "api-table.en": api_table(data, "en"),
        "api-table.pl": api_table(data, "pl"),
    }
    for lang in ("en", "pl"):
        out[f"bundled.names.{lang}"] = join([names[pid][lang] for pid in sorted(names)], lang)
    return out


def markdown_files():
    p = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-co", "--exclude-standard", "*.md"],
                       capture_output=True, text=True, check=True)
    return [ROOT / f for f in p.stdout.split() if (ROOT / f).is_file()]


def render(text, values, where):
    problems = []

    def sub(m):
        name = m.group(1)
        if name not in values:
            problems.append(f"{where}: unknown fact {name}")
            return m.group(0)
        return f"<!--fact:{name}-->{values[name]}<!--/fact-->"

    return FACT.sub(sub, text), problems


def data_problems(data):
    problems = []
    want = derived(data)
    if data != want:
        problems.append(f"{rel(DATA)} is out of date: run tools/sync-docs.py write")
    pin = env()["DECKPILOT_VERSION"]
    seen = set()
    for r in data.get("releases", []):
        v = r.get("version")
        if not VERSION.fullmatch(v or "") or not API.fullmatch(r.get("pluginApi", "")) \
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r.get("date", "")) or v in seen:
            problems.append(f"{rel(DATA)}: malformed or repeated release {r}")
            continue
        seen.add(v)
        if semver(v) > semver(pin):
            problems.append(f"{rel(DATA)}: {v} is above the pin {pin}")
    if not API.fullmatch(data.get("sdkLatestApi", "")):
        problems.append(f"{rel(DATA)}: no sdkLatestApi: run tools/sync-docs.py deckpilot-releases")
    versions = [r.get("version") for r in data.get("releases", [])]
    if versions != sorted(versions, key=semver, reverse=True):
        problems.append(f"{rel(DATA)}: releases are not newest first")
    stable = [r for r in data.get("releases", []) if not r.get("prerelease")]
    if stable and stable[0]["version"] == pin and stable[0]["pluginApi"] != env()["DECKPILOT_PLUGIN_API"]:
        problems.append(f"{rel(DATA)}: release {pin} provides plugin API {stable[0]['pluginApi']}, "
                        f"tools/deckpilot.env says {env()['DECKPILOT_PLUGIN_API']}")
    return problems


def cmd_write(_args):
    data = derived(load(DATA))
    DATA.write_text(dump(data), encoding="utf-8")
    values = facts(data)
    changed, problems = [], []
    for path in markdown_files():
        text = path.read_text(encoding="utf-8")
        new, found = render(text, values, rel(path))
        problems += found
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed.append(rel(path))
    for p in problems:
        print(f"error: {p}", file=sys.stderr)
    print(f"wrote {rel(DATA)}; facts updated in {len(changed)} file(s){': ' + ', '.join(changed) if changed else ''}")
    return 1 if problems else 0


def check_problems():
    problems = []
    data = load(DATA)
    problems += data_problems(data)
    try:
        values = facts(derived(data))
    except Problem as e:
        return problems + [str(e)]
    for path in markdown_files():
        text = path.read_text(encoding="utf-8")
        new, found = render(text, values, rel(path))
        problems += found
        if new != text:
            stale = sorted({m.group(1) for m in FACT.finditer(text) if values.get(m.group(1)) != m.group(2)})
            problems.append(f"{rel(path)}: stale fact(s) {', '.join(stale)}: run tools/sync-docs.py write")
    problems += official_release_problems(load(OFFICIAL_RELEASES))
    return problems


def cmd_check(_args):
    problems = check_problems()
    for p in problems:
        print(f"error: {p}", file=sys.stderr)
    if problems:
        return 1
    print("sync-docs: generated data and Markdown facts are current")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)
    d = sub.add_parser("deckpilot-releases")
    d.add_argument("--git", help="a DeckPilot clone or git dir with its v* tags (default: fetch into .work)")
    sub.add_parser("official-releases")
    sub.add_parser("write")
    sub.add_parser("check")
    args = ap.parse_args()
    try:
        return {"deckpilot-releases": cmd_deckpilot_releases, "official-releases": cmd_official_releases,
                "write": cmd_write, "check": cmd_check}[args.command](args)
    except Problem as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
