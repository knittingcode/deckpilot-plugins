//! The actions against a recorded host: what each sends, what it answers,
//! and how a refusal reads.

use deckpilot_plugin_sdk::testing::MockHost;
use deckpilot_plugin_sdk::{ActionOutcome, CallResult, CapabilityRequest, ParamValue};
use serde_json::{Value, json};

use crate::host::{codes, test_host};
use crate::plugin;
use crate::presets::{Look, Preset};

/// A host whose settings are `settings` (an object).
fn agent(settings: Value) -> MockHost {
    MockHost::new(move |request| match request {
        CapabilityRequest::SettingsGet(_) => CallResult::Ok(settings.clone()),
        _ => CallResult::Ok(Value::Null),
    })
}

/// The host answers every `keyEffect.set` with `fx-7` and every clear with
/// two cleared.
fn accepting() {
    test_host::set(|request| match request["op"].as_str() {
        Some("keyEffect.set") => Some(json!({"ok": {"instance": "fx-7"}})),
        Some("keyEffect.clear") => Some(json!({"ok": {"cleared": 2}})),
        _ => None,
    });
}

fn ok(outcome: ActionOutcome) -> Value {
    match outcome {
        ActionOutcome::Ok { data, .. } => serde_json::to_value(data).unwrap(),
        other => panic!("not ok: {other:?}"),
    }
}

fn failed(outcome: ActionOutcome) -> (String, bool) {
    match outcome {
        ActionOutcome::Failed {
            code, retryable, ..
        } => (code, retryable),
        other => panic!("not failed: {other:?}"),
    }
}

fn only_sent() -> Value {
    let sent = test_host::sent();
    assert_eq!(sent.len(), 1, "{sent:?}");
    sent[0].clone()
}

#[test]
fn running_on_the_trigger_key_by_default() {
    accepting();
    let out = ok(agent(json!({})).invoke(&plugin(), "set-effect", json!({})));
    assert_eq!(out, json!({"instance": "fx-7"}));
    assert_eq!(
        only_sent(),
        json!({"op": "keyEffect.set", "args": {"target": "trigger", "effect": {
            "type": "pulse", "color": "#facc15", "minOpacity": 18, "maxOpacity": 100,
            "cycleMs": 1400, "thickness": 4, "radius": 8, "easing": "sine"}}})
    );
}

#[test]
fn presets_follow_the_settings() {
    accepting();
    let settings = json!({"succeededColor": "#00ff00", "flashCount": 3,
                          "cancelledFlashCount": 1, "failedColor": "red"});
    for (preset, color, count) in [
        ("succeeded", "#00ff00", 3),
        ("failed", "#dc2626", 3),
        ("cancelled", "#9ca3af", 1),
    ] {
        test_host::set(|_| Some(json!({"ok": {"instance": "fx-1"}})));
        ok(agent(settings.clone()).invoke(&plugin(), "set-effect", json!({"preset": preset})));
        let effect = &only_sent()["args"]["effect"];
        assert_eq!(effect["type"], "flash", "{preset}");
        assert_eq!(
            effect["color"], color,
            "{preset}: a bad setting keeps the default"
        );
        assert_eq!(effect["count"], count, "{preset}");
    }
}

#[test]
fn colour_duration_and_keeping_reach_the_host() {
    accepting();
    ok(agent(json!({})).invoke(
        &plugin(),
        "set-effect",
        json!({"color": "#3B82F6", "durationSeconds": 90, "keepSeconds": 30}),
    ));
    let args = only_sent()["args"].clone();
    assert_eq!(args["effect"]["color"], "#3b82f6");
    assert_eq!(args["effect"]["timeoutMs"], 90_000);
    assert_eq!(args["persistentTimeoutMs"], 30_000);

    test_host::set(|_| panic!("nothing is sent"));
    let (code, _) =
        failed(agent(json!({})).invoke(&plugin(), "set-effect", json!({"color": "#12345"})));
    assert_eq!(code, codes::INVALID_COLOR);
}

#[test]
fn other_keys_are_named_as_deckpilot_names_them() {
    accepting();
    ok(agent(json!({})).invoke(
        &plugin(),
        "set-effect",
        json!({"target": "layoutKey", "keyIndex": 3}),
    ));
    assert_eq!(only_sent()["args"]["target"], json!({"layoutKey": 3}));
    accepting();
    let id = "dk1:elgato-stream-deck-mk2#A1/0b6c/1f2e/key-4";
    ok(agent(json!({})).invoke(
        &plugin(),
        "set-effect",
        json!({"target": "key", "keyId": id}),
    ));
    assert_eq!(only_sent()["args"]["target"], json!({"key": id}));

    test_host::set(|_| panic!("nothing is sent"));
    let (code, _) =
        failed(agent(json!({})).invoke(&plugin(), "set-effect", json!({"target": "layoutKey"})));
    assert_eq!(code, codes::KEY_INDEX_MISSING);
    let (code, _) = failed(agent(json!({})).invoke(
        &plugin(),
        "set-effect",
        json!({"target": "key", "keyId": "  "}),
    ));
    assert_eq!(code, codes::KEY_ID_MISSING);
}

#[test]
fn a_terminal_status_shows_as_its_preset() {
    for (status, preset) in [
        ("started", "running"),
        ("succeeded", "succeeded"),
        ("failed", "failed"),
        ("signaled", "failed"),
        ("launchFailed", "failed"),
        ("lost", "failed"),
        ("cancelled", "cancelled"),
    ] {
        accepting();
        let out = ok(agent(json!({})).invoke(&plugin(), "show-status", json!({"status": status})));
        assert_eq!(
            out,
            json!({"instance": "fx-7", "preset": preset}),
            "{status}"
        );
        let expected = Look::default().effect(Preset::parse(preset).unwrap(), None, None);
        assert_eq!(only_sent()["args"]["effect"], expected, "{status}");
    }
    test_host::set(|_| panic!("nothing is sent"));
    let (code, _) =
        failed(agent(json!({})).invoke(&plugin(), "show-status", json!({"status": "0"})));
    assert_eq!(code, codes::UNKNOWN_STATUS);
}

#[test]
fn clearing_names_only_the_plugins_own() {
    for (params, args) in [
        (json!({}), json!({"target": "trigger"})),
        (
            json!({"instance": "fx-12", "target": "layoutKey"}),
            json!({"instance": "fx-12"}),
        ),
        (json!({"target": "all"}), json!({})),
        (
            json!({"target": "layoutKey", "keyIndex": 2}),
            json!({"target": {"layoutKey": 2}}),
        ),
    ] {
        accepting();
        let out = ok(agent(json!({})).invoke(&plugin(), "clear-effect", params.clone()));
        assert_eq!(out, json!({"cleared": 2}));
        assert_eq!(
            only_sent(),
            json!({"op": "keyEffect.clear", "args": args}),
            "{params}"
        );
    }
}

#[test]
fn refusals_keep_their_codes() {
    for (code, message, expected, retryable) in [
        (
            "failed",
            "effect-limit: too many key effects",
            codes::LIMIT,
            false,
        ),
        (
            "throttled",
            "effect-rate: key effects are requested too often",
            codes::RATE,
            true,
        ),
        ("throttled", "rate limited", codes::RATE, true),
        (
            "not-permitted",
            "effect-target-not-permitted: the plugin's key effects may not reach this key",
            codes::TARGET_NOT_PERMITTED,
            false,
        ),
        (
            "not-permitted",
            "not granted",
            codes::TARGET_NOT_PERMITTED,
            false,
        ),
        (
            "failed",
            "no-trigger-key: the run was not started by a key",
            codes::NO_TRIGGER_KEY,
            false,
        ),
        (
            "bad-request",
            "effect-invalid: cycleMs is out of range (400–10000)",
            codes::INVALID,
            false,
        ),
        // An agent that predates plugin API 1.15.
        (
            "unsupported-op",
            "unknown operation keyEffect.set",
            codes::UNAVAILABLE,
            false,
        ),
        (
            "unavailable",
            "effects-unavailable: no device runtime",
            codes::UNAVAILABLE,
            false,
        ),
    ] {
        test_host::set(move |_| Some(json!({"error": {"code": code, "message": message}})));
        let (got, again) = failed(agent(json!({})).invoke(&plugin(), "set-effect", json!({})));
        assert_eq!((got.as_str(), again), (expected, retryable), "{message}");
    }
    // Off wasm (no host): unavailable, never a panic.
    test_host::set(|_| None);
    let (got, _) = failed(agent(json!({})).invoke(&plugin(), "clear-effect", json!({})));
    assert_eq!(got, codes::UNAVAILABLE);
}

#[test]
fn nothing_but_the_abis_fields_is_sent() {
    accepting();
    ok(agent(json!({})).invoke(
        &plugin(),
        "set-effect",
        json!({"preset": "failed", "target": "key", "keyId": "dk1:x#1/a/b/key-0", "keepSeconds": 5}),
    ));
    let sent = only_sent();
    let keys: Vec<&str> = sent["args"]
        .as_object()
        .unwrap()
        .keys()
        .map(String::as_str)
        .collect();
    assert_eq!(keys, ["effect", "persistentTimeoutMs", "target"]);
    let effect: Vec<&str> = sent["args"]["effect"]
        .as_object()
        .unwrap()
        .keys()
        .map(String::as_str)
        .collect();
    assert_eq!(
        effect,
        [
            "color",
            "count",
            "offMs",
            "onMs",
            "radius",
            "thickness",
            "type"
        ]
    );
    let _ = ParamValue::Bool(true);
}
