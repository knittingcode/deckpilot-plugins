# Supply-chain review: the C code in deckpilot.scripts

An independent review of the third-party C code that `official/scripts`
(`deckpilot.scripts` 0.1.0, held at plugin API 1.13) links into its wasm
module: QuickJS-NG through the `rquickjs` crates, and the prebuilt
wasi-libc archive that `rquickjs-sys` vendors. The reviewer wrote none of
the Scripts code, in either repository.

- **Date:** 2026-11-30.
- **Repository state:** deckpilot-plugins `e6ef152` (main);
  `official/Cargo.lock` as there.
- **Scope:** the sources' provenance and integrity, licenses, known
  vulnerabilities, build reproducibility, and what the module can reach on
  the host.
- **Not in scope:** a line-by-line audit of QuickJS or wasi-libc, the
  plugin's own Rust code, and the agent's Scripts bridge, which has its
  own review in DeckPilot.

## Verdict

**Acceptable for the release path, with one MEDIUM finding (M1) to
resolve before `held` is removed.** No HIGH or CRITICAL finding.

- Every vendored byte matches its upstream source. The crates match the
  rquickjs `v0.14.0` tag, and QuickJS-NG matches the commit that tag pins.
  `libc.a` matches the wasi-sdk 24 release.
- The licenses are permissive and their notices ship in
  `official/scripts/LICENSE`.
- No published advisory affects the vendored code.
- The module is reproducible in CI.
- The module imports only `deckpilot_v1.host_call`.

M1 is about the age of the QuickJS-NG snapshot. Memory-safety fixes
landed upstream after it. Their impact is contained by the wasm sandbox
and by the agent deciding every operation, but the release should not
ship a snapshot with known, fixed use-after-free bugs when a newer
`rquickjs` already carries the fixes.

| # | Severity | Finding | Recommendation |
| --- | --- | --- | --- |
| M1 | MEDIUM | The vendored QuickJS-NG is an untagged snapshot, v0.16.2 + 26 commits. Upstream fixed memory-safety bugs after it that a script can reach, with no advisory issued for them | Before P9: move to `rquickjs` 0.15.0, whose QuickJS-NG includes v0.18.0, and repeat §1–§4 for the new bytes |
| L1 | LOW | `libc.a` is a prebuilt binary (wasi-sdk 24, 2024), linked without being rebuilt from source here | Accept. The bytes equal the upstream release's (§1.3), and no linked member does I/O (§5). Record its sha256 in the reviewed sources when Scripts joins the privileged policy, as the README requires |
| L2 | LOW | `rquickjs-sys`'s `build.rs` can download the wasi-sdk with `curl` at build time | Not taken by this build. It runs only for `target_os = "wasi"`; this build is `wasm32-unknown-unknown` and native tests. Keep the target as it is, and add a check if a WASI target is ever added |
| I1 | INFO | The module exports `__rquickjs_host_now_us` (from `src/clock.rs`) besides the `dp_*` ABI | Harmless: it is a pure function, and the host calls only the ABI's exports |

## 1. Where the code comes from, and whether it matches upstream

The repository vendors nothing itself. The C code arrives in the
`rquickjs-sys` crate from crates.io, pinned by `official/Cargo.lock`
(`rquickjs = "=0.14.0"` in `official/scripts/Cargo.toml`;
`official/deny.toml` bans a second copy). The review downloaded each
upstream into an empty directory and compared every file.

### 1.1 The crates

| Crate | sha256 of the `.crate` (equals `Cargo.lock`'s checksum) | `.cargo_vcs_info.json` |
| --- | --- | --- |
| `rquickjs` 0.14.0 | `a0a22bf72f515cc4189dd7c63d016f6de92a11eee98ddf7dd64794198f6eb34e` | `d7ef5eeae702fea24c03643064de454f1c1dd4b0`, path `""` |
| `rquickjs-core` 0.14.0 | `6657979a24d543e5fc66f32cef2f47ca82ce8eb55cec5f7d59a12b7b570bbf24` | same commit, `core` |
| `rquickjs-sys` 0.14.0 | `cee271d0eeba64f0915b846cb7ae02e16faf3dfdffdca91731101d9d30fe3423` | same commit, `sys` |

`d7ef5eea` is the `v0.14.0` tag of DelSkayn/rquickjs. `diff -r` of each
crate against that tag's directory found only cargo's packaging files:
`.cargo_vcs_info.json`, `Cargo.lock`, `Cargo.toml.orig`, and the
normalized `Cargo.toml`. `Cargo.toml.orig` equals the tag's `Cargo.toml`
byte for byte. The pre-generated Rust bindings (`sys/src/bindings/`) are
the tag's too.

### 1.2 QuickJS-NG

`sys/quickjs` is a git submodule. At `v0.14.0` it points to quickjs-ng
commit `0fdea21ff1090084e91dad812b343d92e79ba9d9` (2026-09-13, "Fix
JS_SetMemoryLimit byte accounting on WASI"). `diff -r` of the crate's
`quickjs/` against that commit's archive (sha256
`6a3b792c72f3121c46a9a125b613ceed5004e2155109901cf4a56965a3457e1b`) is
**identical**, apart from the archive's empty `test262/` submodule
directory. Nothing is patched.

The commit is **not a release**. It is 26 commits after `v0.16.2`, and
`v0.17.0` is 6 commits after it (GitHub compare API). The header still
says 0.16.2 (`QJS_VERSION_*` in `quickjs.h`). This is finding M1.

### 1.3 wasi-libc

`sys/vendor/wasi-libc` holds `lib/libc.a` and 43 headers. Its
`NOTICE.md` and the tag's `scripts/vendor-wasm-libc.sh` say they come
from the wasi-sdk-24 release's `wasi-sysroot-24.0.tar.gz`.

- The release asset's sha256 is
  `35172f7d2799485b15a46b1d87f50a585d915ec662080f005d99153a50888f08`,
  equal to the script's pin.
- `lib/wasm32-wasi/libc.a` in it, and the crate's `lib/libc.a`, both
  have sha256
  `566b9d6322cb3f339963cb1e6719b0bb0c932724fafa3418cf6aebe763dc2036`.
  That equals the hash `official/scripts/README.md` records. **Byte for
  byte the upstream binary.**
- Each header, without the two-line provenance comment the script
  prepends, is byte for byte the sysroot's `include/wasm32-wasi/` file.
  The one exception is the documented patch: `wasi/api.h` comments out
  its `#error` for non-WASI targets.

## 2. Licenses

| Component | License | Notice in `official/scripts/LICENSE` |
| --- | --- | --- |
| QuickJS-NG | MIT (`quickjs/LICENSE`) | yes |
| rquickjs, rquickjs-core, rquickjs-sys | MIT | yes |
| wasi-libc | MIT / Apache-2.0 WITH LLVM-exception / Apache-2.0, used under MIT | yes |
| musl (in wasi-libc) | MIT, with the BSD-2-Clause and other permissive notices of its parts | yes (the COPYRIGHT file) |
| cloudlibc (in wasi-libc) | BSD-2-Clause | yes |
| dlmalloc (in wasi-libc) | CC0 | named |

All are permissive, with no copyleft term. `official/deny.toml`
(cargo-deny 0.21.0 in CI) enforces the license allow-list for the Rust
side. It sees the vendored C as part of `rquickjs-sys`'s MIT, which is
why the LICENSE file carries the C notices by hand. The plugin's own code
is Apache-2.0.

## 3. Known vulnerabilities

Sources checked on 2026-11-30:
- the GitHub security advisories of quickjs-ng/quickjs (10) and
  DelSkayn/rquickjs (0);
- OSV for the crates `rquickjs`, `rquickjs-core` and `rquickjs-sys`
  (none), for the git repository quickjs-ng/quickjs (8), for the vendored
  commit (none), and for wasi-libc (none);
- RustSec through cargo-deny in CI (`official.yml`, passing on `e6ef152`).

| Advisory | Severity | Fixed in | Vendored commit |
| --- | --- | --- | --- |
| GHSA-m53g-qx47-3h38 (js_array_toReversed, RCE) | critical | 0.15.0 (affected < 0.14.1) | fixed |
| GHSA-r6vf-p8wr-4vg9 (set_array_length UAF) | high | < 0.14.0 affected | fixed |
| GHSA-rxpx-wj25-jhqq (RegExp alternation OOM, OOB write) | high | 0.16.0 | fixed |
| GHSA-52gx-967m-hxp3, GHSA-jp52-chwg-2p9p, GHSA-9wv5-5cgr-grj6 | high | 0.16.0 | fixed |
| GHSA-3jf7-4qfx-xc2h, GHSA-wm7w-r6qf-3c9w | medium | 0.16.0 | fixed |
| GHSA-v647-xff9-jxf7, GHSA-crgj-9jv8-xfhq | low | 0.16.0 | fixed |
| CVE-2026-0821, CVE-2026-0822, CVE-2026-1144, CVE-2026-3979 (OSV, git ranges) | — | fix commits `c5d80831`, `53eefbcd`, `ea3e9d77`, `daab4ad4` | each an ancestor of `0fdea21f` (compare API) |
| CVE-2024-13903, CVE-2026-120438/9/40 | — | ≤ 0.16.0 | fixed (the vendored code is after 0.16.2) |

Every published advisory is fixed in the vendored code. **M1:**
upstream's commits after `0fdea21f`, up to `v0.18.0`, include fixes no
advisory names:
- "Fix use-after-free when JS_NewContext runs out of memory";
- "Fix UAF when freeing WeakMap with symbol values" (#1844), which a
  script can reach;
- "Check for property deletion when accessing in `with`" (#1722);
- "Make OOM exceptions uncatchable by JS code" (#1810) and "Make
  InternalErrors uncatchable" (#1814);
- "Fix infinite loop on allocation failure in unicode_script()".

`rquickjs` 0.15.0 (crates.io, 2026-11-27) pins quickjs-ng `d06a85c1`,
48 commits after `v0.18.0`, so moving to it takes all of them.

**Impact if exploited (bounded).** Memory corruption in QuickJS stays in
the module's linear memory. The worst case is a script that takes over
the guest's own code, such as the prelude, the log caps or the guest-side
budgets. It still has only the one host import (§5): every operation is
decided again by the broker and the agent within the user's `scripts`
grant, and the wasmtime host enforces fuel, epoch deadline and memory. So
the realistic gain is bypassing guest-side conveniences, not new host
capabilities. That, and the fact that scripts may come with an imported
profile, is why M1 is MEDIUM, not HIGH.

## 4. Build reproducibility

- **QuickJS** is compiled from source on every build. The compiler is the
  pinned clang 19 from Ubuntu's archive, held to its exact `--version`
  line (`tools/official.sh` `WASM_CLANG_VERSION_LINE`). `llvm-ar` is the
  pinned Rust toolchain's, and path prefixes are mapped. No C flags come
  from the environment.
- **CI evidence on `e6ef152`** (run 46508598156):
  - "Independent build A" and "Independent build B" each built the
    module.
  - "Two independent builds are byte-identical" compared them:
    `deckpilot.scripts-0.1.0` module sha256
    `58bb98698d3581a4d3f0704a89c24dd349316c36a7a0f1832be1cac7372c8f41`,
    1,267,643 bytes, in both. The package is refused because the plugin
    is held, as required.
- **`libc.a`** is not rebuilt (L1). Its reproducibility rests on its
  equality with the upstream release (§1.3), not on a local build.
- **The network at build time:** `rquickjs-sys` downloads the wasi-sdk
  only for `target_os = "wasi"` (L2). The module's build uses the vendored
  files, and native test builds compile QuickJS with the host compiler.
- **A local cross-check:** a build with Apple clang 21 and the pinned Rust
  toolchain produced a different module (2,015,342 bytes; another
  compiler and the release profile, as `official.sh` warns). That module
  was used only for §5's symbol inspection, never as release evidence.

## 5. What reaches the host

- **One import.** `tools/check-wasm-imports.py` (CI, every build) and this
  review's own parse of the locally built module both find exactly one
  import, `deckpilot_v1.host_call`. The shim's `env.__rquickjs_host_now_us`
  is resolved inside the module by `src/clock.rs`, which reads the agent's
  time from replies.
- **No WASI.** No `wasi_snapshot_preview1.*` import exists. The shim
  defines the stdio sinks `__stdio_write`, `__stdout_write`,
  `__stdio_seek` and `__stdio_close` as no-ops, so musl's `FILE` machinery
  never pulls in `fd_write`.
- **Linked libc members.** From the module's name section, 2,799
  functions: memory, string, math, `snprintf`-family formatting into
  buffers, `strtod`, and `clock_gettime`/`gettimeofday` (the shim's,
  answering from the clock above). Absent: `iconv` (so musl's
  CVE-2025-26519 iconv bug is not linked), `fopen`, `open`, sockets,
  `getenv`, `environ`, and every `__wasi_*` call.
- **The host refuses anything else.** DeckPilot's wasmtime host loads a
  module only if every import is `deckpilot_v1.host_call` with its exact
  type (`plugins/runtime/crates/host/src/engine.rs`, `check_imports`).
  The broker answers the Scripts bridge only for `deckpilot.scripts`,
  only within its `scripts` grant, under its own rate class
  (`plugins/runtime/crates/broker/src/lib.rs`, `SCRIPTS_PLUGIN`,
  `decide_script`), and the agent's executor checks each operation again.

## 6. Before Scripts leaves `held`

1. Resolve M1: move to `rquickjs` 0.15.0 (a reviewed change of
   `official/Cargo.lock` and `official/scripts/Cargo.toml`) and repeat
   §1–§5 for its bytes: the crate checksums, the QuickJS-NG commit diff,
   `libc.a` (if its vendor directory changed), the advisories, CI
   reproducibility, and the single import.
2. Record the reviewed bytes (the crate checksums and `libc.a`'s sha256)
   with the privileged policy entry, as `official/scripts/README.md`
   "Before the release" requires.
3. Keep `tools/check-wasm-imports.py` and the two-build comparison
   required for the Scripts module.

### Commands, reproducible by anyone

```sh
# crate checksums (cargo cache) against official/Cargo.lock
shasum -a 256 ~/.cargo/registry/cache/*/rquickjs{,-core,-sys}-0.14.0.crate
# the QuickJS-NG commit rquickjs v0.14.0 pins
gh api 'repos/DelSkayn/rquickjs/contents/sys/quickjs?ref=v0.14.0' -q .sha
# compare each crate with upstream (each archive in its own empty directory)
diff -r rquickjs-sys-0.14.0/quickjs quickjs-0fdea21ff1090084e91dad812b343d92e79ba9d9
diff -r rquickjs-sys-0.14.0 rquickjs-d7ef5eeae702fea24c03643064de454f1c1dd4b0/sys
# libc.a against the wasi-sdk 24 release
shasum -a 256 wasi-sysroot-24.0.tar.gz wasi-sysroot-24.0/lib/wasm32-wasi/libc.a \
  rquickjs-sys-0.14.0/vendor/wasi-libc/lib/libc.a
# the module's imports
python3 -I tools/check-wasm-imports.py <deckpilot_scripts.wasm>
```
