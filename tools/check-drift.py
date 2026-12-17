#!/usr/bin/env python3
"""The published-state drift monitor (stdlib, git and gh; run with python3 -I).
refresh-timestamp.yml runs it on its schedule, beside the registry
freshness monitor; it is not a required check. Fails (and GitHub then
notifies the workflow's owner) when what this repository states has fallen
behind what is published:

* DeckPilot published a release above the pin (tools/deckpilot.env
  DECKPILOT_VERSION) more than GRACE days ago (default 7): the pin, its
  plugin API and website/src/data/deckpilot.json lag behind;
* website/src/data/deckpilot.json does not list exactly DeckPilot's
  published releases from the first with plugin support up to the pin
  (tools/sync-docs.py deckpilot-releases);
* official/releases.json differs from the published GitHub Releases of the
  official plugins: a release without a record, or a record whose release
  changed or disappeared (tools/sync-docs.py official-releases);
* a version recorded under registry/plugins/ on main is not in the live
  signed index: merged but not published (or its publication failed);
* an external link in the documentation or the website's sources does not
  answer (HTTP status 400 or more, or no answer), unless --no-links.

Reads the live registry anonymously and the GitHub API with GH_TOKEN
(contents: read). Prints a summary, also to $GITHUB_STEP_SUMMARY.

    check-drift.py [--base URL] [--grace DAYS] [--no-links]
"""

import argparse
import concurrent.futures
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("sync_docs", ROOT / "tools/sync-docs.py")
SYNC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SYNC)

BASE = "https://knittingcode.github.io/deckpilot-plugins"
# Not links: prefixes and placeholders the documents complete in prose,
# hosts that exist only in examples.
NOT_LINKS = re.compile(r"(/releases/download/?$|/advisories/(new)?$|/v1/?$|example\.(com|org|net)|\.invalid|localhost|127\.0\.0\.1"
                       r"|knittingcode\.github\.io/deckpilot-plugins/?$|…|\.\.\.$)")


def gh_json(path):
    return SYNC.gh_json(path)


def fetch(url, limit=4 << 20):
    req = urllib.request.Request(url, headers={"User-Agent": "deckpilot-plugins-drift-monitor"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(limit)


def pin_lag(releases, grace, now):
    """Problems and notes about DeckPilot releases above the pin."""
    pin = SYNC.env()["DECKPILOT_VERSION"]
    newer = []
    for r in releases:
        tag = r.get("tag_name", "")
        if r.get("draft") or r.get("prerelease") or not r.get("published_at") or not SYNC.VERSION.fullmatch(tag[1:]):
            continue
        if SYNC.semver(tag[1:]) > SYNC.semver(pin):
            newer.append((tag[1:], r["published_at"]))
    if not newer:
        return [], [f"DeckPilot: no release above the pin {pin}"]
    newer.sort(key=lambda x: SYNC.semver(x[0]))
    version, published = newer[0]
    age = now - datetime.datetime.fromisoformat(published.replace("Z", "+00:00"))
    text = (f"DeckPilot {newer[-1][0]} is published; the pin is {pin} ({len(newer)} release(s) above it, the first, "
            f"{version}, {age.days} day(s) ago): move tools/deckpilot.env and run tools/sync-docs.py deckpilot-releases")
    return ([text], []) if age.days >= grace else ([], [text + f" (within the {grace}-day grace)"])


def release_table_problems(releases, data):
    pin = SYNC.env()["DECKPILOT_VERSION"]
    want = sorted((r["tag_name"][1:] for r in releases
                   if not r.get("draft") and r.get("published_at") and r.get("tag_name", "").startswith("v")
                   and SYNC.VERSION.fullmatch(r["tag_name"][1:])
                   and SYNC.semver(SYNC.FIRST_PLUGIN_RELEASE) <= SYNC.semver(r["tag_name"][1:]) <= SYNC.semver(pin)),
                  key=SYNC.semver)
    have = sorted((r["version"] for r in data.get("releases", [])), key=SYNC.semver)
    if want == have:
        return []
    extra = ", ".join(sorted(set(have) - set(want), key=SYNC.semver)) or "nothing"
    missing = ", ".join(sorted(set(want) - set(have), key=SYNC.semver)) or "nothing"
    return [f"website/src/data/deckpilot.json is not DeckPilot's published releases from {SYNC.FIRST_PLUGIN_RELEASE} "
            f"up to the pin {pin}: extra {extra}, missing {missing}; run tools/sync-docs.py deckpilot-releases"]


def official_release_problems(published, committed):
    mine = {r["tag"]: r for r in committed.get("releases", [])}
    theirs = {r["tag"]: r for r in published.get("releases", [])}
    problems = []
    for tag in sorted(set(theirs) - set(mine)):
        problems.append(f"official/releases.json has no record of the published release {tag}: "
                        "run tools/sync-docs.py official-releases")
    for tag in sorted(set(mine) - set(theirs)):
        problems.append(f"official/releases.json records {tag}, which is not a published release")
    for tag in sorted(set(mine) & set(theirs)):
        if mine[tag] != theirs[tag]:
            problems.append(f"official/releases.json: the record of {tag} differs from the published release")
    return problems


def live_versions(base):
    timestamp = json.loads(fetch(f"{base}/v1/timestamp.json"))
    index_path = timestamp["index"]["path"]
    if not re.fullmatch(r"index/[1-9][0-9]*\.json", index_path):
        raise ValueError(f"the live timestamp names {index_path}")
    index = json.loads(fetch(f"{base}/v1/{index_path}"))
    out = set()
    for p in index.get("plugins", []):
        path = p["detail"]["path"]
        if not re.fullmatch(r"plugins/[a-z][a-z0-9.-]{3,56}/[0-9a-f]{64}\.json", path):
            raise ValueError(f"the live index has a bad detail path {path}")
        detail = json.loads(fetch(f"{base}/v1/{path}"))
        out.update((p["id"], v["version"]) for v in detail.get("versions", []))
    return index.get("seq"), index.get("source_commit"), out


def recorded_versions():
    out = set()
    for f in (ROOT / "registry/plugins").glob("*/versions/*.json"):
        out.add((f.parent.parent.name, f.name[:-5]))
    return out


def unpublished_problems(recorded, live):
    return [f"registry/plugins/{pid}/versions/{v}.json is on main but not in the live signed index: "
            f"publish its tag {pid}--v{v} (docs/publishing.md, section 4)" for pid, v in sorted(recorded - live)]


def external_urls():
    """url -> the first file that links it: the Markdown links and autolinks
    of the documentation and the website's pages, outside code (a URL in
    code is an example or an API endpoint, not a link)."""
    p = subprocess.run(["git", "-C", str(ROOT), "ls-files", "*.md"], capture_output=True, text=True, check=True)
    fence = re.compile(r"^(```|~~~).*?^\1\s*$", re.S | re.M)
    link = re.compile(r"\]\(\s*<?(https?://[^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)|<(https?://[^>\s]+)>")
    urls = {}
    for f in p.stdout.split():
        text = re.sub(r"`[^`\n]*`", "", fence.sub("", (ROOT / f).read_text(encoding="utf-8")))
        for m in link.finditer(text):
            url = (m.group(1) or m.group(2)).split("#")[0]
            if not NOT_LINKS.search(url):
                urls.setdefault(url, f)
    return urls


def check_url(url):
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": "deckpilot-plugins-drift-monitor"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status
        except urllib.error.HTTPError as e:
            if method == "HEAD" and e.code in (403, 405, 429):
                continue
            return e.code
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if method == "GET":
                return str(getattr(e, "reason", e))
    return "no answer"


def link_problems(urls):
    problems = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for (url, where), status in zip(urls.items(), pool.map(check_url, urls)):
            if not (isinstance(status, int) and status < 400):
                problems.append(f"{where}: {url} answers {status}")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--grace", type=int, default=7)
    ap.add_argument("--no-links", action="store_true")
    args = ap.parse_args()
    now = datetime.datetime.now(datetime.timezone.utc)
    repo = SYNC.env()["DECKPILOT_REPOSITORY"]
    problems, notes = [], []

    deckpilot = gh_json(f"repos/{repo}/releases?per_page=100")
    found, said = pin_lag(deckpilot, args.grace, now)
    problems += found
    notes += said
    problems += release_table_problems(deckpilot, SYNC.load(SYNC.DATA))
    problems += official_release_problems(SYNC.fetch_official_releases(), SYNC.load(SYNC.OFFICIAL_RELEASES))
    try:
        seq, source, live = live_versions(args.base)
        notes.append(f"live signed index: seq {seq}, source_commit {str(source)[:12]}, {len(live)} version(s)")
        problems += unpublished_problems(recorded_versions(), live)
    except (OSError, ValueError, KeyError) as e:
        problems.append(f"the live registry cannot be read: {e}")
    if not args.no_links:
        urls = external_urls()
        notes.append(f"{len(urls)} external URL(s) checked")
        problems += link_problems(urls)

    lines = [f"- {n}" for n in notes] + [f"- **{p}**" for p in problems]
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("#### Published-state drift\n\n" + "\n".join(lines) + "\n")
    for p in problems:
        print(f"::error::{p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
