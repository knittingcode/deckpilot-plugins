# Trust model

DeckPilot trusts this registry **only through signatures it verifies
itself**, against root public keys built into the application. Where the
files are hosted (GitHub Pages, GitHub Releases) and TLS are not part of
the trust: a compromised or impersonated host can withhold updates, which
clients detect as staleness, but cannot make clients accept anything. The
rules below are implemented by `RegistryClient` in DeckPilot
`crates/deckpilot-plugin-registry` and are exactly what `verify-site` runs
before every deploy.

## Roles and keys

All signatures are minisign (Ed25519). Every trusted comment starts with
`deckpilot-registry v1 role:` and must match exactly, so a signature of one
role, seq or key set never passes as another, and a DeckPilot application
updater signature never passes as a registry signature (or the reverse).

| Role | Signs | Trusted comment | Private key lives | Compromise means |
| --- | --- | --- | --- | --- |
| root (v1 plan: 2 keys, threshold 1, U-10) | `keys/<n>.json` | `… role:keys version:<n>` | **offline only**: the owner's machine and an offline backup; never in GitHub | full registry trust until a DeckPilot release ships new roots |
| index | `index/<seq>.json` | `… role:index seq:<seq> keys:<n>` | secret `REGISTRY_INDEX_KEY` of environment `registry-release` (release-tag runs only; tags are admin-only) | malicious listings until rotation; every use needs an admin-created release tag on a reviewed `main` commit whose required checks passed |
| timestamp | `timestamp.json` | `… role:timestamp seq:<seq> keys:<n>` | secret `REGISTRY_TIMESTAMP_KEY` of `registry-release` and `registry-timestamp` | freezing or delaying only: it cannot point at an index the index key did not sign |
| storefront (planned; signed by the **index** key, not a new role) | `storefront/<seq>.json`, which pins the listings, the editorial document and the media by sha256 and is bound to `index/<seq>.json` by path, sha256 and length | `… role:storefront seq:<seq> keys:<n>` | the index key, in the same `sign` job and environment | the index key's (above); a storefront by itself can only change copy, art and placements, never install, trust or badge data, which come only from the index and details ([storefront.md](storefront.md)) |

A key set whose roles share a key is refused, so the unattended timestamp
key can never act as the index key or a root. The index and timestamp
thresholds are 1.

The storefront (Marketplace listings, editorial placements and media) is
not built or served yet: [storefront.md](storefront.md) has the inputs and
the rollout. It adds no role to the key set, because clients up to v0.12
refuse a key set with an unknown field; it is signed by the index key under
its own exact trusted comment, so an index signature never passes as a
storefront signature or the reverse, and old clients never request it.
Editorial is maintainer-only input (`editorial/`), and a storefront can
only name plugins that the verified index already lists.

## What a client checks

1. **Key sets.** From the embedded roots, `keys/1.json`, `keys/2.json`…
   while they exist. Each needs a threshold of signatures from the previous
   root role, and from the new one if the roots change.
2. **Timestamp** (`timestamp.json`, at most 4 KiB). Signed by the current
   timestamp key; names the current key set; `expires - signed_at` at most
   **14 days**; unexpired (`now < expires + 5 min`); `seq` at least the
   stored seq and, at an equal seq, the same index hash.
3. **Index** (`index/<seq>.json`, at most 4 MiB). Only when the timestamp's
   reference changes; length and sha256 must equal the timestamp's before
   parsing; signed by the index key; same seq and key set; fixed download
   prefix; content-addressed details; revocations cumulative.
4. **Detail** (`plugins/<id>/<sha256>.json`, at most 256 KiB). Length and
   sha256 against the index; versions strictly increasing; package URLs
   under `…/releases/download/<id>--v<version>/`.
5. **Package.** sha256 and size must equal the pins in the detail before
   it is unpacked; then the package checks of `deckpilot-plugin-package`
   (manifest digest, permissions byte-for-byte, `plugin.wasm` ABI 1).

## First-party plugins (`deckpilot.*`)

`deckpilot` is DeckPilot's own publisher, reserved everywhere else
(DeckPilot B6, `crates/deckpilot-plugin-registry/PUBLISHING.md`, "First-party
plugins"). A client installs a `deckpilot.*` plugin from this registry only
when, before any download:

1. the current key set, signed by the **root** role, carries
   `"first_party": {"namespaces": ["deckpilot"]}` (`keyset init
   --first-party` or `keyset rotate --first-party`); and
2. the verified index lists the publisher `deckpilot` with `verified: true`
   (`registry/publishers/knittingcode.json`); and
3. the package passes the first-party manifest rules
   (`Manifest::validate_first_party`).

The online index key alone therefore cannot open the namespace: it takes
the offline root ceremony. Every other reserved publisher stays refused.
The plugins the application bundles (<!--fact:bundled.ids-->`deckpilot.docker`, `deckpilot.git`, `deckpilot.github`, `deckpilot.gitlab`, `deckpilot.jira`, `deckpilot.key-effects`, `deckpilot.notifications`, `deckpilot.projects`, `deckpilot.scripts`, `deckpilot.workflows` and `deckpilot.workspace`<!--/fact-->) keep their
pinned-digest trust in the application bundle. The agent takes one from a
registry only as a release signed by the first-party publisher keys
compiled into it (two, threshold 2, since DeckPilot
<!--fact:registry.min-host-->0.11.0<!--/fact-->), verified before install
(knittingcode/deckpilot#378). This registry serves only the ones without a
privileged kind, promoted from verified releases
([official-marketplace.md](official-marketplace.md)); *Submission rules*
refuses community records for them. Only the owner's pull requests may
change `deckpilot.*` records.

Withdrawing the authorization is `keyset rotate --no-first-party`, signed
by a root, published together with a `revoke` (or `yank`) of every offered
`deckpilot.*` version; installed copies keep running unless revoked with
`disable`.

## Freshness and expiry

The **timestamp governs freshness**. It is signed for 7 days and re-signed
daily (`refresh-timestamp.yml`); clients refuse one valid for more than 14
days, so a stolen timestamp key cannot stretch a freeze. `index.expires` is
only checked to be after `generated_at` (the DeckPilot crate's decision 1):
the index is pinned by hash from the timestamp, and seq is monotonic. When
the stored timestamp expires, clients show the registry as stale, refuse
installs and updates, and keep running installed plugins with revocations
enforced.

## Rollback and freeze protection

- **Rollback**: `seq` never goes down. A client keeps the highest seq and
  the current key set; an older timestamp or index is refused even if
  validly signed. `verify-site --state` in `publish.yml` proves before every
  deploy that an existing client accepts the new site.
- **Equivocation**: at the same seq, a timestamp must pin the same index.
- **Freeze**: bounded by the timestamp's expiry plus 5 minutes of skew
  (7 days with the daily schedule, 14 at most).
- **Clock tricks**: clients keep a clock floor from the newest verified
  `signed_at`; setting the clock back does not revive an expired timestamp.

## Revocation

`registry/revocations.json` lists `{id, versions | "*", action, reason,
advisory?, at}`:

| Action | Installed copy | New installs and updates |
| --- | --- | --- |
| `yank` (also `yank` on a version) | keeps running, with a notice | not offered |
| `disable` | stopped, disabled with the reason and advisory | refused |

Revocations are **cumulative**: a new index must keep every published
revocation at least as strong (`disable` covers `yank`; `"*"` is only
covered by `"*"`). The tool, the `sign` job and clients all refuse to drop
one. The only way to lift a revocation is a root-signed key set with
`seq_floor_reset: true`, after which the next index may drop revocations
once. That is the index-key compromise recovery, done in an offline root
ceremony. Revocations reach clients at their next successful refresh;
they are enforced offline from then on.

## Rotation and recovery

| Event | Procedure |
| --- | --- |
| Rotate the index or timestamp key | offline: new key; `keyset rotate --index NEW.pub` (or `--timestamp`); `keyset sign` with a root; PR adding `keys/<n+1>.json(.minisig)`; replace the environment secret; publish with a `registry--v…` tag (the key set, a new index and timestamp deploy together) |
| Index-key compromise | as above with `--seq-floor-reset` (`--seq-floor` = last legitimate seq); `lift-revocation` for revocations the attacker added; republish |
| Timestamp-key compromise | as above for `--timestamp`; the impact was limited to freezing |
| Root rotation | `keyset rotate --root …`, signed by the current and the new roots |
| Root loss or compromise | a DeckPilot application release with new embedded roots (outside this repository) |
| Withdraw the first-party authorization | `keyset rotate --no-first-party`, signed by a root; `revoke` (or `yank`) the offered `deckpilot.*` versions; publish with a `registry--v…` tag |

## Repository protections this relies on

- Ruleset on `main`: pull request required, every required check passed
  on an up-to-date branch, review threads resolved, squash only, linear
  history, no force push or deletion, and no bypass actor (since
  2026-12-17; before, the admin could bypass through a pull request). It
  requires no approving review: there is one maintainer, who reviews every
  change before merging ([review-policy.md](review-policy.md)). The admin
  could still change the ruleset itself; GitHub records that in the audit
  log.
- Ruleset on tags: creating, updating and deleting any tag is restricted to
  the admin role, so only the owner can start `publish.yml`.
- `registry-release` deploys only for tags `*--v*`, administrators cannot
  bypass it, and it needs no reviewer: the admin-only tag ruleset is the
  authorization. `publish.yml` `gate` checks all of this, and that every
  required check of `main` passed for the tagged commit, before `sign`
  (tools/check-environment.sh, tools/check-required-checks.sh).
- `registry-timestamp` deploys only from `main`; `_site.yml`
  `timestamp-gate` checks it and main's ruleset before signing.
- CODEOWNERS covers workflows, `tools/`, `schemas/`, `keys/`, `registry/`
  and the policy documents.
- No secret is reachable from a pull request: `validate.yml` uses no
  environment, and forks get no secrets.

## Current status

The production registry is live. Key set 1 comes from the key ceremony of
2026-11-17 ([`keys/README.md`](../keys/README.md)): two offline roots
(threshold 1), the index and timestamp keys as secrets of
`registry-release` and `registry-timestamp`, and `first_party` authorizing
the namespace `deckpilot`. The public site serves the Marketplace website
around the signed `/v1/` (key set, timestamp, indexes, details), and the
timestamp is re-signed daily. Only `deckpilot.*` plugins are signed
(`tools/check-first-party-only.sh`; [third-party-readiness.md](third-party-readiness.md)).
No storefront is signed or served yet ([storefront.md](storefront.md#rollout)).
Registries signed with throwaway keys exist only inside CI jobs and are
discarded.
