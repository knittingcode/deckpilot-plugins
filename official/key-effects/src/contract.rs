//! The manifest, the locales, the README and the module agree: the same
//! actions and parameters with the same defaults, every returned code
//! declared, both locales with the same keys, one `keyEffects` permission
//! of the `layout` scope and nothing else, and the presets DeckPilot's own
//! built-in terminal status.

use std::collections::BTreeSet;

use deckpilot_plugin_sdk::testing::manifest_mismatches;
use serde_json::{Value, json};

use crate::host::codes;
use crate::presets::{CANCELLED_GREY, FAILURE_RED, Look, Preset, RUNNING_YELLOW, SUCCESS_GREEN};
use crate::{ID, VERSION, plugin};

const MANIFEST: &str = include_str!("../manifest.json");
const EN: &str = include_str!("../locales/en.json");
const PL: &str = include_str!("../locales/pl.json");
const README: &str = include_str!("../README.md");
const EXAMPLE: &str = include_str!("../examples/terminal-status.recipe.json");

fn manifest() -> Value {
    serde_json::from_str(MANIFEST).unwrap()
}

fn actions(m: &Value) -> &Vec<Value> {
    m["contributes"]["actions"].as_array().unwrap()
}

#[test]
fn ids_versions_and_the_api_level_agree() {
    let m = manifest();
    assert_eq!(m["id"], ID);
    assert_eq!(m["version"], VERSION);
    // Plugin API 1.15: key effects. The pinned SDK predates it, so the
    // module reports no level of its own; the manifest says it.
    assert_eq!(m["engines"]["pluginApi"], "^1.15");
    assert_eq!(plugin().id(), ID);
    assert_eq!(plugin().version(), VERSION);
}

#[test]
fn the_definition_matches_the_manifest() {
    // The pinned SDK implements plugin API 1.14 at most, so the module
    // cannot say 1.15 itself (the operations go through the raw host call);
    // that one difference is expected, nothing else.
    let mismatches: Vec<String> = manifest_mismatches(&plugin(), &manifest())
        .into_iter()
        .filter(|m| !m.starts_with("engines.pluginApi is \"^1.15\" in the manifest"))
        .collect();
    assert!(mismatches.is_empty(), "{mismatches:#?}");
    let m = manifest();
    let ids: Vec<&str> = actions(&m)
        .iter()
        .map(|a| a["id"].as_str().unwrap())
        .collect();
    assert_eq!(ids, ["set-effect", "show-status", "clear-effect"]);
}

/// Every action runs from keys, gestures and workflows, outputs what it
/// did, and defaults to the key that started the run.
#[test]
fn actions_are_workflow_nodes_on_the_trigger_key() {
    let m = manifest();
    for action in actions(&m) {
        let id = action["id"].as_str().unwrap();
        assert_eq!(
            action["contexts"],
            json!(["key", "gesture", "workflow"]),
            "{id}"
        );
        let target = action["parameters"]
            .as_array()
            .unwrap()
            .iter()
            .find(|p| p["key"] == "target")
            .unwrap();
        assert_eq!(target["default"]["value"], "trigger", "{id}");
        assert_eq!(action["node"]["effect"], "modifies", "{id}");
        assert!(
            !action["node"]["outputs"].as_array().unwrap().is_empty(),
            "{id}"
        );
    }
}

/// One permission, `keyEffects` with `layout` (medium): the trigger key and
/// the keys of its layout, never any key of any device, and no way out of
/// the agent.
#[test]
fn only_key_effects_of_the_layout() {
    let m = manifest();
    let permissions = m["permissions"].as_array().unwrap();
    assert_eq!(permissions.len(), 1);
    assert_eq!(permissions[0]["kind"], "keyEffects");
    assert_eq!(permissions[0]["scope"], "layout");
}

#[test]
fn every_returned_code_is_declared() {
    let m = manifest();
    let declared: BTreeSet<&str> = m["contributes"]["errorCodes"]
        .as_object()
        .unwrap()
        .keys()
        .map(String::as_str)
        .collect();
    assert_eq!(declared, codes::ALL.into_iter().collect());
}

/// The defaults are DeckPilot's built-in terminal status, in the settings
/// and in the module.
#[test]
fn the_presets_are_deckpilots() {
    let m = manifest();
    let default_of = |key: &str| {
        m["contributes"]["settings"]["fields"]
            .as_array()
            .unwrap()
            .iter()
            .find(|s| s["key"] == key)
            .unwrap()["default"]["value"]
            .clone()
    };
    assert_eq!(default_of("runningColor"), RUNNING_YELLOW);
    assert_eq!(default_of("succeededColor"), SUCCESS_GREEN);
    assert_eq!(default_of("failedColor"), FAILURE_RED);
    assert_eq!(default_of("cancelledColor"), CANCELLED_GREY);
    assert_eq!(default_of("flashCount"), 5);
    assert_eq!(default_of("cancelledFlashCount"), 2);
    let look = Look::default();
    assert_eq!(
        look.effect(Preset::Running, None, None),
        json!({"type": "pulse", "color": "#facc15", "minOpacity": 18, "maxOpacity": 100,
               "cycleMs": 1400, "thickness": 4, "radius": 8, "easing": "sine"})
    );
    assert_eq!(
        look.effect(Preset::Succeeded, None, None),
        json!({"type": "flash", "color": "#22c55e", "count": 5, "onMs": 120, "offMs": 120,
               "thickness": 6, "radius": 8})
    );
    assert_eq!(look.effect(Preset::Cancelled, None, None)["count"], 2);
}

/// Every `t:` key of the manifest, from its strings.
fn t_keys(value: &Value, out: &mut BTreeSet<String>) {
    match value {
        Value::String(s) => {
            if let Some(key) = s.strip_prefix("t:") {
                out.insert(key.to_owned());
            }
        }
        Value::Array(items) => items.iter().for_each(|v| t_keys(v, out)),
        Value::Object(map) => map.values().for_each(|v| t_keys(v, out)),
        _ => {}
    }
}

/// The flattened keys of a locale file.
fn flat(prefix: &str, value: &Value, out: &mut BTreeSet<String>) {
    match value {
        Value::Object(map) => {
            for (k, v) in map {
                let key = if prefix.is_empty() {
                    k.clone()
                } else {
                    format!("{prefix}.{k}")
                };
                flat(&key, v, out);
            }
        }
        Value::String(text) => {
            assert!(!text.trim().is_empty(), "{prefix} is empty");
            out.insert(prefix.to_owned());
        }
        other => panic!("{prefix}: not a text: {other}"),
    }
}

#[test]
fn both_locales_have_every_text_and_nothing_else() {
    let mut used = BTreeSet::new();
    t_keys(&manifest(), &mut used);
    for (name, text) in [("en", EN), ("pl", PL)] {
        let mut keys = BTreeSet::new();
        flat("", &serde_json::from_str(text).unwrap(), &mut keys);
        assert_eq!(keys, used, "{name}");
    }
}

/// The example graph uses only this plugin's actions and parameters, and
/// the README shows it.
#[test]
fn the_example_uses_the_plugins_own_actions() {
    let example: Value = serde_json::from_str(EXAMPLE).unwrap();
    let m = manifest();
    let mut used = 0;
    let nodes = example["nodes"]
        .as_array()
        .unwrap()
        .iter()
        .chain(example["alternative"]["nodes"].as_array().unwrap());
    for node in nodes {
        let Some(action) = node["action"].as_str() else {
            continue;
        };
        let Some(id) = action.strip_prefix("deckpilot.key-effects.") else {
            continue;
        };
        used += 1;
        let declared = actions(&m).iter().find(|a| a["id"] == id).unwrap();
        let keys: BTreeSet<&str> = declared["parameters"]
            .as_array()
            .unwrap()
            .iter()
            .map(|p| p["key"].as_str().unwrap())
            .collect();
        for key in node["parameters"].as_object().unwrap().keys() {
            assert!(keys.contains(key.as_str()), "{id}: {key}");
        }
    }
    assert!(used >= 2);
    assert!(README.contains("examples/terminal-status.recipe.json"));
}
