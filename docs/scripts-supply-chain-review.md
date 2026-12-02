# Supply-chain review: the C code in deckpilot.scripts

An independent review of the third-party C code that `official/scripts`
(`deckpilot.scripts` 0.1.0, plugin API 1.14; held at 1.13 when this review was made, released since the pin of DeckPilot `ca33f86f`) links into its wasm
module: QuickJS-NG through the `rquickjs` crates, and the prebuilt
wasi-libc archive that `rquickjs-sys` vendors. The reviewer wrote none of
the Scripts code, in either repository.

- **Current review:** 2026-11-30, of `rquickjs` **0.15.0**.
- **Earlier review:** 2026-11-30, of `rquickjs` 0.14.0. See "History" at
  the end.
- **Scope:** the sources' provenance and integrity, licenses, known
  vulnerabilities, build reproducibility, and what the module can reach on
  the host.
- **Not in scope:** a line-by-line audit of QuickJS or wasi-libc, the
  plugin's own Rust code, and the agent's Scripts bridge, which has its
  own review in DeckPilot.

## Verdict

**Acceptable for the release path. No finding of MEDIUM or worse is
open.** M1 (an outdated QuickJS-NG snapshot) is resolved by the move to
`rquickjs` 0.15.0.

- Every vendored byte matches its upstream source. The crates match the
  rquickjs `v0.15.0` tag, and QuickJS-NG matches the commit that tag pins
  (`d06a85c1`, 48 commits after v0.18.0). `libc.a` matches the wasi-sdk 24
  release and is unchanged from 0.14.0.
- The licenses are permissive and their notices ship in
  `official/scripts/LICENSE`.
- No published advisory affects the vendored code.
- The module imports only `deckpilot_v1.host_call`.
- CI's two independent builds must be byte-identical on this change (§4).

| # | Severity | Finding | Status |
| --- | --- | --- | --- |
| M1 | MEDIUM | The vendored QuickJS-NG was an untagged snapshot (v0.16.2 + 26 commits) that predated upstream memory-safety fixes | **Resolved** by rquickjs 0.15.0 (§3) |
| L1 | LOW | `libc.a` is a prebuilt binary (wasi-sdk 24, 2024), linked without being rebuilt from source here | Accepted. The bytes equal the upstream release's (§1.3), and no linked member does I/O (§5). Record its sha256 in the reviewed sources with the privileged policy entry |
| L2 | LOW | `rquickjs-sys`'s `build.rs` can download the wasi-sdk with `curl` at build time | Unchanged in 0.15.0 and not taken. It runs only for `target_os = "wasi"`; this build is `wasm32-unknown-unknown` and native tests |
| L3 | LOW | New in 0.15.0: the wasm shim's `getentropy` seeds QuickJS-NG's hash keys and `Math.random` with xorshift64* from the clock, which is the agent's time of the run (`src/clock.rs`) | Accept. `Math.random` was never cryptographic. A predictable hash seed only helps a script slow down its own run (hash flooding), within its instruction, time and memory limits. The shim avoids wasi-libc's `random_get` import |
| I1 | INFO | The module exports `__rquickjs_host_now_us` (from `src/clock.rs`) besides the `dp_*` ABI | Harmless: a pure function, and the host calls only the ABI's exports |
| I2 | INFO | 0.15.0 removed `Ctx::execute_pending_job`, which the plugin used to step through jobs one at a time against a job budget | Ported: the plugin steps with QuickJS's `JS_ExecutePendingJob` itself (one small, documented `unsafe` function), so every job counts against the budget (100,000) as before; an endless chain, a recursive `queueMicrotask` and a self-resolving thenable all end as `limit` (§6) |

## 1. Where the code comes from, and whether it matches upstream

The repository vendors nothing itself. The C code arrives in the
`rquickjs-sys` crate from crates.io, pinned by `official/Cargo.lock`
(`rquickjs = "=0.15.0"` in `official/scripts/Cargo.toml`;
`official/deny.toml` bans a second copy). The review downloaded each
upstream into an empty directory and compared every file.

### 1.1 The crates

| Crate | sha256 of the `.crate` (equals `Cargo.lock`'s checksum) | `.cargo_vcs_info.json` |
| --- | --- | --- |
| `rquickjs` 0.15.0 | `7a4dcc7db1e888829a16605ecec1c3a9a77aced8f768f2edd8206aabfeeef5eb` | `65683b3eb73a1818287357ddf2c3fddd23d281d4`, path `""` |
| `rquickjs-core` 0.15.0 | `4e1d41096cc0f517c0549e590c4aeca7ddde905b5e8db4a30b184210378f5bc5` | same commit, `core` |
| `rquickjs-sys` 0.15.0 | `a0204d8d85764c3e52c58764a91cfcd962d4f3eeb7cba6f37f570e86d4c3a940` | same commit, `sys` |

`65683b3e` is the `v0.15.0` tag of DelSkayn/rquickjs (2026-11-27).
`diff -r` of each crate against that tag's directory found only cargo's
packaging files: `.cargo_vcs_info.json`, `Cargo.lock`, `Cargo.toml.orig`,
and the normalized `Cargo.toml`. `Cargo.toml.orig` equals the tag's
`Cargo.toml` byte for byte.

**What changed for this build since 0.14.0.**
- **`wasm-shim/shim.c`** gains `getentropy`, clock-seeded (L3).
- **`wasm-shim/include/fcntl.h`** is new and empty. QuickJS-NG now
  includes `<fcntl.h>` unconditionally, and the empty header keeps
  wasi-libc's `open` members out of the link.
- **`build.rs`** adds that include path, `-latomic` for 32-bit Linux
  targets only, and MSVC flag handling. The `wasm32-unknown-unknown`
  path is otherwise as before.

### 1.2 QuickJS-NG

`sys/quickjs` is a git submodule. At `v0.15.0` it points to quickjs-ng
commit `d06a85c11f3cb8827be25414bcfe14eca40faf4e` (2026-11-23). The
header says 0.18.0, and the commit is 48 commits after the `v0.18.0` tag
(GitHub compare API). `diff -r` of the crate's `quickjs/` against that
commit's archive (sha256
`e81b5a455a16925ad2bf6dc4d026a915dfc572bddd449a685b518219561c10af`) is
**identical**. Nothing is patched.

**The `test262` folder.** GitHub's archive of a commit contains an
**empty `test262/` directory**, the unfetched submodule, which the crate
does not have. `diff -r` therefore reports one line, "Only in
quickjs-<commit>: test262". That is expected, not a mismatch. The same
holds for the 0.14.0 comparison.

### 1.3 wasi-libc

`sys/vendor/wasi-libc` (`lib/libc.a` and 43 headers) is **byte-identical
between `rquickjs-sys` 0.14.0 and 0.15.0** (`diff -r`).

- `libc.a`'s sha256 is
  `566b9d6322cb3f339963cb1e6719b0bb0c932724fafa3418cf6aebe763dc2036`.
- That is `lib/wasm32-wasi/libc.a` of the wasi-sdk-24 release's
  `wasi-sysroot-24.0.tar.gz` (asset sha256
  `35172f7d2799485b15a46b1d87f50a585d915ec662080f005d99153a50888f08`),
  as verified for 0.14.0. The headers match too, apart from the
  documented patch in `wasi/api.h`.

## 2. Licenses

| Component | License | Notice in `official/scripts/LICENSE` |
| --- | --- | --- |
| QuickJS-NG | MIT (`quickjs/LICENSE`, the same text as in 0.14.0) | yes |
| rquickjs, rquickjs-core and rquickjs-sys 0.15.0 | MIT (the same text) | yes |
| wasi-libc | MIT / Apache-2.0 WITH LLVM-exception / Apache-2.0, used under MIT | yes |
| musl (in wasi-libc) | MIT, with the BSD-2-Clause and other permissive notices of its parts | yes |
| cloudlibc (in wasi-libc) | BSD-2-Clause | yes |
| dlmalloc (in wasi-libc) | CC0 | named |

All are permissive. `official/deny.toml` (cargo-deny 0.21.0 in CI)
enforces the Rust side. It sees the vendored C as part of
`rquickjs-sys`'s MIT, which is why the LICENSE file carries the C notices
by hand.

## 3. Known vulnerabilities, and M1

Sources checked on 2026-11-30:
- the GitHub security advisories of quickjs-ng/quickjs (10, the same as
  before) and DelSkayn/rquickjs (0);
- OSV for the crates `rquickjs`, `rquickjs-core` and `rquickjs-sys` at
  0.15.0 (none), for the vendored commit `d06a85c1` (none), and for the
  git repository quickjs-ng/quickjs (8 CVEs, every one fixed before
  v0.16.0);
- RustSec through cargo-deny in CI.

Every published advisory is fixed in the vendored code. Each has a fix
version of 0.16.0 or older, or a fix commit that is an ancestor of
`0fdea21f`, which is itself an ancestor of `d06a85c1`.

**M1, resolved.** The 0.14.0 snapshot (`0fdea21f`, v0.16.2 + 26 commits)
lacked memory-safety fixes that upstream made without advisories. Moving
to **the v0.18.0 tag alone would not be enough.** These five further
use-after-free fixes landed after v0.18.0 and before `d06a85c1`, and all
are in the vendored code now:

1. `b15a5f1a`: "Fix use-after-free in Map.prototype.clear and
   Set.prototype.clear". A script can reach it.
2. `b3f39346`: "Fix use-after-free in
   FinalizationRegistry.prototype.unregister". A script can reach it.
3. `9520aeba`: "Fix use-after-free of a generator captured during its
   prologue". A script can reach it.
4. `a71d444b`: "Fix use-after-free of a module that failed to resolve".
5. `c40c431f`: "Fix use-after-free of a module with a pending top-level
   await".

The last two are not reachable here: there is no module loader, and a
script is not a module. Lifetime fixes in the same range:
- `3d5cb148`: RegExp deletion bytecode lifetime;
- `e22ce4de`: Array.find value ownership.

Fixes between `0fdea21f` and v0.18.0, also included:
- "Fix use-after-free when JS_NewContext runs out of memory";
- "Fix UAF when freeing WeakMap with symbol values" (#1844);
- "Check for property deletion when accessing in `with`" (#1722);
- "Make OOM exceptions uncatchable" (#1810) and "Make InternalErrors
  uncatchable" (#1814);
- "Fix infinite loop on allocation failure in unicode_script()".

The range also hardens hashing:
- keyed and seeded hashes for strings, shapes, atoms, and Map and Set
  keys;
- limits on properties, closure variables and captured variables.

**Impact of any future QuickJS bug (bounded).** Memory corruption in
QuickJS stays in the module's linear memory. The worst case is a script
that takes over the guest's own code, such as the prelude, the log caps
or the guest-side budgets. It still has only the one host import (§5):
every operation is decided again by the broker and the agent within the
user's `scripts` grant, and the wasmtime host enforces fuel, epoch
deadline and memory.

## 4. Build reproducibility

- **QuickJS** is compiled from source on every build. The compiler is the
  pinned clang 19 from Ubuntu's archive (`tools/official.sh`
  `WASM_CLANG_VERSION_LINE`). `llvm-ar` is the pinned Rust toolchain's,
  and path prefixes are mapped. No C flags come from the environment.
- **CI evidence:**
  - **0.14.0:** run 46508598156 on `e6ef152`. Builds A and B were
    byte-identical: module sha256 `58bb9869…8f41`, 1,267,643 bytes.
  - **0.15.0:** this change's own "Two independent builds are
    byte-identical" job must pass before merging. Its module hash is in
    that job's log and in the PR.
- **`libc.a`** is not rebuilt (L1). It is unchanged from 0.14.0.
- **The network at build time:** `rquickjs-sys` downloads the wasi-sdk
  only for `target_os = "wasi"` (L2).
- **A local cross-check** with Apple clang 21 built a module of 2,030,464
  bytes (another compiler and profile, not release evidence). It was used
  for §5.

## 5. What reaches the host

- **One import.** `tools/check-wasm-imports.py` (CI, every build) and this
  review's own parse of a locally built 0.15.0 module both find exactly
  one import, `deckpilot_v1.host_call`.
- **The shim's two former imports are gone:**
  - `env.__rquickjs_host_now_us` is resolved inside the module by
    `src/clock.rs`;
  - the new `getentropy` replaces wasi-libc's `random_get` (L3).
- **Linked libc members.** From the module's name section, 2,824
  functions: memory, string, math, `snprintf`-family formatting into
  buffers, `strtod`, the shim's clock and `getentropy`. Absent: `iconv`,
  `fopen`, `open`, sockets, `getenv`, `environ`, `random_get` and every
  `__wasi_*` call.
- **Exports:** `memory`, the `dp_*` ABI, and `__rquickjs_host_now_us`
  (I1).
- **The host refuses anything else.** DeckPilot's wasmtime host loads a
  module only if every import is `deckpilot_v1.host_call` with its exact
  type (`plugins/runtime/crates/host/src/engine.rs`, `check_imports`).
  The broker answers the Scripts bridge only for `deckpilot.scripts`,
  only within its `scripts` grant (`plugins/runtime/crates/broker/src/lib.rs`,
  `SCRIPTS_PLUGIN`, `decide_script`), and the agent's executor checks
  each operation again.

## 6. The port to 0.15.0 (I2)

rquickjs 0.15.0 replaced `Ctx::execute_pending_job` (one job, `bool`)
with `Ctx::drain_jobs` (the whole queue, `Result<(), JobError>`). The
plugin needs one step per job, both for its job budget and to see a stop
between jobs, so `src/runtime.rs` steps with QuickJS's own
`JS_ExecutePendingJob`.

- **One `#[allow(unsafe_code)]` function** (`execute_pending_job`),
  documented with its safety argument:
  - it runs inside `Context::with`, so the runtime's lock is held;
  - QuickJS lends the job's context without a reference, as rquickjs'
    own `job_error::execute_pending_job` reads it;
  - a failed job's pending exception is taken and dropped through
    rquickjs' safe `Ctx::catch` (the runtime has exactly one context).

  Like `src/clock.rs`, it is the only unsafe code in the plugin besides
  rquickjs. The crate stays `#![deny(unsafe_code)]`.
- **Every job counts**, whatever it is: a promise reaction, a thenable's
  resolution or a `queueMicrotask` callback. The budget is per phase, as
  in 0.14.0: `MAX_JOBS` (100,000) while the script's promise settles, and
  again for what it left queued, so about 200,000 per run at most. Past it the
  run ends as `limit`, "the job budget ran out".
- **Tests:** `a_promise_that_runs_out_of_jobs_says_so` (unchanged since
  0.14.0) and `microtasks_and_a_self_resolving_thenable_run_out_of_jobs`.
  The second covers a recursive `queueMicrotask`, in the background and
  awaited, and a thenable that resolves with itself, in the background
  and as the script's value. Each ends as `limit` within seconds.
- **A first port was refused in review.** It counted promises created
  with QuickJS's promise hook (`Init`). Jobs that create no promise
  (`queueMicrotask`, a self-resolving thenable) ran past that budget with
  flat memory until the run's time limit. Counting jobs, as above,
  replaced it.

## 7. Before Scripts leaves `held`

1. Record the reviewed bytes, meaning the crate checksums of §1.1 and
   `libc.a`'s sha256, with the privileged policy entry, as
   `official/scripts/README.md` "Before the release" requires. Done:
   DeckPilot's `publisher/reviewed/deckpilot.scripts-0.1.0/vendored-c.json`
   (knittingcode/deckpilot#576), which `tools/check-official.py` holds
   `official/Cargo.lock` to (the crate checksums, so the vendored `libc.a`
   with them).
2. Keep `tools/check-wasm-imports.py` and the two-build comparison
   required for the Scripts module. Done: `official.sh` package and the
   two independent builds of `official.yml` and `official-release.yml`,
   which install the same wasm32 C toolchain.
3. On any later `rquickjs` update, repeat §1–§6, including the
   comparison against the pinned QuickJS-NG commit and the empty
   `test262/` directory note.

### Commands, reproducible by anyone

```sh
# crate checksums (cargo cache) against official/Cargo.lock
shasum -a 256 ~/.cargo/registry/cache/*/rquickjs{,-core,-sys}-0.15.0.crate
# the QuickJS-NG commit rquickjs v0.15.0 pins
gh api 'repos/DelSkayn/rquickjs/contents/sys/quickjs?ref=v0.15.0' -q .sha
# compare (each archive in its own empty directory). Expect exactly one
# line, "Only in quickjs-d06a85c…: test262", the archive's empty submodule
diff -r rquickjs-sys-0.15.0/quickjs quickjs-d06a85c11f3cb8827be25414bcfe14eca40faf4e
diff -r rquickjs-sys-0.15.0 rquickjs-65683b3eb73a1818287357ddf2c3fddd23d281d4/sys
# the vendored wasi-libc, unchanged since 0.14.0
diff -r rquickjs-sys-0.14.0/vendor rquickjs-sys-0.15.0/vendor
shasum -a 256 rquickjs-sys-0.15.0/vendor/wasi-libc/lib/libc.a
# the module's imports
python3 -I tools/check-wasm-imports.py <deckpilot_scripts.wasm>
```

## History

**0.14.0 (first review, deckpilot-plugins #111).**
- **Byte-for-byte checks:**
  - `rquickjs` 0.14.0 equalled its `v0.14.0` tag (`d7ef5eea`), with crate
    checksums `a0a22bf7…`, `6657979a…` and `cee271d0…`.
  - QuickJS-NG equalled `0fdea21f` (v0.16.2 + 26), apart from the empty
    `test262/`.
  - `libc.a` equalled the wasi-sdk 24 release's.
- **Reproducibility:** CI's two builds were byte-identical (`58bb9869…`).
- **Findings:** M1 (MEDIUM, the outdated snapshot, resolved above), L1,
  L2 and I1.
