//! Plugin API 1.15's key effects (`keyEffect.set`, `keyEffect.clear`),
//! sent through the raw host call of guest ABI 1: the SDK pinned here
//! predates them, and the JSON is exactly the ABI's (DeckPilot
//! `plugins/runtime/crates/abi/src/key_effects.rs`). Only the host import
//! `deckpilot_v1.host_call` is used.
//!
//! The plugin describes an effect and names a key only as DeckPilot's
//! targets do (`"trigger"`, `{"layoutKey": n}`, `{"key": "<id>"}`).
//! DeckPilot resolves the key, checks it against the plugin's grant, draws
//! the effect and ends it. The plugin never sends pixels and never names a
//! device.

use serde::Deserialize;
use serde_json::{Value, json};

/// The refusal codes: the host's (it starts its messages with them) and
/// the plugin's own, as the manifest's `errorCodes` declare them.
pub mod codes {
    pub const INVALID: &str = "effect-invalid";
    pub const LIMIT: &str = "effect-limit";
    pub const RATE: &str = "effect-rate";
    pub const TARGET_NOT_PERMITTED: &str = "effect-target-not-permitted";
    pub const NO_TRIGGER_KEY: &str = "no-trigger-key";
    pub const OWNER_ENDED: &str = "effect-owner-ended";
    pub const UNAVAILABLE: &str = "effects-unavailable";
    /// The plugin's own: a colour that is not `#rrggbb`.
    pub const INVALID_COLOR: &str = "invalid-color";
    /// The plugin's own: another key of the layout without its position.
    pub const KEY_INDEX_MISSING: &str = "key-index-missing";
    /// The plugin's own: a key by its id without the id.
    pub const KEY_ID_MISSING: &str = "key-id-missing";
    /// The plugin's own: a status Run in terminal does not report.
    pub const UNKNOWN_STATUS: &str = "unknown-status";

    /// Every code the host may start a refusal with.
    pub const HOST: [&str; 7] = [
        INVALID,
        LIMIT,
        RATE,
        TARGET_NOT_PERMITTED,
        NO_TRIGGER_KEY,
        OWNER_ENDED,
        UNAVAILABLE,
    ];

    /// Every code the module returns.
    pub const ALL: [&str; 11] = [
        INVALID_COLOR,
        KEY_INDEX_MISSING,
        KEY_ID_MISSING,
        UNKNOWN_STATUS,
        INVALID,
        LIMIT,
        RATE,
        TARGET_NOT_PERMITTED,
        NO_TRIGGER_KEY,
        OWNER_ENDED,
        UNAVAILABLE,
    ];
}

/// Why an operation did not work: a code of [`codes`] and the host's
/// message.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Refusal {
    pub code: &'static str,
    pub message: String,
    /// The host throttled the call: trying again later may work.
    pub retryable: bool,
}

/// Where an effect goes, as DeckPilot's targets name keys.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Target {
    /// The key that started the run.
    Trigger,
    /// Another key of the trigger's device, layout and page.
    LayoutKey(u16),
    /// A key by the id a workflow handed the plugin.
    Key(String),
}

impl Target {
    pub fn json(&self) -> Value {
        match self {
            Self::Trigger => json!("trigger"),
            Self::LayoutKey(index) => json!({"layoutKey": index}),
            Self::Key(id) => json!({"key": id}),
        }
    }
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
enum Reply {
    Ok(Value),
    Error(CallError),
}

#[derive(Debug, Deserialize)]
struct CallError {
    code: String,
    #[serde(default)]
    message: String,
}

/// Starts `effect` (DeckPilot's JSON) on `target`; with `persistent_ms`
/// it outlives the run for that long. Answers the effect's id.
pub fn set(target: &Target, effect: &Value, persistent_ms: Option<u32>) -> Result<String, Refusal> {
    let mut args = json!({"target": target.json(), "effect": effect});
    if let Some(ms) = persistent_ms {
        args["persistentTimeoutMs"] = json!(ms);
    }
    let value = call(&json!({"op": "keyEffect.set", "args": args}))?;
    value["instance"]
        .as_str()
        .map(str::to_owned)
        .ok_or_else(malformed)
}

/// Stops the plugin's own effects: one by its id, those on `target`, or
/// all of this run's. Answers how many stopped.
pub fn clear(instance: Option<&str>, target: Option<&Target>) -> Result<u32, Refusal> {
    let mut args = json!({});
    if let Some(instance) = instance {
        args["instance"] = json!(instance);
    }
    if let Some(target) = target {
        args["target"] = target.json();
    }
    let value = call(&json!({"op": "keyEffect.clear", "args": args}))?;
    value["cleared"]
        .as_u64()
        .and_then(|n| u32::try_from(n).ok())
        .ok_or_else(malformed)
}

fn malformed() -> Refusal {
    Refusal {
        code: codes::UNAVAILABLE,
        message: "malformed reply from the host".into(),
        retryable: false,
    }
}

/// One host call.
fn call(request: &Value) -> Result<Value, Refusal> {
    let bytes = serde_json::to_vec(request).map_err(|_| malformed())?;
    let reply = send(&bytes).ok_or_else(|| Refusal {
        code: codes::UNAVAILABLE,
        message: "key effects are not available here".into(),
        retryable: false,
    })?;
    match serde_json::from_slice::<Reply>(&reply) {
        Ok(Reply::Ok(value)) => Ok(value),
        Ok(Reply::Error(error)) => Err(refusal(&error.code, error.message)),
        Err(_) => Err(malformed()),
    }
}

#[cfg(not(test))]
fn send(bytes: &[u8]) -> Option<Vec<u8>> {
    deckpilot_plugin_guest::__rt::host_call_bytes(bytes)
}

#[cfg(test)]
fn send(bytes: &[u8]) -> Option<Vec<u8>> {
    test_host::answer(bytes)
}

/// The longest host message kept, in bytes (cut at a character boundary).
pub const MAX_MESSAGE: usize = 256;

/// The host's refusal as one of [`codes`]: the code the host starts its
/// message with (`effect-limit: too many key effects`); else by the ABI
/// code: `throttled` is the rate, `not-permitted` a key the grant does not
/// reach (or a grant the user took back), anything else (an agent that
/// predates plugin API 1.15, `unsupported-op`; no device runtime) nothing
/// to draw with.
pub fn refusal(code: &str, message: String) -> Refusal {
    let message = cut(message);
    let head = message.trim_start();
    let named = codes::HOST.into_iter().find(|c| {
        head.strip_prefix(c)
            .is_some_and(|rest| rest.is_empty() || rest.starts_with(':'))
    });
    let code = match (named, code) {
        (Some(named), _) => named,
        (None, "throttled") => codes::RATE,
        (None, "not-permitted") => codes::TARGET_NOT_PERMITTED,
        _ => codes::UNAVAILABLE,
    };
    Refusal {
        code,
        retryable: code == codes::RATE,
        message,
    }
}

/// `message` cut to [`MAX_MESSAGE`] bytes at a character boundary.
fn cut(mut message: String) -> String {
    if message.len() > MAX_MESSAGE {
        let mut end = MAX_MESSAGE;
        while !message.is_char_boundary(end) {
            end -= 1;
        }
        message.truncate(end);
    }
    message
}

/// Unit tests only: what the host answers, instead of the host (which a
/// native test has not). Every request is recorded.
#[cfg(test)]
pub mod test_host {
    use std::cell::RefCell;

    use serde_json::Value;

    type Answer = Box<dyn Fn(&Value) -> Option<Value>>;

    thread_local! {
        static HOST: RefCell<Option<Answer>> = const { RefCell::new(None) };
        static SENT: RefCell<Vec<Value>> = const { RefCell::new(Vec::new()) };
    }

    /// Answers this thread's host calls with `answer` (`None`: the call
    /// fails as off wasm).
    pub fn set(answer: impl Fn(&Value) -> Option<Value> + 'static) {
        HOST.with(|h| *h.borrow_mut() = Some(Box::new(answer)));
        SENT.with(|s| s.borrow_mut().clear());
    }

    /// The requests sent since [`set`].
    pub fn sent() -> Vec<Value> {
        SENT.with(|s| s.borrow().clone())
    }

    pub(super) fn answer(bytes: &[u8]) -> Option<Vec<u8>> {
        let request: Value = serde_json::from_slice(bytes).ok()?;
        SENT.with(|s| s.borrow_mut().push(request.clone()));
        let reply = HOST.with(|h| h.borrow().as_ref().and_then(|a| a(&request)))?;
        serde_json::to_vec(&reply).ok()
    }
}
