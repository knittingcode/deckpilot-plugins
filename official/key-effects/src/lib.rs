//! `deckpilot.key-effects` ("Key Effects" / "Efekty klawiszy"): how
//! something is going, on the key that started it (DeckPilot
//! `docs/key-effects.md`, `docs/marketplace/sdk/key-effects.md`).
//!
//! **A thin plugin.** DeckPilot draws every effect, on the device and in the
//! app's preview, and restores the key's own look; this module only
//! **describes** effects through plugin API 1.15 (`keyEffect.set`,
//! `keyEffect.clear`). It never sends pixels, never names a device and
//! never changes a key's setup.
//!
//! - **Set key effect** shows a preset (running, succeeded, failed,
//!   cancelled; [`presets`]) on a key: by default the key that started the
//!   workflow, else another key of its layout by position or a key by the
//!   id a workflow hands it (`{{ workflow.trigger.key.id }}`).
//! - **Show run status** shows the status of a Run in terminal node
//!   (`{{ steps.<node>.output.status }}`) as its preset, so a graph needs no
//!   branch for the look.
//! - **Clear key effect** removes the plugin's own effects only.
//!
//! The running pulse lasts until the workflow ends (DeckPilot ends it, at
//! most after an hour); a flash ends by itself. A later Set key effect of
//! the same workflow on the same key replaces the earlier one, and a flash
//! ends the workflow's own running pulse there.
//!
//! **Needs DeckPilot 0.22.0** (plugin API 1.15). Released from
//! `official/` as an official plugin, signed by the DeckPilot publisher
//! keys, for DeckPilot to bundle; it has no Marketplace entry.
#![deny(unsafe_code)]

pub mod host;
pub mod presets;

use deckpilot_plugin_sdk::prelude::*;

use host::{Refusal, Target, codes};
use presets::{Look, Preset};

/// The plugin's id and version, as in `manifest.json`.
pub const ID: &str = "deckpilot.key-effects";
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

/// The longest an effect may last, in seconds: DeckPilot's bound for a
/// plugin's effects (`MAX_PLUGIN_EFFECT_MS`, one hour).
pub const MAX_SECONDS: i64 = 3_600;

impl From<Refusal> for PluginError {
    fn from(r: Refusal) -> Self {
        let error = PluginError::new(r.code, r.message);
        if r.retryable {
            error.retryable()
        } else {
            error
        }
    }
}

/// The look from the plugin's settings; DeckPilot's defaults when they
/// cannot be read.
fn look(ctx: &mut Context<'_>) -> Look {
    Look::from_settings(ctx.settings().ok().as_ref())
}

/// The key the parameters name (`target`, `keyIndex`, `keyId`).
fn target(args: &Args<'_>) -> Result<Target, PluginError> {
    let kind: Option<String> = args.get("target")?;
    match kind.as_deref().unwrap_or("trigger") {
        "layoutKey" => {
            let index: Option<i64> = args.get("keyIndex")?;
            let index = index.and_then(|i| u16::try_from(i).ok()).ok_or_else(|| {
                PluginError::new(codes::KEY_INDEX_MISSING, "choose the key's position")
            })?;
            Ok(Target::LayoutKey(index))
        }
        "key" => {
            let id: Option<String> = args.get("keyId")?;
            let id = id
                .map(|id| id.trim().to_owned())
                .filter(|id| !id.is_empty())
                .ok_or_else(|| PluginError::new(codes::KEY_ID_MISSING, "give the key's id"))?;
            Ok(Target::Key(id))
        }
        _ => Ok(Target::Trigger),
    }
}

/// `keepSeconds`: 0 or absent, the effect ends with the workflow; more, it
/// lasts that long from now, workflow or not.
fn persistent(args: &Args<'_>) -> Result<Option<u32>, PluginError> {
    let keep: Option<i64> = args.get("keepSeconds")?;
    Ok(keep
        .filter(|s| *s > 0)
        .map(|s| s.min(MAX_SECONDS))
        .and_then(|s| u32::try_from(s * 1_000).ok()))
}

/// Shows `preset` on the key the parameters name.
fn show(
    ctx: &mut Context<'_>,
    args: &Args<'_>,
    preset: Preset,
    color: Option<&str>,
    timeout_ms: Option<u32>,
) -> Result<String, PluginError> {
    let target = target(args)?;
    let effect = look(ctx).effect(preset, color, timeout_ms);
    Ok(host::set(&target, &effect, persistent(args)?)?)
}

fn set_effect(ctx: &mut Context<'_>, args: &Args<'_>) -> ActionResult {
    let preset: Option<String> = args.get("preset")?;
    let preset = Preset::parse(preset.as_deref().unwrap_or("running")).unwrap_or(Preset::Running);
    let color: Option<String> = args.get("color")?;
    let color = color
        .map(|c| c.trim().to_ascii_lowercase())
        .filter(|c| !c.is_empty());
    if let Some(color) = &color
        && !presets::is_color(color)
    {
        return Err(PluginError::new(
            codes::INVALID_COLOR,
            "the colour is not #rrggbb",
        ));
    }
    let seconds: Option<i64> = args.get("durationSeconds")?;
    let timeout_ms = seconds
        .filter(|s| *s > 0)
        .map(|s| s.min(MAX_SECONDS))
        .and_then(|s| u32::try_from(s * 1_000).ok());
    let instance = show(ctx, args, preset, color.as_deref(), timeout_ms)?;
    Ok(Output::ok().with("instance", instance))
}

fn show_status(ctx: &mut Context<'_>, args: &Args<'_>) -> ActionResult {
    let status: String = args.get("status")?;
    let preset = Preset::of_status(&status).ok_or_else(|| {
        PluginError::new(
            codes::UNKNOWN_STATUS,
            "not a status of Run in terminal (started, succeeded, failed, cancelled, signaled, \
             launchFailed, lost)",
        )
    })?;
    let instance = show(ctx, args, preset, None, None)?;
    Ok(Output::ok()
        .with("instance", instance)
        .with("preset", preset.as_str()))
}

fn clear_effect(_ctx: &mut Context<'_>, args: &Args<'_>) -> ActionResult {
    let instance: Option<String> = args.get("instance")?;
    let instance = instance
        .map(|i| i.trim().to_owned())
        .filter(|i| !i.is_empty());
    let kind: Option<String> = args.get("target")?;
    let target = match (&instance, kind.as_deref()) {
        // By its id: wherever it is.
        (Some(_), _) | (None, Some("all")) => None,
        (None, _) => Some(target(args)?),
    };
    let cleared = host::clear(instance.as_deref(), target.as_ref())?;
    Ok(Output::ok().with("cleared", i64::from(cleared)))
}

/// The plugin definition; `deckpilot_plugin_sdk::plugin!` exports it.
pub fn plugin() -> Plugin {
    let targets = || {
        [
            Param::choice("target", &["trigger", "layoutKey", "key"]).default("trigger"),
            Param::integer("keyIndex").min(0.0).max(255.0),
            Param::text("keyId").max_length(256),
        ]
    };
    let keep = || {
        Param::integer("keepSeconds")
            .min(0.0)
            .max(3600.0)
            .default(0_i64)
    };
    let [target, index, id] = targets();
    let set = Action::new("set-effect", set_effect)
        .param(
            Param::choice("preset", &["running", "succeeded", "failed", "cancelled"])
                .default("running"),
        )
        .param(Param::text("color").max_length(7))
        .param(target)
        .param(index)
        .param(id)
        .param(Param::integer("durationSeconds").min(1.0).max(3600.0))
        .param(keep());
    let [target, index, id] = targets();
    let status = Action::new("show-status", show_status)
        .param(Param::text("status").max_length(32).required())
        .param(target)
        .param(index)
        .param(id)
        .param(keep());
    let [_, index, id] = targets();
    let clear = Action::new("clear-effect", clear_effect)
        .param(Param::text("instance").max_length(24))
        .param(Param::choice("target", &["trigger", "layoutKey", "key", "all"]).default("trigger"))
        .param(index)
        .param(id);
    Plugin::new(ID, VERSION)
        .action(set)
        .action(status)
        .action(clear)
}

deckpilot_plugin_sdk::plugin!(plugin);

#[cfg(test)]
mod contract;
#[cfg(test)]
mod tests;
