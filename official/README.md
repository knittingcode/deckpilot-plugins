# Official plugins

The sources of the plugins **DeckPilot bundles** (<!--fact:bundled.ids-->`deckpilot.docker`, `deckpilot.git`, `deckpilot.github`, `deckpilot.gitlab`, `deckpilot.jira`, `deckpilot.key-effects`, `deckpilot.notifications`, `deckpilot.projects`, `deckpilot.scripts`, `deckpilot.workflows` and `deckpilot.workspace`<!--/fact-->), built, checked, packaged and released here as
signed `.dpplugin` artifacts that the application verifies and bundles.
This is the destination of moving them out of `knittingcode/deckpilot`
(`plugins/first-party/` there); their ids, action ids and settings stay
the same.

> **Status.** All <!--fact:bundled.count-->11<!--/fact--> plugins DeckPilot bundles have moved
> here and are released as signed GitHub Releases (two publisher signatures
> each), recorded in [`releases.json`](releases.json); DeckPilot bundles
> those releases. Which version of each is released, shipped in DeckPilot
> and listed in the registry is in the generated
> [compatibility matrix](../docs/official-compatibility-matrix.md). The ones
> without a privileged kind are also promoted into the registry for
> DeckPilot <!--fact:registry.min-host-->0.11.0<!--/fact--> and later
> ([docs/official-marketplace.md](../docs/official-marketplace.md)); the
> others (<!--fact:bundled-only.ids-->`deckpilot.docker`, `deckpilot.git`, `deckpilot.key-effects`, `deckpilot.projects`, `deckpilot.scripts`, `deckpilot.workflows` and `deckpilot.workspace`<!--/fact-->) reach users only bundled in DeckPilot.
> A source version above the latest release is unreleased until its tag is
> released.

## Moved plugins and the privileged-kinds gate

A moved plugin was DeckPilot's `plugins/first-party/<name>`, with its
version (a new patch: the bytes differ) and `repository` changed. DeckPilot
no longer has the sources (knittingcode/deckpilot#392): it bundles the
signed releases and keeps each bundled release's files but the module as
its contract, `plugins/first-party/contracts/deckpilot.<name>/`. Every
plugin here is compared with that contract at the pinned commit
(`src/contract.rs`, `tests/reviewed_policy.rs` of Git and Docker, and
`tools/check-official.py`): the manifest (ids, action ids, parameter
schemas, settings, permissions, dependencies) but `version` (the bundled
release's or a newer one, never older) and `repository`, and the files a
bundle takes besides the module (`LICENSE`, `assets/`, `locales/`) byte for
byte. A plugin without a contract at the pin fails; the comparison is never
skipped, but for a first release the pinned DeckPilot itself names as
official ahead of its bundled release (`OFFICIAL_AHEAD_OF_BUNDLE`; empty
at the pin, since DeckPilot bundles `deckpilot.key-effects` 0.1.0, which
was the last one): such a release has no contract or reviewed files to
compare with until DeckPilot bundles it. The module of a bundled release is pinned by DeckPilot
(`artifacts.json`, `released-pins.json`): `tools/official.sh sign-test`
runs DeckPilot's released-pins guard on a build of the source, so a source
that no longer builds the released module under its version fails.

The code of the <!--fact:privileged.count-->6<!--/fact--> privileged plugins (those of `privileged-policy.json`,
`deckpilot.scripts` among them since its 0.1.0 entry)
is frozen as reviewed: `reviewed-sources.json` holds the sha256 of each
one's `Cargo.toml`, `manifest.json` and every file under `src/`.
`tools/check-official.py` fails on another file (a new module, a
`build.rs`), a missing one or other bytes, in the required *Repository
hygiene* job (`--reviewed-sources`) and in `official.sh check`; the Git and
Docker `tests/reviewed_policy.rs` also require `src/` to be exactly their
reviewed files and scan all of it. Changing that code means changing
`reviewed-sources.json` (`--print-reviewed-sources`), a reviewed change
like the policy.

The SDK, the ABI crate and the support crate are pinned separately, to
`DECKPILOT_SDK_COMMIT` (`tools/deckpilot.env`): Cargo hashes a git
dependency's revision into the build, so the released modules are
reproduced only at the commit they were built from. That pin moves only
with a new version of every official plugin; the tooling pin
(`DECKPILOT_COMMIT`) moves on its own.

Versions released, shipped and on main: the [compatibility matrix](../docs/official-compatibility-matrix.md).

| Plugin | Permission kinds | Status |
| --- | --- | --- |
| `deckpilot.docker` | `device`, `profile`, `resources`, `tools` (docker) | released, exactly the reviewed policy |
| `deckpilot.git` | `device`, `profile`, `resources`, `tools` (git) | released, exactly the reviewed policy |
| `deckpilot.projects` | `hostViews`, `profile`, `projectContext`, `resources` (with `open` from 0.3.0) | released at plugin API 1.13: 0.3.0 adds `open-repository` (`repository.open`), exactly the reviewed policy's 0.3.0 entry; bundled by DeckPilot since 0.19.1 and compared with its contract |
| `deckpilot.workflows` | `hostViews` | released, exactly the reviewed policy |
| `deckpilot.workspace` | `openUrl` (`fromParams`), `profile`, `resources` | released, exactly the reviewed policy |
| `deckpilot.git-providers` | `connections`, `dialogs`, `openUrl` (`connections`) | **held ahead of the pin** (`hostApi` 1.14): built and tested, never packaged or released |
| `deckpilot.calls` | `calls` (with `control`), `device` | **held ahead of the pin** (`hostApi` 1.16): built and tested, never packaged or released. Microsoft Teams is detection only ([its README](calls/README.md)) |
| `deckpilot.key-effects` | `keyEffects` (`layout`) | released at plugin API 1.15 (DeckPilot 0.22.0), unprivileged: no policy entry; bundled by DeckPilot since 0.22.1 and compared with its contract; bundled in DeckPilot only ([its README](key-effects/README.md)) |

The optional dependencies of Docker, Git and Workspace on
`deckpilot.projects` (`>=0.1.0 <1.0.0`) are DeckPilot's, unchanged, and
0.1.1 satisfies them.

None of the five is `held` for its privileged kinds any more (2026-11-21,
owner-authorized, after the security review of DeckPilot's
`docs/marketplace/publisher-review-request.md` opened the gate here and in
DeckPilot for exactly `privileged-policy.json`). `deckpilot.projects` was
held ahead of the pin while its 0.3.0 needed plugin API 1.13 (below); a
later pin provided 1.13, its policy entry and reviewed files, so it was
released like the others. Each of the
other four is a released plugin, so `package --first-party` packages it, `sign-test` signs it with
throwaway keys and `official-release.yml` accepts its tag
`deckpilot.<name>--v0.1.1`. Its manifest must stay exactly what the
reviewed policy admits (see "The reviewed privileged policy" below), and
it never gets a registry or Marketplace entry: privileged plugins reach
users only bundled in DeckPilot.

## Layout

```text
official/
  Cargo.toml       one workspace; the SDK, the ABI crate and DeckPilot's
                   first-party support crate as git dependencies pinned to
                   DECKPILOT_SDK_COMMIT (tools/deckpilot.env); the guest profile
  Cargo.lock       committed; a build depends on this repository's revision alone
  plugins.json     which members are released (`plugins`) and which are
                   fixtures, and the permission kinds each may declare
  test-fixtures/   fixtures, never released
  marketplace/     candidate Marketplace entries, made only from verified releases
                   (tools/official-entry.py); the non-privileged ones are
                   promoted into registry/ (DeckPilot >= 0.11.0)
  <name>/          one plugin, id deckpilot.<name> (from Wave B on)
```

The toolchain is the repository's `rust-toolchain.toml` (DeckPilot's, checked
by `tools/check-schemas.sh`).

## Pipeline

`tools/official.sh` runs each step; `official.yml` runs them on every pull
request with no secret:

| Step | What fails it |
| --- | --- |
| `check` (`tools/check-official.py`) | a member not in `plugins.json`; a git dependency not on knittingcode/deckpilot at exactly `DECKPILOT_SDK_COMMIT` (no branch, no tag), a path dependency leaving `official/`, a missing or differently pinned `Cargo.lock`; a released id DeckPilot does not bundle; permission kinds other than the policy's; any plugin API 1.9 privileged usage while the gate is closed, except in the source of a `held` plugin (below) (an exact mirror of DeckPilot's `privileged.rs`: the four permission kinds, `openUrl.fromParams`, `node.changesContext`, `resource` parameters, variable host sources, host views, `statusItems`, `dashboardCards`; the package step's `package --first-party` runs the Rust validator itself); process execution (`tools`) other than git for `deckpilot.git` and docker for `deckpilot.docker`; `engines` the pinned DeckPilot (`DECKPILOT_VERSION`, `DECKPILOT_PLUGIN_API`) does not satisfy; a fixture that differs from DeckPilot's; a plugin that differs from, or has no, contract at `plugins/first-party/contracts/<id>/` of the pin |
| `test` | `cargo test --locked`, `cargo fmt --check`, `cargo clippy -D warnings` |
| `package` | the manifest schema; the guest build; `deckpilot-registry package --first-party` (manifest rules, size limits, the module check) |
| `repro` | two clean builds in fresh target directories whose modules or packages differ (local use; CI's reproducibility check is the two independent jobs below) |
| `fresh-build` (jobs *Independent build A* and *B*, then *Two independent builds are byte-identical*) | two builds on separate fresh runners, with nothing of `official/` run before them (no tests, no other build scripts), whose module or package sha256 differ |
| `compare` | nothing: it reports whether each module equals DeckPilot's `plugins/first-party/build.sh` output at the pin (see below) |
| `sign-test` | two throwaway publisher keys made in the test, threshold 2: `release sign` with each, `release verify` with both (claim, signatures, compatibility, rollback floor from DeckPilot's `released-pins.json`, audit log naming two signers); refusing one signature, the same signature twice, a key that is not in the set, a revoked key (also next to both keys), modified bytes, and a signature set other than two `<package>.<KEYID>.minisig` files by distinct keys; DeckPilot's released-pins guard on the verified files; and the keys pinned in DeckPilot not refusing for the expected reason (none provisioned) |

The build is the one of DeckPilot's `build.sh`: the `guest` profile, no
flags from the environment, and the paths remapped (`official/` to
`/deckpilot/plugins`, Cargo's home to `/cargo`, the pinned DeckPilot
checkout to the relative paths DeckPilot's own build records).

**Reproducibility, measured.** Two clean builds here are byte-identical
(modules and packages). Against DeckPilot's own build of the same source
they are generally not: Cargo hashes the SDK's git source (URL and `rev`)
into the crates' metadata, which changes the order of the module's code and
data (same size, same strings). The fixture happened to match at one pin and
not at the next. So each plugin's first release from here is a **new patch
version**, which DeckPilot's released-pins guard and the publisher
verifier's rollback floor enforce.

## Held plugins: source on main, no release

A plugin whose manifest uses a plugin API 1.9 privileged kind (the
`tools`, `resources`, `projectContext` or `hostViews` permission,
`openUrl.fromParams`, `node.changesContext`, a `resource` parameter, a
variable host source, a host view, `statusItems`, `dashboardCards`:
`privileged_usages` in `tools/check-official.py`, the same usages
DeckPilot's `privileged.rs` reports) cannot have a release artifact while
the gate of DeckPilot's publisher signature is closed. The owner approved
keeping such a plugin's source on main as **held**: its entry in
`plugins.json` carries `held`, the reason as text.

| Step | A held plugin |
| --- | --- |
| `check` | allowed in source with its privileged usages; its permission policy, process allow-list and contract against DeckPilot's `plugins/first-party/contracts/<id>/` apply as to any plugin; `held` is refused on a fixture, without a reason, or with no privileged usage (it stays valid with the gate open); prints each held plugin with its reason |
| `test`, `compare` | as any plugin |
| `package`, `fresh-build`, `repro` | the module is built (and reproducible); while the gate is closed `deckpilot-registry package --first-party` must **refuse** it for its privileged usages, and the step fails if it is accepted or refused for another reason; once the gate is open in the pinned DeckPilot and here, an accepted package is discarded |
| `sign-test` | skipped: there is no package |
| `resolve`, `release-build` (official-release.yml) | refused: not a released plugin |
| `official-entry.py` | refused: no Marketplace entry; the entry rules refuse privileged usages in any case, whatever the gate (privileged plugins reach users only bundled in DeckPilot) |

`tools/tests/test_check_official.py` holds the privileged-usage count of
each privileged manifest to the pinned Rust validator's, and holds a
plugin again in a copy of `official/` to test every rule above. Removing
`held` is a reviewed change after the security review of DeckPilot's
`docs/marketplace/publisher-review-request.md` opens the gate here and in
DeckPilot; for the five privileged plugins it was made on 2026-11-21, so
no plugin on main is held for its privileged kinds alone (`deckpilot.git-providers`
and `deckpilot.calls` are held ahead of the pin, below). Until a plugin's release is in DeckPilot's
`artifacts.json`, DeckPilot keeps bundling its own build of the version it
shipped.

### Held ahead of the pin

A plugin may need a plugin API, or bundling, that the pinned DeckPilot does
not have yet: `deckpilot.scripts` needed 1.14 (released since the pin of
`ca33f86f`) (the `scripts` permission; its constructs were 1.13 until
DeckPilot gave 1.13 to `repository.open` alone, one level at a time),
`deckpilot.git-providers` needs
1.14 (the `connections` permission), `deckpilot.key-effects` needed 1.15
(released since the pin of DeckPilot 0.22.0) (the `keyEffects` permission,
which every publisher may declare in DeckPilot's own rules but no pinned
DeckPilot knew), `deckpilot.calls` needs 1.16 (the
`calls` permission, with `contributes.callOverlay` and
`contributes.layoutTemplates`) and `deckpilot.projects` 0.3.0 needs
1.13 (`repository.open`, no new permission kind). `tools/check-official.py` fixes each
id's level and new permission kinds (`AHEAD_OF_PIN`). The plugin's
`plugins.json` entry is `held` with `hostApi`, exactly that level, accepted
only while the pinned DeckPilot lacks its plugin API **or** does not bundle
it (`BUNDLED_PLUGIN_IDS`; `deckpilot.git-providers` at the 1.14 pin); a pin
that has both fails until `hostApi` is removed. Its permission kinds of
`AHEAD_OF_PIN` (`connections`, `calls`) then still hold it, and released it
needs its own policy entry, like any privileged usage; not a kind every
publisher may declare (`UNPRIVILEGED_AHEAD_KINDS`: `keyEffects`). For such a plugin
alone:

- it need not be bundled by the pinned DeckPilot yet;
- `engines.pluginApi` is exactly `^<hostApi>`;
- it is held without a plugin API 1.9 privileged usage;
- if DeckPilot does not bundle it yet, it may have no contract at the pin;
  one that exists, and always that of a bundled plugin, is compared with
  only the additions of its API level allowed (`deckpilot.projects`, below).

Everything else applies. Its new permission kinds are refused in every other
manifest. It is `held` in every step, and its source is not trusted to say
otherwise:

- `package`, `repro` and `fresh-build` build its module and hold it to
  three rules: it imports only the host ABI (`tools/check-wasm-imports.py`),
  it is within the 4 MiB cap, and it is byte-identical across builds;
- the pinned `package --first-party` must refuse its manifest;
- nothing is signed or released, and `official-entry.py` never lists it
  (`BUNDLED_ONLY_IDS`).

Its release removes `hostApi` and `held` once the pinned DeckPilot has the
API, its contract and, for a privileged plugin, its reviewed policy entry.

#### A privileged plugin reviewed while held ahead: `deckpilot.scripts` 0.1.0

DeckPilot reviewed Scripts 0.1.0 before it bundles it and before its agent
has plugin API 1.14 (knittingcode/deckpilot#576): the pin of DeckPilot
0.19.1 (`f98d391a`, plugin API 1.13) has its policy entry (`scripts` with
`fs`, `process` and `shell`, `hostViews`; six constructs: both
permissions, the `script` parameter, the `scripts` view, `runtime.limits`
and `runtime.hostCalls`) and its reviewed files,
`publisher/reviewed/deckpilot.scripts-0.1.0/` (the manifest, `LICENSE`,
locales and icon, and `vendored-c.json`, the reviewed C code). So, held
ahead:

- `reviewed-sources.json` freezes its `Cargo.toml`, `manifest.json` and
  `src/`, like the other privileged plugins' (`REVIEWED_PRIVILEGED_IDS`);
- `check --deckpilot` compares it with those reviewed files exactly (the
  manifest but `version` and `repository`, the locales, assets and
  `LICENSE`), and `official/Cargo.lock` must lock exactly the rquickjs
  crates `vendored-c.json` names, at their version and checksum (the
  crates carry the QuickJS-NG sources and the wasi-libc `libc.a`);
- `privileged_usages` knows the 1.14 constructs (the `scripts` kind and
  view, the `script` parameter, `runtime.limits`, `runtime.hostCalls`), so
  the source has exactly its entry's usages, as the pinned Rust validator
  counts them.

Since the pin moved to DeckPilot `ca33f86f` (knittingcode/deckpilot#597:
plugin API 1.14, `deckpilot.scripts` among `BUNDLED_PLUGIN_IDS`) it is
released: no longer `held`, compared with those reviewed files exactly
(DeckPilot keeps no contract until its `bundled.json` carries the signed
release), admitted exactly as its policy entry reviews it, packaged and
signed like the other privileged plugins (tag `deckpilot.scripts--v0.1.0`).

A held-ahead plugin is held until the pinned DeckPilot both has its plugin
API and bundles it: `deckpilot.git-providers` (1.14, not bundled, no policy
entry) stays held ahead at this pin, `--release` refuses it and the pinned
packager must refuse it.

#### An unprivileged plugin released before DeckPilot bundles it: `deckpilot.key-effects` 0.1.0

Key Effects needs plugin API 1.15 (`keyEffects`, `keyEffect.set`,
`keyEffect.clear`). DeckPilot 0.22.0 has it and names the plugin in
`BUNDLED_PLUGIN_IDS` and in `OFFICIAL_AHEAD_OF_BUNDLE`
(knittingcode/deckpilot#656): official before its `bundled.json` lists it,
as Scripts was. Unlike Scripts it is not privileged, so DeckPilot keeps no
policy entry and no reviewed files of it. At that pin:

- it is no longer `held`: `check-official.py` checks it like any released
  plugin, and `--release deckpilot.key-effects` accepts it;
- `keyEffects` needs no policy entry (`UNPRIVILEGED_AHEAD_KINDS`); a
  privileged usage would still need one;
- `check --deckpilot` notes that it has nothing to compare its first
  release with, only while the pin names it in `OFFICIAL_AHEAD_OF_BUNDLE`
  (read from the pinned checkout, not mirrored here) and has neither its
  contract nor reviewed files; any other bundled plugin without a contract
  still fails;
- it stays bundled-only here (`AHEAD_OF_PIN`, `BUNDLED_ONLY_IDS`): never a
  recipe or a registry entry. Its tag `deckpilot.key-effects--v0.1.0` runs
  `official-release.yml` only.

Once DeckPilot bundles the signed release (0.22.1: `bundled.json`, its
contract, released pins) and the pin moves there, the id leaves
`OFFICIAL_AHEAD_OF_BUNDLE` and the contract is compared like any other.

#### A privileged plugin held ahead: `deckpilot.calls` 0.1.0

`deckpilot.calls` ([its README](calls/README.md)) is new and privileged
at its level. In DeckPilot (`calls_rules.rs`, knittingcode/deckpilot#450)
the `calls` permission, `contributes.callOverlay` and
`contributes.layoutTemplates` are privileged usages: bundled only, the
id `deckpilot.calls` only, `^1.16`, and never together with `network`,
`credentials`, `openUrl`, `tools` or `connections`. Its manifest uses
`calls` (with `control`) and `device` (key state) only. The pinned
packager refuses the manifest as a whole (it does not know `calls`), and
`tools/check-official.py`'s privileged-usage mirror is plugin API 1.9's,
so the 1.16 usages do not hold it there; the hold is `hostApi`.

Its module reaches the host only through the raw host call
(`call.state`, `call.control`, the JSON of DeckPilot's
`plugins/runtime/crates/abi/src/calls.rs`). The SDK pin does not move.

**What its release needs** (all in DeckPilot first, then a reviewed change
here):

1. the agent's plugin API at 1.16 and the host side (#489) in a published
   DeckPilot;
2. the reviewed privileged policy entry of `deckpilot.calls` 0.1.0: its
   exact `permissions` and three constructs (`permissions[0]`,
   `contributes.callOverlay`, `contributes.layoutTemplates`, with their
   JSON values), in both copies of `privileged-policy.json` with the
   security review recorded. Here it also needs `deckpilot.calls` among
   the privileged plugins `check` accepts in the policy, and the 1.16
   usages in `privileged_usages` once the pin has them;
3. its contract at the pin (bundled by DeckPilot), then the pin move,
   removing `hostApi` and `held`;
4. the owner's check, on a real Mac, that the operating-system signals
   trigger no microphone or camera permission prompt, and the release tag
   `deckpilot.calls--v0.1.0`, which only the owner authorizes.

#### A released plugin held ahead: `deckpilot.projects` 0.3.0 (until the 1.13 pin)

Since the pin moved to DeckPilot `8c95119b` (0.17.0, plugin API 1.13, the
0.3.0 policy entry and reviewed files, knittingcode/deckpilot#585), 0.3.0
is no longer held: it is compared with
`publisher/reviewed/deckpilot.projects-0.3.0/` exactly and admitted as its
policy entry reviews it. What follows is how it was held, and the rule
`tools/tests/test_check_official.py` keeps testing on a copy that holds it
again (`case13`).

`deckpilot.projects` is released (0.1.1, bundled by DeckPilot; 0.2.0, the
typed repository variables of plugin API 1.12, released from here) and
privileged. Its 0.3.0 adds the action `open-repository` of plugin API
1.13 (DeckPilot's `repository.open`): it opens a repository of the active
project, or of the project its `projectId` parameter names, in the IDE the
user chose for it, by the repository's **key** in that project
(`repository`, never looked up in another project) or by its stable id
(`repositoryId`). The agent finds the folder and plans the launch without
a shell; the plugin names no path, program or argument. The module sends
the operation through the raw host call of guest ABI 1 (`src/open.rs`; the
SDK pin does not move), with the project it resolved through
`project.current` or `project.list`, and turns the agent's refusals
(`no-active-project`, `project-not-in-profile`, `repository-not-in-project`,
`repository-unbound`, `not-found`, `invalid-path`, `ide-not-found`,
`not-permitted`) into its codes and messages in `en` and `pl` ("WWW is not
configured for Shared"). It needs `open` on the `resources` permission:
the agent passes `repository.open` to the broker only for a manifest of
`^1.13` or later, in a run the user started, at the rate of
`resource.open`. `open` is new for this plugin, so updating to 0.3.0 asks
for consent again; that is expected. Its `AHEAD_OF_PIN` entry is `1.13`
with no new permission kinds, and `plugins.json` carries `held` and
`hostApi: "1.13"`.

It is compared with the newest files DeckPilot has of an older version
(`ahead_base`: at the pin, `crates/deckpilot-plugin-registry/publisher/reviewed/deckpilot.projects-0.2.0/`;
after DeckPilot bundles 0.2.0, its contract), **always**. Only the
additions of plugin API 1.13 (`AHEAD_ADDITIONS`) may differ
(`tools/check-official.py` `compare_contract`, and the plugin's own
`src/contract.rs`, the same rule):

- `version` is newer than the base's; of `engines`, only `pluginApi`
  (exactly `^1.13`) and `deckpilot` may differ, `sdk` and any other key
  stay equal;
- `contributes.actions` is the base's list unchanged and in order,
  followed only by `open-repository`, once, in exactly its reviewed shape
  (`ACTION_SHAPES`: its three parameters and their kinds, its seven
  outputs, `effect: opens`, not retry-safe, not idempotent, no
  `changesContext`, `openUrl` or other field; only its `t:` texts are
  free), so no privileged usage;
- `contributes.errorCodes` keeps the base's codes and adds only
  `repository-not-in-project`, `repository-unbound`, `not-found`,
  `invalid-path` and `ide-not-found`, each `t:errors.<code>`;
- `permissions` are the base's, but the `resources` permission adds
  `open: true` and then names exactly the new justification
  `t:permissions.resourcesOpen`, a key no locale of the base has and every
  locale of ours has (what the consent shows for opening; the base's text
  stays, unchanged);
- `contributes.variables` are the base's (1.13 has no host source);
- the locales are the same files, with no subdirectory; every text of the
  base keeps its value, the new keys are only the `t:` texts the
  additions name and new `messages.*` texts of the module, and a key
  reached twice (a dotted key next to a nested one) is refused;
- every other field (settings, views, `statusItems`, `dashboardCards`,
  ...), `assets/` and `LICENSE` are equal.

0.3.0's privileged usages are exactly 0.2.0's (the action adds none);
only its `permissions` differ from the reviewed 0.2.0 entry.
`privileged-policy.json` stays the pin's, byte for byte (it reviews 0.1.1
and 0.2.0); being held, 0.3.0 is not compared with an entry. Its code is
still frozen: `reviewed-sources.json` records the 0.3.0 bytes, a reviewed
change. It is refused everywhere a held plugin is (sign-test, `resolve`,
`release-build`, `official-entry.py`, `check-submission.py`, `publish.yml`,
`resolve-tag.sh`), and `package` runs `ahead_refused` on it.

The rule of 1.12 (appended variables of its host sources) stays tested on
0.2.0 held again at 1.12 (`tools/tests/test_check_official.py`,
`case_ahead`).

**Consequence:** while it is held, `official-release.yml` refuses every
`deckpilot.projects` tag, so no 0.2.x patch can be released from main.

**What its release needs** (DeckPilot first, then one reviewed change here):

1. DeckPilot: the agent's plugin API at 1.13 with `repository.open`
   (knittingcode/deckpilot `feat/plugin-api-1-13-repository-open`); the
   privileged policy entry of `deckpilot.projects` 0.3.0 (0.2.0's
   constructs, unchanged; 0.3.0's exact `permissions`, `resources` with
   `open: true` and `t:permissions.resourcesOpen`) in
   `crates/deckpilot-plugin-registry/publisher/privileged-policy.json`
   with the security review recorded; and 0.3.0's files but the module
   (`manifest.json`, `LICENSE`, `locales/`, `assets/` of
   `official/projects`, byte for byte) in
   `crates/deckpilot-plugin-registry/publisher/reviewed/deckpilot.projects-0.3.0/`.
2. Here: move the pin (`tools/deckpilot.env`: `DECKPILOT_COMMIT`,
   `DECKPILOT_VERSION`, `DECKPILOT_PLUGIN_API=1.13`) to that DeckPilot,
   copy its `privileged-policy.json` and schemas byte for byte, and remove
   `hostApi` and `held` from the `deckpilot.projects` entry of
   `plugins.json` (a pin that reaches 1.13 fails until `hostApi` is
   removed); the plugin is then compared with the reviewed 0.3.0 files and
   admitted exactly as its policy entry reviews it.
3. The release tag `deckpilot.projects--v0.3.0`, which only the owner
   authorizes (docs/release-governance.md).

The `ahead_refused` step of `tools/official.sh` runs only when an ahead
plugin is a member, so it was added untested in CI. Its first run is the CI
of `deckpilot.scripts` (P5, #95). That PR's review confirms the *Build,
test, check and package official plugins* log shows `deckpilot.scripts: held
ahead of the pin; module … bytes, only the host ABI imported, package
--first-party refused, as required`. Since the pin of DeckPilot 0.19.1 the
pinned packager accepts `deckpilot.scripts` 0.1.0 as its policy entry
reviews it, and the log says `package --first-party accepts exactly its
reviewed policy entry, the package is discarded`; `deckpilot.calls` and
`deckpilot.git-providers` are still refused. Since Scripts is released that
allowance is gone: a held-ahead plugin the packager accepts fails, whatever
the policy says. `tools/tests/test_check_official.py` runs `ahead_refused`
itself with a stub packager (accepted, refused).

`deckpilot.scripts` (`scripts/`) is one: the Scripts runtime, QuickJS-NG
compiled into its wasm module ([its README](scripts/README.md)). Its C code
is compiled with clang 19 from Ubuntu's archive and the pinned Rust
toolchain's `llvm-ar` (`tools/wasm-c-toolchain.sh`, `C_CRATES` in
`tools/official.sh`); only a build of such a member needs that toolchain.
The dependency policy of `official/Cargo.lock` is `deny.toml` (cargo-deny,
the *Dependency policy* job of official.yml).

## The reviewed privileged policy

`official/privileged-policy.json` is a byte copy of DeckPilot's
`crates/deckpilot-plugin-registry/publisher/privileged-policy.json`
(`check --deckpilot` compares them at the pinned commit): for each of the
six privileged plugins, each reviewed version, its exact
`permissions` and every privileged usage with its JSON value, and the
security review (`review`, `null` until it is recorded). `check` refuses
an invalid policy (version 1, `minThreshold` at least 2, only those six,
each version once, process execution only git for `deckpilot.git` and docker for
`deckpilot.docker`). With the gate open (`PRIVILEGED_GATE_OPEN = True`
here, `PRIVILEGED_GATE_OPEN = true` in DeckPilot, both reviewed changes),
a plugin that is no longer held must be **exactly** its entry, with an
approved review: a new construct, a broader permission, an extra
executable, another plugin or another version fails `check`, and the
pinned DeckPilot's `package --first-party`, `release sign` and `release
verify` refuse the same (DeckPilot `docs/marketplace/publisher-signature.md`,
"Privileged plugins"). A privileged plugin is never given a Marketplace
entry: it reaches users only bundled in DeckPilot.

| Plugin | Reviewed privileged usages |
| --- | --- |
| `deckpilot.docker` 0.1.1 | the `tools` permission (docker only), the `resources` permission, `resource` action parameters |
| `deckpilot.git` 0.1.1 | the `tools` permission (git only), the `resources` permission, `resource` action parameters |
| `deckpilot.projects` 0.1.1 and 0.2.0 | the `projectContext`, `resources` and `hostViews` permissions, `node.changesContext`, `host:project.*` variable sources, the `projects` view, `statusItems`, `dashboardCards` (0.2.0 adds the sources `host:project.repositories` and `host:project.repository`; 0.3.0, held ahead of the pin, adds no construct, only `open` on `resources`) |
| `deckpilot.workflows` 0.1.1 | the `hostViews` permission and the `workflows` host view |
| `deckpilot.workspace` 0.1.1 | the `resources` permission, `resource` action parameters, `openUrl.fromParams` |

## Releases

Who may authorize a release, and what the two keys do and do not prove:
[docs/release-governance.md](../docs/release-governance.md). DeckPilot has
one maintainer, so releases run under a **documented single-maintainer
exception** (2026-11-21): the owner is the sole release approver and the
release tag is the authorization (tag authority); both keys stay
mandatory (threshold 2, two signing jobs) and are both controlled by the
owner, which is **not** independent custody.

`official-release.yml`, for a tag `deckpilot.<name>--v<version>` that the
owner creates (tags are admin-only), only when the owner has set it up:

1. `resolve`: `OFFICIAL_RELEASE_ENABLED` is `true`; the tag names a released
   plugin at its manifest version, at a commit on `main`.
2. `gate`: `tools/check-environment.sh official-release` (tags
   `deckpilot.*--v*` only, no administrator bypass, and the run authorized
   by the admin-only tag ruleset *Protect tags* or by a required reviewer;
   the optional reviewer variables, if set, met) and every required check
   of `main` passed for the commit.
3. `checks` (no secret): checks, tests, the comparison with DeckPilot.
4. `build-a` and `build-b` (no secret): two independent builds of the tagged
   commit, each on its own fresh runner, with nothing run before them;
   module sha256, package sha256 and size.
5. `compare` (no secret): both builds agree on module and package; it
   hands on build-a's package sha256 and size.
6. `cli` (no secret) builds the pinned `deckpilot-registry` (DeckPilot code
   only) and hands it on as an artifact with its sha256.
7. `sign-a` and `sign-b` (environment `official-release`; deployments
   only from the tag, approved by its required reviewers if it lists any):
   **two publisher keys, one per job**. `sign-a` holds only `DECKPILOT_PUBLISHER_KEY_A` and its password, `sign-b` only
   `DECKPILOT_PUBLISHER_KEY_B` and its password; no runner ever has both.
   Each compiles nothing: it installs the `cli` job's binaries only if
   their sha256 match (`tools/cli-artifact.sh`) and re-checks build-a's
   package against `compare`'s sha256 and size. One step, the only one with
   the key, runs `release sign --id --version` with the tag's id and
   version (the package must say the same; every check that parses the
   package runs before the key is loaded, and the key never touches the
   disk); it refuses without its key and password, and with any other
   publisher secret in its environment. Each job uploads exactly one file,
   `<id>-<version>.dpplugin.<KEYID>.minisig` (KEYID: the minisign key id,
   16 uppercase hex, as minisign prints it), and reports its key id.
8. `verify` (no environment, no secret) gathers both files and requires
   exactly those two (the key ids `sign-a` and `sign-b` reported, distinct,
   each file named by the key id it carries), DeckPilot pinning a threshold
   of at least two distinct keys, and `release verify` with both
   signatures and the keys pinned in the DeckPilot build (never `--keys`),
   DeckPilot's rollback floor (`released-pins.json`) and revocations
   (`artifacts.json`), for each platform, with the audit log (two
   signers). Each signature alone must be refused.
9. `release`: the package and both signature files on the GitHub Release
   of the tag (a draft, all three assets, exactly those, then published;
   never a tag).

One key missing means no release: a signing job that fails or is skipped
stops `verify`, `verify` refuses one signature, and `release` needs
`verify`.

Every job that builds or runs `deckpilot-registry` builds it from
`DECKPILOT_COMMIT` only after checking that the commit, and
`DECKPILOT_SDK_COMMIT`, are on DeckPilot's
`main` (`require_on_main` in `tools/lib/common.sh`, run by
`tools/build-cli.sh` and `tools/check-schemas.sh`): GitHub serves a fork's
commits under DeckPilot's URL, and such a commit would otherwise build as
the verifier that runs next to the key.

No job that holds a signing key compiles anything: `publish.yml`'s and
`_site.yml`'s registry signing jobs install the tools from a `cli` job the
same way, and `tools/check-workflows.py` refuses `build-cli.sh`, `cargo`,
`rustup`, `rustc`, `build-plugin.sh` and any `official.sh` step but the
workflow's one signing command (`release-sign` in `official-release.yml`,
`test-sign` in `official-test-sign.yml`, none elsewhere) in a job of
`registry-release`, `registry-timestamp` or `official-release`, so no build script of a locked dependency can run in,
or linger into, a step that gets a key.

`tools/check-workflows.py` also holds `official-release.yml` to the
two-key layout: each publisher secret only in its own signing job (names
compared case-insensitively), no job with both keys, no other
`DECKPILOT_PUBLISHER_KEY*` secret anywhere; a job holding a key names
`official-release`, needs `gate`, has the exact condition
`github.repository == 'knittingcode/deckpilot-plugins' && github.ref_type == 'tag' && startsWith(github.ref, 'refs/tags/deckpilot.') && contains(github.ref, '--v')`,
gives the key to one `run` step's env only (as the variable of the same
name), and compiles nothing; the workflow is triggered only by a push of
`deckpilot.<name>--v*` tags and an input-less `workflow_dispatch` (no
`pull_request`, `pull_request_target`, `workflow_run`, `workflow_call`,
schedule, inputs or event payloads); `verify` has no secret and needs both
signing jobs, and `release` needs `verify`.

The key test `official-test-sign.yml` is held to the same rules (its key
jobs' condition names its own tags,
`github.repository == 'knittingcode/deckpilot-plugins' && github.event_name == 'workflow_dispatch' && github.ref_type == 'tag' && startsWith(github.ref, 'refs/tags/deckpilot.publisher-test--v')`),
plus: `workflow_dispatch` only, no `release` job, no write permission, no
release command (`release-sign`, `release sign`, `release-upload`,
`gh release`), every artifact kept one day. Its `gate` and every key job
need what `official-release.yml`'s do; see
[Key test](#key-test-of-the-publisher-keys).

`tools/check-publisher-pin.py` (Repository hygiene, a required check)
fetches DeckPilot at `tools/deckpilot.env`'s commit (git only) and refuses
a `first-party.json` there with fewer than two distinct keys or a
threshold below 2, and any change that would make either `verify` job
compare against another file: both fetch the pinned DeckPilot and run
`release-verify` or `test-verify`, which read exactly that file and
require every signer to be one of its keys, and nothing passes `--keys`.

`publish.yml` (the registry) excludes these tags, and the key test's
(`deckpilot.publisher-test--v*`; `tools/resolve-tag.sh` refuses them too).

## What the owner must do before the first release

Not done by anyone yet; creating or rotating these secrets is the owner's:

1. Create the **two** publisher keys offline, each with its own strong
   password (under the default policy each by its own holder, on separate
   machines; under the single-maintainer exception both by the owner):
   `deckpilot-registry keys generate --role publisher --out publisher-a.key`
   (and `publisher-b.key`), or `minisign -G`; keep encrypted offline
   backups. Note each key id, 16 uppercase hex:
   `python3 -I tools/lib/minisign_keyid.py publisher-a.key.pub` (the same
   id the `.pub` file's comment `minisign public key: <KEYID>` names).
2. In the environment `official-release` (deployment tags
   `deckpilot.*--v*` only, administrators cannot bypass; under the
   single-maintainer exception no required reviewer, see
   [the settings](../docs/release-governance.md#settings-of-the-exception))
   add the secrets
   `DECKPILOT_PUBLISHER_KEY_A` (key A's secret key file text) and
   `DECKPILOT_PUBLISHER_KEY_A_PASSWORD`, `DECKPILOT_PUBLISHER_KEY_B` and
   `DECKPILOT_PUBLISHER_KEY_B_PASSWORD`. Nothing else holds them.
3. Leave `OFFICIAL_RELEASE_REQUIRE_REVIEWERS` and
   `OFFICIAL_RELEASE_REQUIRE_PREVENT_SELF_REVIEW` unset while there is one
   maintainer (set, they fail closed until a second maintainer is listed;
   [transition](../docs/release-governance.md#transition-to-team-governance)).
4. Pin both public keys with `threshold: 2` in DeckPilot's
   `crates/deckpilot-plugin-registry/publisher/first-party.json` in a
   reviewed pull request, then move `tools/deckpilot.env` here to that
   commit (`verify` refuses a DeckPilot pinning fewer than two keys or a
   lower threshold). **Done 2026-11-21**: key A `BDCDC80985EB60B5`, key B
   `8C3C4E42700FA702`, threshold 2 (DeckPilot
   `docs/marketplace/publisher-signature.md`, "Provisioning"). Both keys
   are held in one 1Password vault of one account, the owner's: no
   independent custody, an accepted risk of the single-maintainer
   exception; independent custody needs a second maintainer holding key B.
   Then run the [key test](#key-test-of-the-publisher-keys) once.
5. Have the security review of DeckPilot's
   `docs/marketplace/publisher-review-request.md` done (it also decides
   whether the privileged-kinds gate may open for Wave C).
6. Set the repository variable `OFFICIAL_RELEASE_ENABLED` to `true`.

Decisions only the owner can make (nothing here changes live settings):

- **Who may approve a signing run.** Decided 2026-11-21: the owner alone,
  by creating the tag (tag authority,
  [docs/release-governance.md](../docs/release-governance.md)).
  `check-environment.sh official-release` accepts the active, admin-only
  tag ruleset *Protect tags* as the authorization, or a required reviewer
  if one is listed. The repository variables
  `OFFICIAL_RELEASE_REQUIRE_REVIEWERS` (for example `2`: at least two listed
  reviewers) and `OFFICIAL_RELEASE_REQUIRE_PREVENT_SELF_REVIEW` (`true`:
  the environment's "Prevent self-review" must be on) are unset; they are
  for a second maintainer. GitHub then still waits for **one** approval,
  from a listed reviewer other than the person who started the run: one
  initiator and one approver, not two approvals. Set the environment
  first, then the variables.
- **Required checks.** The `main` ruleset requires six checks; *Official
  plugins* (the official/ pipeline and the two independent builds) is not
  among them. Adding *Build, test, check and package official plugins*,
  *Two independent builds are byte-identical* and *Build, test and package first-party plugins* to
  the required checks of the *Protect main* ruleset only adds conditions
  (nothing is weakened), and makes `check-required-checks.sh` hold every
  release to them. Changing a ruleset is the owner's.

## Key test of the publisher keys

`official-test-sign.yml` proves that the secrets stored in
`official-release` are the two keys DeckPilot pins and that their
passwords unlock them, without signing anything that could ever be a
release. It signs DeckPilot's fixed key test message of run `<n>`
(`deckpilot-registry release test-sign --run <n>`: a text that is not a
package, trusted comment `deckpilot-publisher-test v1 role:test run:<n>
sha256:... size:...`, another domain than a release's
`deckpilot-publisher v1 role:release ...`; the command takes no file to
sign), with key A in `sign-a` and key B in `sign-b`, each exactly as
`official-release.yml` signs (environment `official-release`, one key per
job, the prebuilt CLI installed after its sha256 check, nothing compiled).
`verify`, without any secret, checks that both key ids are in DeckPilot's
`first-party.json` at the pin, that `release test-verify` with the keys
compiled into the pinned build (threshold 2, never `--keys`) accepts both
and refuses each alone, and that `release verify` **refuses** the two
signatures as a release of every official plugin id and version
(DeckPilot's `a_key_test_signature_is_never_a_release_signature` tests the
same in the verifier). Only the two signatures (and the cli job's
binaries) are uploaded, as artifacts kept one day; nothing is released,
tagged or published, and no job has a write permission.

The environment's deployment policy is unchanged: `official-release`
deploys `deckpilot.*--v*` tags, which the key test's dedicated tag
`deckpilot.publisher-test--v<n>` matches. `publish.yml`, `resolve-tag.sh`
and `official-release.yml` never act on it.

**Owner steps (each run):**

1. Prerequisites, as for a release: the four secrets in `official-release`
   (present), and the gate's settings met: under the single-maintainer
   exception no required reviewer and the reviewer variables unset, the
   tag being authorized by *Protect tags* (which covers
   `deckpilot.publisher-test--v<n>`).
2. Pick the next unused run number `<n>` (1 to 9999; `git ls-remote --tags
   origin 'deckpilot.publisher-test--v*'`) and create the tag on the
   current `main` (tags are admin-only):
   ```sh
   git fetch origin main
   git tag deckpilot.publisher-test--v<n> origin/main
   git push origin deckpilot.publisher-test--v<n>
   ```
   Pushing it starts nothing.
3. Start the key test on that tag:
   `gh workflow run official-test-sign.yml --ref deckpilot.publisher-test--v<n>`
4. When `gate` passes, `sign-a` and `sign-b` start (with a required
   reviewer listed, they first wait for its approval).
5. `verify` passes and its summary names both key ids, DeckPilot's
   commit and the sha256 of `first-party.json`. A failure in `sign-a` or
   `sign-b` means that secret or its password is wrong; a failure in
   `verify` that a stored key is not a pinned key.
6. Optional: delete the tag afterwards
   (`git push origin :refs/tags/deckpilot.publisher-test--v<n>`); use a
   new `<n>` for the next run.

**What a pass proves:** each stored secret key decrypts with its stored
password and is one of the two keys pinned in DeckPilot at
`tools/deckpilot.env`'s commit, and the two are distinct (threshold 2).
It proves nothing about custody (both keys are in one vault of one
account, the owner's: not independent custody) and releases nothing.

Then the first plugin moves (Wave B): its source under `official/<name>`
at a new patch version, listed in `plugins.json` with its permissions; a
release tag; and in DeckPilot its `artifacts.json` entry.
