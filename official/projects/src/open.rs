//! Plugin API 1.13's `repository.open`: a repository of a project opened in
//! its IDE (DeckPilot `plugins/runtime/crates/abi/src/privileged.rs`), sent
//! through the raw host call of guest ABI 1. The SDK pinned here predates
//! the operation; the JSON is exactly the ABI's, and only the host import
//! `deckpilot_v1.host_call` is used (as `deckpilot.calls` does for its own
//! operations). Once the SDK pin carries the typed call, [`open`] is the
//! one function to switch.
//!
//! The plugin names a project id and a repository KEY (or a repository's
//! stable id), never a path, an executable or an IDE: the agent looks the
//! repository up in that project only, plans the launch from the
//! repository's (or the project's default) IDE settings, and starts it
//! without a shell. It needs the `resources` grant with `open` and a run
//! the user started, exactly like `resource.open`.

use serde_json::{Map, Value, json};

/// The operation's name in the host call.
pub const OP: &str = "repository.open";

/// The error codes of `repository.open`, as the agent starts its messages
/// with them (`repository-not-in-project: …`).
pub mod codes {
    pub const NO_ACTIVE_PROJECT: &str = "no-active-project";
    pub const PROJECT_NOT_IN_PROFILE: &str = "project-not-in-profile";
    pub const REPOSITORY_NOT_IN_PROJECT: &str = "repository-not-in-project";
    pub const REPOSITORY_UNBOUND: &str = "repository-unbound";
    pub const NOT_FOUND: &str = "not-found";
    pub const INVALID_PATH: &str = "invalid-path";
    pub const IDE_NOT_FOUND: &str = "ide-not-found";
    pub const NOT_PERMITTED: &str = "not-permitted";

    /// Every code the agent may start a refusal of `repository.open` with.
    pub const ALL: [&str; 8] = [
        NO_ACTIVE_PROJECT,
        PROJECT_NOT_IN_PROFILE,
        REPOSITORY_NOT_IN_PROJECT,
        REPOSITORY_UNBOUND,
        NOT_FOUND,
        INVALID_PATH,
        IDE_NOT_FOUND,
        NOT_PERMITTED,
    ];
}

/// Which repository to open: by key within the project, or by its stable
/// id. Exactly one (the request's rule).
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Target {
    Key(String),
    Id(String),
}

/// The request: the project (the run's when `None`) and the repository.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Request {
    pub project_id: Option<String>,
    pub target: Target,
}

impl Request {
    /// The request's JSON (`args`), fields omitted when absent.
    pub fn args(&self) -> Value {
        let mut args = Map::new();
        if let Some(id) = &self.project_id {
            args.insert("projectId".into(), json!(id));
        }
        match &self.target {
            Target::Key(key) => args.insert("repository".into(), json!(key)),
            Target::Id(id) => args.insert("repositoryId".into(), json!(id)),
        };
        Value::Object(args)
    }
}

/// The answer: what was opened, and in which IDE kind.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Opened {
    pub project_id: String,
    pub project_key: String,
    pub project_name: String,
    pub repository_id: String,
    pub repository_key: String,
    pub repository_name: String,
    /// `phpstorm`, `vscode` or `system`; `other` for a kind a newer agent
    /// knows and this plugin does not (the ABI's `IdeKind::Other`).
    pub ide: String,
}

/// The IDE kinds the answer may name.
pub const IDE_KINDS: [&str; 3] = ["phpstorm", "vscode", "system"];

/// Why the host did not open it: the ABI's code of the call (`failed`,
/// `not-permitted`, `unsupported-op`…) and its message, which starts with
/// one of [`codes`] when the agent names the reason. `None` as the code:
/// no host to ask (off wasm, or a reply that is not one).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HostError {
    pub code: Option<String>,
    pub message: String,
}

/// Opens the repository (op `repository.open`).
pub fn open(request: &Request) -> Result<Opened, HostError> {
    let call = json!({"op": OP, "args": request.args()});
    let bytes = serde_json::to_vec(&call).map_err(|_| malformed())?;
    let reply = send(&bytes).ok_or(HostError {
        code: None,
        message: "no host to open the repository".into(),
    })?;
    let reply: Value = serde_json::from_slice(&reply).map_err(|_| malformed())?;
    if let Some(error) = reply.get("error") {
        return Err(HostError {
            code: Some(text(error, "code").unwrap_or_default()),
            message: text(error, "message").unwrap_or_default(),
        });
    }
    let ok = reply.get("ok").ok_or_else(malformed)?;
    let opened = parse(ok).ok_or_else(malformed)?;
    // The project asked for, or the answer is not this request's.
    if request
        .project_id
        .as_ref()
        .is_some_and(|id| *id != opened.project_id)
    {
        return Err(malformed());
    }
    Ok(opened)
}

fn text(value: &Value, key: &str) -> Option<String> {
    value.get(key).and_then(Value::as_str).map(str::to_owned)
}

/// The `ok` value, unknown fields ignored (host to guest only).
fn parse(ok: &Value) -> Option<Opened> {
    let ide = text(ok, "ide")?;
    let opened = Opened {
        project_id: text(ok, "projectId")?,
        project_key: text(ok, "projectKey")?,
        project_name: text(ok, "projectName")?,
        repository_id: text(ok, "repositoryId")?,
        repository_key: text(ok, "repositoryKey")?,
        repository_name: text(ok, "repositoryName")?,
        ide: if IDE_KINDS.contains(&ide.as_str()) {
            ide
        } else {
            "other".into()
        },
    };
    Some(opened)
}

/// The ABI-level code [`open`] gives a reply it cannot read (the shared
/// `invalid-result`).
pub const MALFORMED: &str = "invalid-result";

fn malformed() -> HostError {
    HostError {
        code: Some(MALFORMED.into()),
        message: "malformed reply from the host".into(),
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

/// Unit tests only: what the agent answers to `repository.open`, instead of
/// the raw host call (which a native test has not; the SDK's `MockHost`
/// answers the typed operations). Every request is recorded.
#[cfg(test)]
pub mod test_host {
    use std::cell::RefCell;

    use serde_json::Value;

    type Answer = Box<dyn Fn(&Value) -> Option<Value>>;

    thread_local! {
        static HOST: RefCell<Option<Answer>> = const { RefCell::new(None) };
        static SENT: RefCell<Vec<Value>> = const { RefCell::new(Vec::new()) };
    }

    /// Answers this thread's raw host calls with `answer` (`None`: the
    /// call fails as off wasm).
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
