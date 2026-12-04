# Key Effects (`deckpilot.key-effects`)

> **Needs DeckPilot 0.22.0 or later.** This plugin needs plugin API 1.15
> (the `keyEffects` permission, `keyEffect.set` and `keyEffect.clear`),
> which DeckPilot provides from 0.22.0. It is released here as an official
> plugin, signed by the DeckPilot publisher keys, for DeckPilot to bundle;
> it has no Marketplace entry.

Shows on a Stream Deck key how something is going: a yellow pulsing border
while it runs, five quick green flashes when it succeeded, red ones when it
failed, and grey ones when it was cancelled. DeckPilot draws every effect,
on the device and in the app's preview, and restores the key's own look
afterwards. The plugin only describes effects. It never sends pixels,
never reaches a device and never changes a key's setup
(DeckPilot `docs/key-effects.md`, `docs/marketplace/sdk/key-effects.md`).

## Actions

| Action | What it does | Output |
| --- | --- | --- |
| **Set key effect** (`set-effect`) | Shows a preset: `running` (a pulse until the workflow ends, or *Stop after*), `succeeded`, `failed` or `cancelled` (flashes that end by themselves). *Colour* overrides the preset's colour for this node | `instance`: the effect's id |
| **Show run status** (`show-status`) | Shows the `status` output of a Run in terminal node as its preset: `started` is running, `succeeded` succeeded, `cancelled` cancelled, `failed`, `signaled`, `launchFailed` and `lost` failed | `instance`, `preset` |
| **Clear key effect** (`clear-effect`) | Removes this plugin's own effects: one by its `instance` id, those on a key, or `all` of this workflow's | `cleared`: how many |

All three run from keys, gestures and workflows.

**Which key.** By default, the key that started the workflow. You never
type a hardware id. *Another key of the layout* takes its position (0 is
the top left). *A key by its id* takes a key id a workflow hands it, such as
`{{ workflow.trigger.key.id }}` of another workflow's run. That key must be
on the same device and layout as the key that started this workflow: the
plugin's `layout` scope permits no other, so another workflow's trigger key
works only when both were started from the same device and layout.

**A key must start the workflow.** Under the `layout` scope every target
is checked against the key that started the run. In a run no key started
(a schedule, an event, the app's Run), no target works, a key by its id
included: Set key effect and Show run status fail (`no-trigger-key`, or
`effect-target-not-permitted`).

**How long.** A running pulse ends with the workflow; DeckPilot ends every
plugin effect after one hour at the latest. Flashes end by themselves.
*Keep for (seconds)* makes an effect last that long from now, also after
the workflow ended, unless it is cleared. A later Set key effect of the
same workflow on the same key replaces the earlier one, and a flash ends
the workflow's own running pulse there. Another workflow's or another
plugin's effects are never touched.

## Settings

| Setting | Default |
| --- | --- |
| Running colour | `#facc15` (yellow) |
| Succeeded colour | `#22c55e` (green) |
| Failed colour | `#dc2626` (red) |
| Cancelled colour | `#9ca3af` (grey) |
| Flashes (succeeded and failed) | 5 |
| Cancelled flashes | 2 |

The defaults are DeckPilot's built-in terminal status, so the plugin and
the automatic feedback of Run in terminal look the same.

## Example

[`examples/terminal-status.recipe.json`](examples/terminal-status.recipe.json)
is the workflow to build: a key starts it, then **Set key effect**
(running), **Run in terminal** (waiting for the command to finish, *On
error: continue*), and **Show run status** with
`{{ steps.run.output.status }}`. The key pulses yellow while the command
runs and flashes green, red or grey when it ends. To use different looks
per outcome, branch with a Condition node on the same status and put one
**Set key effect** on each branch.

## Permission

`keyEffects` with the scope `layout` (medium tier): the key that started
the workflow and the other keys of its device and layout. Nothing else: no
network, no storage beyond the plugin's own, no other device.

## Limits and errors

DeckPilot limits each plugin to 8 effects at once and to 5 requests a
second (bursts of 10). A refused request fails the node with its code:

| Code | Meaning |
| --- | --- |
| `invalid-color` | The colour is not `#rrggbb` |
| `key-index-missing` / `key-id-missing` | Another key was chosen without its position or id |
| `unknown-status` | The status is not one Run in terminal reports |
| `effect-invalid` | DeckPilot refused a value out of its range |
| `effect-limit` | Too many effects at once |
| `effect-rate` | Too many requests; worth trying again |
| `effect-target-not-permitted` | The key is not in the layout of the key that started the workflow |
| `no-trigger-key` | No key started the workflow |
| `effect-owner-ended` | The workflow already ended |
| `effects-unavailable` | This DeckPilot cannot show key effects (before plugin API 1.15, or no device runtime) |

## Building and testing

A member of the `official/` workspace (`tools/official.sh`). The key effect
operations go through guest ABI 1's raw host call
(`deckpilot-plugin-guest`), because the pinned SDK predates them. Unit
tests answer them with a recorded host (`src/host.rs`, `test_host`).
`src/contract.rs` keeps the manifest, both locales, the presets and the
example in agreement.
