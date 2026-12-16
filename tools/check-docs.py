#!/usr/bin/env python3
"""Docs in sync: the documentation and the website state only what is
published (stdlib only; run with python3 -I). validate.yml's *Docs in sync*
runs it after `tools/official.sh fetch-deckpilot` (git only). Offline but
for that checkout. See docs/publishing.md, section 6.

    check-docs.py [--deckpilot DIR] [--root DIR]

Fails on:

* generated data or a Markdown fact that is stale (tools/sync-docs.py
  check: website/src/data/deckpilot.json, every <!--fact:NAME-->, the
  marketplace release records against official/releases.json) or the
  compatibility matrix (tools/official-entry.py matrix --check);
* tools/deckpilot.env whose DECKPILOT_VERSION or DECKPILOT_PLUGIN_API is
  not the pinned DeckPilot's own (DECKPILOT_COMMIT checked out in DIR: the
  `[workspace.package]` version of Cargo.toml and the agent's PLUGIN_API,
  resolved like tools/sync-docs.py does at a release tag);
* an official plugin version the pinned DeckPilot ships
  (plugins/first-party/released-pins.json) without a published GitHub
  Release in official/releases.json;
* prose (tracked Markdown, the website's dictionaries and site data)
  outside a fact that
  - claims a DeckPilot version or plugin API level as current ("current",
    "latest", "today", "now"; "bieżące", "obecnie", "najnowszy",
    "aktualny", "teraz" in Polish) in the same sentence or table row,
  - names a DeckPilot version above the pin or a plugin API level above
    the pinned one,
  - names an official plugin version above its latest release, unless the
    sentence says it is unreleased or held,
  - enumerates four or more official plugin ids (or bundled plugin names)
    that are not exactly one of the sets the code defines (bundled,
    privileged, bundled-only, held ahead of the pin, the official
    plugins),
  unless tools/docs-allowlist.json lists that file and text with a reason;
  an allow-list entry that matches nothing fails too;
* a relative Markdown link to a file that does not exist, or to an anchor
  that is not a heading of its target (repository Markdown; the website's
  own links are checked on the built site by website/tests/check-links.mjs);
* English and Polish pages that differ in structure: the same headings by
  level, tables by row count, code blocks, links and facts (by name, without
  the language suffix) for website/src/content/docs/{en,pl}/*.md; headings,
  tables and code blocks for a plugin's README.md and README.pl.md.
"""

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SYNC = _module("sync_docs", "tools/sync-docs.py")
ENTRY = SYNC.ENTRY
RULES = SYNC.RULES
ALLOWLIST = ROOT / "tools/docs-allowlist.json"

FACT = re.compile(r"<!--fact:[a-z0-9.-]+-->.*?<!--/fact-->", re.S)
FENCE = re.compile(r"^(```|~~~).*?^\1\s*$", re.S | re.M)
# A DeckPilot version: right after the name or after up to four words that
# describe a release ("DeckPilot's current release is 0.21.0", "DeckPilota w
# obecnej wersji 0.22.1"); not after a verb ("DeckPilot bundles 0.2.0" of a
# plugin).
RELEASE_WORDS = (r"(?:the|its|a|is|was|now|currently|current|latest|newest|stable|public|first|release|version|"
                 r"w|to|jest|obecn\w*|aktualn\w*|najnowsz\w*|bieżąc\w*|stabiln\w*|wersj\w*|wydani\w*)")
DECKPILOT_VERSION = re.compile(rf"DeckPilot\w*(?:'s)?(?:\s+{RELEASE_WORDS}){{0,4}}\s+v?(\d+\.\d+\.\d+)\b", re.I)
PLUGIN_API = re.compile(r"(?:plugin API|API wtyczek|API level|poziom(?:ie|u)? API(?: wtyczek)?)\s+(\d+\.\d+)\b", re.I)
# The upper end of a range of levels ("plugin API 1.0 to 1.9").
API_RANGE = re.compile(r"(?:plugin API|API wtyczek)\s+(?:od\s+)?\d+\.\d+\s+(?:to|do|through|–|-)\s+(\d+\.\d+)\b", re.I)
# Words that make a literal version a claim about the present. Matched
# without regard to case: "Currently", "Latest:".
CURRENT = re.compile(r"\b(current|currently|latest|newest|today|now|bieżąc\w*|obecn\w*|najnowsz\w*|aktualn\w*|"
                     r"dziś|dzisiaj|teraz)\b", re.I)
# A range a crate or a DeckPilot implements, in the present tense.
IMPLEMENTS = re.compile(r"\b(implements|supports|implementuje|obsługuje)\b", re.I)
PLUGIN_VERSION = re.compile(r"`?(deckpilot\.[a-z][a-z0-9-]*)`?\s+v?(\d+\.\d+\.\d+)\b")
UNRELEASED = re.compile(r"unreleased|not released|held|planned|nie wydan|niewydan|wstrzyman|planowan", re.I)
OFFICIAL_ID = re.compile(r"deckpilot\.[a-z][a-z0-9-]*")
LINK = re.compile(r"(?<!!)\[(?:[^\]\[]|\[[^\]]*\])*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")


class Problems(list):
    def add(self, text):
        self.append(text)


def tracked(*patterns):
    p = subprocess.run(["git", "-C", str(ROOT), "ls-files", *patterns], capture_output=True, text=True, check=True)
    return [f for f in p.stdout.split() if (ROOT / f).is_file()]


def rel(path):
    return str(Path(path).relative_to(ROOT))


# ------------------------------------------------------------ pin

def pin_problems(deckpilot, e=None):
    e = e or SYNC.env()
    problems = []
    gitdir = deckpilot / ".git"
    head = SYNC.git(gitdir, "rev-parse", "HEAD", check=False)
    if head is None or head.strip() != e["DECKPILOT_COMMIT"]:
        return [f"{deckpilot} is not DECKPILOT_COMMIT {e['DECKPILOT_COMMIT'][:12]}: run tools/official.sh fetch-deckpilot"]
    version = SYNC.workspace_version((deckpilot / "Cargo.toml").read_text(encoding="utf-8"))
    try:
        api = SYNC.plugin_api(gitdir, "HEAD")
    except SYNC.Problem as err:
        api = f"? ({err})"
    if version != e["DECKPILOT_VERSION"]:
        problems.append(f"tools/deckpilot.env: DECKPILOT_VERSION={e['DECKPILOT_VERSION']}, but the pinned DeckPilot "
                        f"{e['DECKPILOT_COMMIT'][:12]} is {version} (Cargo.toml [workspace.package])")
    if api != e["DECKPILOT_PLUGIN_API"]:
        problems.append(f"tools/deckpilot.env: DECKPILOT_PLUGIN_API={e['DECKPILOT_PLUGIN_API']}, but the pinned DeckPilot "
                        f"{e['DECKPILOT_COMMIT'][:12]} provides {api} ({SYNC.SERVICE} PLUGIN_API)")
    sdk = deckpilot / SYNC.SDK_LIB
    try:
        latest = SYNC.sdk_latest_api(sdk.read_text(encoding="utf-8")) if sdk.is_file() else f"? (no {SYNC.SDK_LIB})"
    except SYNC.Problem as err:
        latest = f"? ({err})"
    recorded = SYNC.load(SYNC.DATA).get("sdkLatestApi")
    if latest != recorded:
        problems.append(f"{SYNC.rel(SYNC.DATA)}: sdkLatestApi is {recorded}, but the pinned DeckPilot's plugin SDK "
                        f"has LATEST_API_LEVEL {latest}: run tools/sync-docs.py deckpilot-releases")
    return problems


def shipped_problems(deckpilot, releases):
    """Every official plugin the pinned DeckPilot bundles as a signed release
    artifact (plugins/first-party/bundled.json `"source": "artifact"`) has
    its release record."""
    bundled = deckpilot / "plugins/first-party/bundled.json"
    if not bundled.is_file():
        return [f"{bundled}: missing; run tools/official.sh fetch-deckpilot"]
    tags = {r["tag"] for r in releases.get("releases", [])}
    official = SYNC.official_ids()
    problems = []
    for entry in json.loads(bundled.read_text(encoding="utf-8")).get("plugins", []):
        if entry.get("source") != "artifact" or entry.get("id") not in official:
            continue
        if f"{entry['id']}--v{entry['version']}" not in tags:
            problems.append(f"official/releases.json: the pinned DeckPilot bundles {entry['id']} {entry['version']} "
                            "(bundled.json), which has no published release record: run tools/sync-docs.py official-releases")
    return problems


# ------------------------------------------------------------ prose

def units(text):
    """(line, unit): sentences of a paragraph, or the rows of a table, with
    facts and fenced code removed."""
    text = FACT.sub("§", text)
    text = FENCE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    line = 1
    for para in re.split(r"(\n\s*\n)", text):
        if para.strip() == "" and "\n" in para:
            line += para.count("\n")
            continue
        rows = para.split("\n")
        if all(r.lstrip().startswith("|") for r in rows if r.strip()):
            for k, r in enumerate(rows):
                yield line + k, r
        else:
            flat = re.sub(r"\s*\n\s*(?:>\s*)?", " ", para)
            for sentence in re.split(r"(?<=[.;!?])\s+(?=[A-Z`*(\[>])", flat):
                yield line, sentence
        line += para.count("\n")


def semver(text):
    return SYNC.semver(text)


def api_key(text):
    major, minor = text.split(".")
    return int(major), int(minor)


def known_sets():
    names = {b["id"]: b["name"] for b in SYNC.load(SYNC.DATA)["bundled"]}
    bundled = frozenset(names)
    privileged = frozenset(p["id"] for p in SYNC.load(ROOT / "official/privileged-policy.json")["plugins"])
    sets = {
        "bundled": bundled,
        "privileged": privileged,
        "bundled-only": frozenset(bundled & ENTRY.BUNDLED_ONLY_IDS),
        "bundled-only (all)": frozenset(ENTRY.BUNDLED_ONLY_IDS),
        "held ahead of the pin": frozenset(RULES.AHEAD_OF_PIN),
        "official": frozenset(SYNC.official_ids()),
        "served by the registry": frozenset(
            p.name for p in (ROOT / "registry/plugins").iterdir()
            if p.name in bundled and any((p / "versions").glob("*.json"))),
    }
    name_sets = {"bundled names (en)": frozenset(n["en"] for n in names.values()),
                 "bundled names (pl)": frozenset(n["pl"] for n in names.values())}
    return sets, name_sets, names


def prose_files():
    files = tracked("*.md", "website/src/i18n/*.ts", "website/src/data/*.ts")
    return [f for f in files if not f.endswith("CHANGELOG.md")]


def prose_findings(files=None, released=None):
    """[(file, line, rule, text)] before the allow-list."""
    e = SYNC.env()
    pin, pin_api = semver(e["DECKPILOT_VERSION"]), api_key(e["DECKPILOT_PLUGIN_API"])
    released = released if released is not None else {
        pid: r["version"] for pid, r in ENTRY.latest_releases(SYNC.load(SYNC.OFFICIAL_RELEASES)).items()}
    sets, name_sets, names = known_sets()
    every_name = sorted({n for s in name_sets.values() for n in s}, key=len, reverse=True)
    name_alt = "|".join(re.escape(n) for n in every_name)
    name_list = re.compile(rf"(?:(?:{name_alt})(?:,\s+|\s+and\s+|\s+i\s+)){{3,}}(?:{name_alt})")
    out = []
    for f in files if files is not None else prose_files():
        text = (ROOT / f).read_text(encoding="utf-8")
        for line, unit in units(text):
            plain = re.sub(r"`[^`]*`|\*\*[^*]*\*\*", "", unit)
            versions = DECKPILOT_VERSION.findall(unit)
            ranges = API_RANGE.findall(unit)
            apis = PLUGIN_API.findall(unit) + ranges
            # "implements plugin API 1.0 to 1.9": the top of what it
            # implements today is a fact (sdk.latest-api, pin.api).
            if ranges and IMPLEMENTS.search(plain) and "§" not in unit:
                out.append((f, line, "current-claim", unit.strip()))
            # A unit with a fact states the current value through it; a
            # literal beside it is history ("0.7.0 was the first").
            if (versions or apis) and CURRENT.search(plain) and "§" not in unit:
                out.append((f, line, "current-claim", unit.strip()))
            for v in versions:
                if semver(v) > pin:
                    out.append((f, line, "above-pin", unit.strip()))
            for a in apis:
                if api_key(a) > pin_api:
                    out.append((f, line, "above-pin", unit.strip()))
            for pid, v in PLUGIN_VERSION.findall(unit):
                if pid in released and semver(v) > semver(released[pid]) and not UNRELEASED.search(unit):
                    out.append((f, line, "unreleased-version", unit.strip()))
            ids = frozenset(OFFICIAL_ID.findall(unit)) & sets["official"]
            if len(ids) >= 4 and ids not in sets.values():
                out.append((f, line, "plugin-list", unit.strip()))
            for m in name_list.finditer(unit):
                found = frozenset(n for n in every_name if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", m.group(0)))
                if found not in name_sets.values():
                    out.append((f, line, "plugin-list", unit.strip()))
    return out


def allowlist_problems(findings, allowlist):
    problems = []
    used = set()
    for f, line, rule, text in findings:
        hit = [k for k, a in enumerate(allowlist)
               if a["file"] == f and a["rule"] == rule and a["text"] in text]
        if hit:
            used.update(hit)
            continue
        problems.append(f"{f}:{line}: {rule}: {text[:200]}")
    for k, a in enumerate(allowlist):
        if not a.get("reason"):
            problems.append(f"tools/docs-allowlist.json: entry {k} ({a.get('file')}) has no reason")
        if k not in used:
            problems.append(f"tools/docs-allowlist.json: entry {k} ({a.get('file')}: {a.get('rule')}: "
                            f"{a.get('text', '')[:60]!r}) matches nothing: remove it")
    return problems


def prose_problems():
    allowlist = SYNC.load(ALLOWLIST).get("allow", [])
    return allowlist_problems(prose_findings(), allowlist)


# ------------------------------------------------------------ links

def slug(heading):
    text = re.sub(r"<!--.*?-->", "", heading)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[`*_~]", "", text).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors(text):
    seen = {}
    out = set()
    for m in re.finditer(r"^#{1,6}\s+(.*?)\s*#*\s*$", FENCE.sub("", text), re.M):
        s = slug(m.group(1))
        n = seen.get(s, 0)
        out.add(s if n == 0 else f"{s}-{n}")
        seen[s] = n + 1
    out.update(re.findall(r"<a\s+(?:name|id)=\"([^\"]+)\"", text))
    return out


def link_problems(files=None):
    problems = []
    files = files if files is not None else [f for f in tracked("*.md") if not f.startswith("website/src/content/")]
    cache = {}
    for f in files:
        path = ROOT / f
        text = FENCE.sub(lambda m: "\n" * m.group(0).count("\n"), path.read_text(encoding="utf-8"))
        text = re.sub(r"`[^`\n]*`", "", text)
        for m in LINK.finditer(text):
            target = m.group(1)
            if re.match(r"[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("//"):
                continue
            line = text.count("\n", 0, m.start()) + 1
            file_part, _, anchor = target.partition("#")
            dest = (path.parent / file_part).resolve() if file_part else path
            try:
                dest.relative_to(ROOT)
            except ValueError:
                problems.append(f"{f}:{line}: link {target} leaves the repository")
                continue
            if not dest.exists():
                problems.append(f"{f}:{line}: link {target}: {rel(dest)} does not exist")
                continue
            if anchor and dest.suffix == ".md":
                if dest not in cache:
                    cache[dest] = anchors(dest.read_text(encoding="utf-8"))
                if anchor.lower() not in cache[dest]:
                    problems.append(f"{f}:{line}: link {target}: no heading #{anchor} in {rel(dest)}")
    return problems


# ------------------------------------------------------------ EN/PL

def structure(text, with_links):
    body = FENCE.sub("CODE", text)
    tables, rows = [], 0
    for line in body.split("\n"):
        if line.lstrip().startswith("|"):
            rows += 1
        elif rows:
            tables.append(rows)
            rows = 0
    if rows:
        tables.append(rows)
    shape = {
        "headings": [len(h) for h in re.findall(r"^(#{1,6})\s", body, re.M)],
        "tables": tables,
        "code blocks": len(FENCE.findall(text)),
        # Sorted: word order differs between the languages.
        "facts": sorted(re.sub(r"\.(en|pl)$", "", n) for n in re.findall(r"<!--fact:([a-z0-9.-]+)-->", text)),
    }
    if with_links:
        shape["links"] = len(LINK.findall(re.sub(r"`[^`\n]*`", "", body)))
    return shape


def parity_problems():
    problems = []
    pairs = []
    for f in tracked("website/src/content/docs/en/*.md"):
        pairs.append((f, f.replace("/en/", "/pl/", 1), True))
    for f in tracked("website/src/content/docs/pl/*.md"):
        if not (ROOT / f.replace("/pl/", "/en/", 1)).is_file():
            problems.append(f"{f}: no English page")
    for f in tracked("first-party/*/README.md", "official/*/README.md"):
        pl = f[:-3] + ".pl.md"
        if (ROOT / pl).is_file():
            pairs.append((f, pl, False))
    for en, pl, with_links in pairs:
        if not (ROOT / pl).is_file():
            problems.append(f"{en}: no Polish page {pl}")
            continue
        a = structure((ROOT / en).read_text(encoding="utf-8"), with_links)
        b = structure((ROOT / pl).read_text(encoding="utf-8"), with_links)
        for key in a:
            if a[key] != b[key]:
                problems.append(f"{en} and {pl}: different {key}: {a[key]} / {b[key]}")
    return problems


# ------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--deckpilot", help="the pinned DeckPilot checkout (default: .work/deckpilot)")
    args = ap.parse_args()
    deckpilot = Path(args.deckpilot) if args.deckpilot else ROOT / ".work/deckpilot"
    sections = []
    try:
        sections.append(("generated data and facts", SYNC.check_problems()))
    except SYNC.Problem as e:
        sections.append(("generated data and facts", [str(e)]))
    try:
        want = ENTRY.matrix(deckpilot)
        have = ENTRY.MATRIX.read_text(encoding="utf-8") if ENTRY.MATRIX.is_file() else ""
        sections.append(("compatibility matrix", [] if want == have else
                         ["docs/official-compatibility-matrix.md is out of date: run tools/official-entry.py matrix"]))
    except ENTRY.Refused as e:
        sections.append(("compatibility matrix", [str(e)]))
    sections.append(("DeckPilot pin", pin_problems(deckpilot)))
    sections.append(("shipped official releases", shipped_problems(deckpilot, SYNC.load(SYNC.OFFICIAL_RELEASES))))
    sections.append(("prose", prose_problems()))
    sections.append(("relative links", link_problems()))
    sections.append(("English and Polish", parity_problems()))
    failed = 0
    for name, problems in sections:
        for p in problems:
            print(f"error: {name}: {p}", file=sys.stderr)
        failed += len(problems)
        print(f"{name}: {'ok' if not problems else f'{len(problems)} problem(s)'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
