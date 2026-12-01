//! The contract with DeckPilot: this plugin moved here from DeckPilot's
//! `plugins/first-party/<name>` and must stay a drop-in replacement of what
//! DeckPilot bundles. DeckPilot no longer has its source: it bundles the
//! signed release and keeps that release's files but the module as the
//! contract, `plugins/first-party/contracts/deckpilot.<name>/` (DeckPilot
//! #392). Our manifest is compared with that contract at the commit pinned
//! in `tools/deckpilot.env` (the checkout `tools/build-cli.sh` makes in
//! `.work/deckpilot`): the same id, the same action ids in the same order
//! with the same parameters, the same settings, credential slots, error
//! codes and permissions, so every stored `<id>.<action>` key, workflow node
//! and setting keeps working. Only `version` may differ (equal while this
//! is the release DeckPilot bundles, newer for the next one, never older),
//! and `repository` (the source lives here).
//!
//! Held ahead of the pin (`hostApi` in `official/plugins.json`: this
//! version needs a plugin API the pinned DeckPilot lacks), it is compared
//! with the newest version DeckPilot has the files of that is older than
//! ours (the bundled contract, or a version its privileged policy reviewed
//! before the release: `ahead_base`), and the only other differences are
//! the additions of that API level, the same rule as
//! `tools/check-official.py`: `version` is newer, `engines` may differ
//! (`pluginApi` is exactly `^<hostApi>`), `contributes.variables` is the
//! base's list unchanged as a prefix followed only by variables of a host
//! source of exactly that level (with its value type, scope `project`);
//! at a level of `additions` (1.13: `repository.open`), the base's actions
//! unchanged as a prefix followed only by that level's actions (no
//! privileged usage), the base's error codes plus only that level's, and
//! `open` added to the `resources` permission with a new justification
//! text; and the locales keep every text of the base and add only the
//! texts those additions name, and `messages.*` texts of the module.
//! Anything else still fails.
//!
//! A pinned DeckPilot without this contract fails the test: the comparison
//! is never skipped.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

use serde_json::{Value, json};

const MANIFEST: &str = include_str!("../manifest.json");
const ENV: &str = include_str!("../../../tools/deckpilot.env");
const OFFICIAL: &str = include_str!("../../plugins.json");

/// `hostApi` of this plugin's entry in `official/plugins.json`: the plugin
/// API level it is held ahead of the pin at, if it is.
fn host_api() -> Option<String> {
    let official: Value = serde_json::from_str(OFFICIAL).unwrap();
    official["plugins"]
        .as_array()
        .unwrap()
        .iter()
        .find(|e| e["id"] == format!("deckpilot.{}", name()))
        .and_then(|e| e["hostApi"].as_str())
        .map(str::to_owned)
}

/// DeckPilot's `VariableHostSource`: the plugin API level that introduced
/// each host source and the value type it takes.
fn host_source(source: &str) -> Option<(&'static str, Value)> {
    Some(match source {
        "host:project.id" | "host:project.key" | "host:project.name" => {
            ("1.9", json!({"type": "string"}))
        }
        "host:project.repositories" => ("1.12", json!({"type": "map", "of": "repository"})),
        "host:project.repository" => ("1.12", json!({"type": "object", "shape": "repository"})),
        _ => return None,
    })
}

/// What a level lets a plugin held ahead of the pin add besides its host
/// sources' variables (`AHEAD_ADDITIONS` of `tools/check-official.py`):
/// action ids, error codes, `open` on `resources` (with the one new
/// justification key it then names), `messages.*` texts.
struct Additions {
    actions: &'static [&'static str],
    error_codes: &'static [&'static str],
    resources_open: Option<&'static str>,
    messages: bool,
}

/// A translated text in [`action_shape`]: any `t:` key.
const TEXT: &str = "<t:text>";

/// The reviewed shape of an appended action (`ACTION_SHAPES` of
/// `tools/check-official.py`): every field as here, only its texts free.
fn action_shape(id: &str) -> Option<Value> {
    let param = |key: &str, kind: Value| json!({"key": key, "label": TEXT, "description": TEXT, "required": false, "kind": kind});
    let output =
        |key: &str, kind: &str| json!({"key": key, "label": TEXT, "kind": kind, "always": true});
    (id == "open-repository").then(|| {
        json!({
            "id": "open-repository", "name": TEXT, "description": TEXT, "category": TEXT,
            "parameters": [
                param("repository", json!({"type": "text", "multiline": false, "maxLength": 32})),
                param("projectId", json!({"type": "project"})),
                param("repositoryId", json!({"type": "text", "multiline": false, "maxLength": 36})),
            ],
            "node": {
                "version": 1, "icon": "folder",
                "outputs": [
                    output("projectId", "text"), output("projectKey", "projectKey"),
                    output("projectName", "text"), output("repositoryId", "text"),
                    output("repositoryKey", "text"), output("repositoryName", "text"),
                    output("ide", "text"),
                ],
                "timeoutMs": 15000, "retrySafe": false, "idempotent": false,
                "cancellable": false, "effect": "opens",
            },
        })
    })
}

/// `value` with every `t:` text (name, description, label, category) as
/// [`TEXT`].
fn shape_of(value: &Value) -> Value {
    match value {
        Value::Object(map) => Value::Object(
            map.iter()
                .map(|(k, v)| {
                    let text = ["name", "description", "label", "category"].contains(&k.as_str())
                        && v.as_str()
                            .is_some_and(|t| t.len() > 2 && t.starts_with("t:"));
                    (k.clone(), if text { json!(TEXT) } else { shape_of(v) })
                })
                .collect(),
        ),
        Value::Array(items) => Value::Array(items.iter().map(shape_of).collect()),
        other => other.clone(),
    }
}

fn additions(api: &str) -> Additions {
    match api {
        "1.13" => Additions {
            actions: &["open-repository"],
            error_codes: &[
                "repository-not-in-project",
                "repository-unbound",
                "not-found",
                "invalid-path",
                "ide-not-found",
            ],
            resources_open: Some("permissions.resourcesOpen"),
            messages: true,
        },
        _ => Additions {
            actions: &[],
            error_codes: &[],
            resources_open: None,
            messages: false,
        },
    }
}

/// Every `t:` text in a JSON value, as locale keys.
fn t_keys(value: &Value, out: &mut BTreeSet<String>) {
    match value {
        Value::Object(map) => map.values().for_each(|v| t_keys(v, out)),
        Value::Array(items) => items.iter().for_each(|v| t_keys(v, out)),
        Value::String(text) => {
            if let Some(key) = text.strip_prefix("t:") {
                out.insert(key.to_owned());
            }
        }
        _ => {}
    }
}

/// The actions this version appends to the base's (only `api`'s, none with
/// a privileged usage) and the locale keys they name.
fn added_actions(ours: &Value, theirs: &Value, api: &str) -> BTreeSet<String> {
    let (a, b) = (
        list(ours, "/contributes/actions"),
        list(theirs, "/contributes/actions"),
    );
    assert!(
        a.len() >= b.len() && a[..b.len()] == *b,
        "the base's actions are not unchanged and in order at the start of ours"
    );
    let mut keys = BTreeSet::new();
    let mut seen: BTreeSet<&str> = b.iter().filter_map(|x| x["id"].as_str()).collect();
    for action in &a[b.len()..] {
        let id = action["id"].as_str().unwrap_or_default();
        assert!(
            additions(api).actions.contains(&id),
            "action {id} is appended, but plugin API {api} adds only {:?}",
            additions(api).actions
        );
        assert!(seen.insert(id), "action {id} is declared twice");
        assert_ne!(
            action["node"]["changesContext"],
            json!(true),
            "action {id}: an appended action changes no context"
        );
        for p in list(action, "/parameters") {
            assert_ne!(
                p["kind"]["type"], "resource",
                "action {id}: an appended action has no resource parameter"
            );
        }
        assert_eq!(
            Some(shape_of(action)),
            action_shape(id),
            "action {id} is not its reviewed shape: exactly these parameters, outputs and node fields"
        );
        t_keys(action, &mut keys);
    }
    keys
}

/// The error codes this version adds to the base's (only `api`'s, each
/// `t:errors.<code>`) and the locale keys they name.
fn added_error_codes(ours: &Value, theirs: &Value, api: &str) -> BTreeSet<String> {
    let empty = serde_json::Map::new();
    let a = ours["contributes"]["errorCodes"]
        .as_object()
        .unwrap_or(&empty);
    let b = theirs["contributes"]["errorCodes"]
        .as_object()
        .unwrap_or(&empty);
    for (code, text) in b {
        assert_eq!(
            a.get(code),
            Some(text),
            "error code {code} of the base changed"
        );
    }
    let mut keys = BTreeSet::new();
    for (code, text) in a.iter().filter(|(c, _)| !b.contains_key(*c)) {
        assert!(
            additions(api).error_codes.contains(&code.as_str()),
            "error code {code} is added, but plugin API {api} adds only {:?}",
            additions(api).error_codes
        );
        assert_eq!(
            text,
            &json!(format!("t:errors.{code}")),
            "error code {code}"
        );
        keys.insert(format!("errors.{code}"));
    }
    keys
}

/// `permissions`: the base's, but at a level that allows it the
/// `resources` permission adds `open: true` with a new justification text.
/// The locale key of that text.
fn widened_permissions(ours: &Value, theirs: &Value, api: Option<&str>) -> BTreeSet<String> {
    let mut keys = BTreeSet::new();
    if ours["permissions"] == theirs["permissions"] {
        return keys;
    }
    let allowed = api
        .and_then(|api| additions(api).resources_open)
        .expect("permissions differ from the base's");
    let (a, b) = (list(ours, "/permissions"), list(theirs, "/permissions"));
    assert_eq!(a.len(), b.len(), "permissions");
    for (mine, base) in a.iter().zip(b) {
        if mine == base {
            continue;
        }
        assert_eq!(base["kind"], "resources", "only `resources` may widen");
        assert_eq!(
            base.get("open"),
            None,
            "the base's `resources` has no `open`"
        );
        assert_eq!(mine["open"], json!(true), "`resources` adds `open: true`");
        let strip = |p: &Value, extra: &[&str]| {
            let mut p = p.clone();
            let o = p.as_object_mut().unwrap();
            for k in extra {
                o.remove(*k);
            }
            p
        };
        assert_eq!(
            strip(mine, &["open", "justification"]),
            strip(base, &["justification"]),
            "`resources` adds only `open`"
        );
        // Opening is consented to under its own, new text.
        assert_eq!(
            mine["justification"],
            json!(format!("t:{allowed}")),
            "`resources` with `open` names exactly the new justification"
        );
        assert_ne!(base["justification"], mine["justification"]);
        keys.insert(allowed.to_owned());
    }
    keys
}

/// The variables this version appends to the contract's, checked to be
/// the additions of `api` only, and the locale keys (`t:`) they name.
fn added_variables(ours: &Value, theirs: &Value, api: &str) -> BTreeSet<String> {
    let (a, b) = (
        list(ours, "/contributes/variables"),
        list(theirs, "/contributes/variables"),
    );
    assert!(
        a.len() >= b.len() && a[..b.len()] == *b,
        "the contract's variables are not unchanged and in order at the start of ours"
    );
    let mut keys = BTreeSet::new();
    let mut seen: BTreeSet<String> = b
        .iter()
        .filter_map(|v| v["source"].as_str().map(str::to_owned))
        .collect();
    for v in &a[b.len()..] {
        let id = &v["id"];
        let fields: BTreeSet<&str> = v
            .as_object()
            .map(|o| o.keys().map(String::as_str).collect())
            .unwrap_or_default();
        assert_eq!(
            fields,
            BTreeSet::from([
                "id",
                "name",
                "description",
                "valueType",
                "scope",
                "requires",
                "source"
            ]),
            "variable {id}: exactly these fields (no `sensitive`, `deprecated` or other)"
        );
        let source = v["source"].as_str().unwrap_or_default();
        let (level, value_type) = host_source(source).unwrap_or_else(|| {
            panic!("variable {id}: appended without a host source ({source:?})")
        });
        assert_eq!(
            level, api,
            "variable {id}: `{source}` is of plugin API {level}, not {api}: only the additions of {api} may be made"
        );
        assert_eq!(
            v["valueType"], value_type,
            "variable {id}: the value type of `{source}`"
        );
        assert_eq!(v["scope"], "project", "variable {id}: scope");
        assert_eq!(v["requires"], json!(["project"]), "variable {id}: requires");
        assert!(
            seen.insert(source.to_owned()),
            "variable {id}: `{source}` is declared twice"
        );
        for field in ["name", "description"] {
            if let Some(key) = v[field].as_str().and_then(|t| t.strip_prefix("t:")) {
                keys.insert(key.to_owned());
            }
        }
    }
    keys
}

/// A locale file as `{dotted key: value}`.
fn flat(text: &[u8]) -> BTreeMap<String, Value> {
    fn walk(prefix: &str, value: &Value, out: &mut BTreeMap<String, Value>) {
        match value {
            Value::Object(map) => {
                for (k, v) in map {
                    let key = if prefix.is_empty() {
                        k.clone()
                    } else {
                        format!("{prefix}.{k}")
                    };
                    walk(&key, v, out);
                }
            }
            other => {
                // A dotted key next to a nested one (`{"a": {"b": x},
                // "a.b": y}`) must not collapse into one.
                let previous = out.insert(prefix.to_owned(), other.clone());
                assert!(
                    previous.is_none(),
                    "the locale key `{prefix}` is reached twice"
                );
            }
        }
    }
    let mut out = BTreeMap::new();
    walk("", &serde_json::from_slice(text).unwrap(), &mut out);
    out
}

fn name() -> &'static str {
    env!("CARGO_PKG_NAME")
        .strip_prefix("deckpilot-")
        .expect("a deckpilot-<name> crate")
}

fn pinned_commit() -> &'static str {
    ENV.lines()
        .find_map(|line| line.strip_prefix("DECKPILOT_COMMIT="))
        .expect("tools/deckpilot.env has DECKPILOT_COMMIT")
        .trim()
}

/// The contract's directory: `crates/deckpilot-plugin-registry/publisher/
/// reviewed/<id>-<version>` of the pinned checkout when DeckPilot reviewed
/// this version before its release, else `plugins/first-party/contracts/
/// <id>`, the bundled release's; checked to be the pinned commit.
fn contract_dir() -> PathBuf {
    let (checkout, contract) = pinned_dirs();
    if host_api().is_some() {
        return ahead_base(&checkout, contract);
    }
    // A version DeckPilot's privileged policy reviewed before its release
    // is locked: its files but the module, shaped like a contract.
    let reviewed = checkout.join(format!(
        "{REVIEWED}/deckpilot.{}-{}",
        name(),
        ours()["version"].as_str().unwrap()
    ));
    if reviewed.join("manifest.json").is_file() {
        return reviewed;
    }
    contract
}

const REVIEWED: &str = "crates/deckpilot-plugin-registry/publisher/reviewed";

/// Held ahead of the pin: of the files the pinned DeckPilot has of this
/// plugin (its bundled contract, the versions its privileged policy
/// reviewed), the newest version older than ours; the contract when none
/// is.
fn ahead_base(checkout: &Path, contract: PathBuf) -> PathBuf {
    let ours = version(&ours());
    let mut candidates = vec![contract.clone()];
    if let Ok(entries) = std::fs::read_dir(checkout.join(REVIEWED)) {
        let prefix = format!("deckpilot.{}-", name());
        for entry in entries {
            let path = entry.unwrap().path();
            if path
                .file_name()
                .and_then(|n| n.to_str())
                .is_some_and(|n| n.starts_with(&prefix))
            {
                candidates.push(path);
            }
        }
    }
    let mut best: Option<((u64, u64, u64), PathBuf)> = None;
    for dir in candidates {
        let Ok(text) = std::fs::read_to_string(dir.join("manifest.json")) else {
            continue;
        };
        let manifest: Value = serde_json::from_str(&text).unwrap();
        if manifest["id"] != format!("deckpilot.{}", name()) {
            continue;
        }
        let v = version(&manifest);
        if v < ours && best.as_ref().is_none_or(|(b, _)| v > *b) {
            best = Some((v, dir));
        }
    }
    best.map_or(contract, |(_, dir)| dir)
}

/// The pinned checkout (checked to be the pinned commit) and the bundled
/// release's contract in it.
fn pinned_dirs() -> (PathBuf, PathBuf) {
    let work = std::env::var_os("DECKPILOT_PLUGINS_WORK")
        .map(PathBuf::from)
        .unwrap_or_else(|| Path::new(env!("CARGO_MANIFEST_DIR")).join("../../.work"));
    let checkout = work.join("deckpilot");
    let head = std::fs::read_to_string(checkout.join(".git/HEAD")).unwrap_or_else(|e| {
        panic!(
            "no pinned DeckPilot checkout at {} ({e}): run tools/build-cli.sh",
            checkout.display()
        )
    });
    assert_eq!(
        head.trim(),
        pinned_commit(),
        "{} is not DeckPilot at the pinned commit: run tools/build-cli.sh",
        checkout.display()
    );
    let contract = checkout.join(format!(
        "plugins/first-party/contracts/deckpilot.{}",
        name()
    ));
    (checkout, contract)
}

/// DeckPilot's contract manifest of this plugin at the pinned commit.
fn deckpilot_manifest() -> Value {
    let path = contract_dir().join("manifest.json");
    let text = std::fs::read_to_string(&path).unwrap_or_else(|e| {
        panic!(
            "{} ({e}): the pinned DeckPilot has no contract of this plugin \
             (plugins/first-party/contracts/deckpilot.<name>/)",
            path.display()
        )
    });
    serde_json::from_str(&text).unwrap()
}

fn ours() -> Value {
    serde_json::from_str(MANIFEST).unwrap()
}

fn list<'a>(manifest: &'a Value, pointer: &str) -> &'a [Value] {
    manifest
        .pointer(pointer)
        .and_then(Value::as_array)
        .map(Vec::as_slice)
        .unwrap_or_default()
}

fn keys(items: &[Value], field: &str) -> Vec<String> {
    items
        .iter()
        .map(|item| item[field].as_str().unwrap_or_default().to_owned())
        .collect()
}

fn version(manifest: &Value) -> (u64, u64, u64) {
    let text = manifest["version"].as_str().unwrap();
    let mut parts = text.split('.').map(|p| p.parse::<u64>().unwrap());
    let v = (
        parts.next().unwrap(),
        parts.next().unwrap(),
        parts.next().unwrap(),
    );
    assert!(parts.next().is_none(), "{text} is not x.y.z");
    v
}

#[test]
fn same_id_as_deckpilot() {
    assert_eq!(ours()["id"], deckpilot_manifest()["id"]);
    assert_eq!(ours()["id"], format!("deckpilot.{}", name()));
}

#[test]
fn same_actions_and_parameters_as_deckpilot() {
    let (ours, theirs) = (ours(), deckpilot_manifest());
    if let Some(api) = host_api() {
        added_actions(&ours, &theirs, &api);
        return;
    }
    let (a, b) = (
        list(&ours, "/contributes/actions"),
        list(&theirs, "/contributes/actions"),
    );
    assert_eq!(keys(a, "id"), keys(b, "id"), "action ids");
    for (a, b) in a.iter().zip(b) {
        let id = &a["id"];
        assert_eq!(
            keys(list(a, "/parameters"), "key"),
            keys(list(b, "/parameters"), "key"),
            "parameter keys of {id}"
        );
        assert_eq!(a["parameters"], b["parameters"], "parameters of {id}");
        assert_eq!(a, b, "action {id}");
    }
}

#[test]
fn same_settings_credentials_and_permissions_as_deckpilot() {
    let (ours, theirs) = (ours(), deckpilot_manifest());
    assert_eq!(
        keys(list(&ours, "/contributes/settings/fields"), "key"),
        keys(list(&theirs, "/contributes/settings/fields"), "key"),
        "setting keys"
    );
    assert_eq!(
        keys(list(&ours, "/contributes/credentials"), "key"),
        keys(list(&theirs, "/contributes/credentials"), "key"),
        "credential slots"
    );
    let Some(api) = host_api() else {
        assert_eq!(ours["permissions"], theirs["permissions"], "permissions");
        assert_eq!(ours["contributes"], theirs["contributes"], "contributes");
        return;
    };
    widened_permissions(&ours, &theirs, Some(&api));
    added_variables(&ours, &theirs, &api);
    added_actions(&ours, &theirs, &api);
    added_error_codes(&ours, &theirs, &api);
    let (mut a, mut b) = (ours["contributes"].clone(), theirs["contributes"].clone());
    for c in [&mut a, &mut b] {
        let c = c.as_object_mut().unwrap();
        c.remove("variables");
        if !additions(&api).actions.is_empty() {
            c.remove("actions");
        }
        if !additions(&api).error_codes.is_empty() {
            c.remove("errorCodes");
        }
    }
    assert_eq!(a, b, "contributes, but for the additions of {api}");
}

#[test]
fn only_version_and_repository_differ_from_deckpilot() {
    let (mut ours, mut theirs) = (ours(), deckpilot_manifest());
    assert!(
        version(&ours) >= version(&theirs),
        "{} is older than DeckPilot's contract {}: the source here is the bundled release or a newer one",
        ours["version"],
        theirs["version"]
    );
    let api = host_api();
    if let Some(api) = &api {
        assert!(
            version(&ours) > version(&theirs),
            "held ahead of the pin, {} is a newer version than the contract's",
            ours["version"]
        );
        assert_eq!(ours["engines"]["pluginApi"], format!("^{api}"));
    }
    assert_eq!(
        ours["repository"]["url"],
        "https://github.com/knittingcode/deckpilot-plugins"
    );
    assert_eq!(
        ours["repository"]["directory"],
        format!("official/{}", name())
    );
    for manifest in [&mut ours, &mut theirs] {
        let object = manifest.as_object_mut().unwrap();
        object.remove("version");
        object.remove("repository");
        if api.is_some() {
            // `contributes` and `permissions` are compared, but for the
            // additions, by same_settings_credentials_and_permissions_as_deckpilot;
            // of `engines`, only the host it needs may differ.
            let engines = object["engines"].as_object_mut().unwrap();
            engines.remove("pluginApi");
            engines.remove("deckpilot");
            object.remove("contributes");
            object.remove("permissions");
        }
    }
    assert_eq!(ours, theirs);
}

/// Besides the manifest and the module, what a bundle takes from a package
/// (the pins of DeckPilot's `build.sh`): the same files as the contract,
/// byte for byte.
#[test]
fn same_shipped_files_as_deckpilot() {
    fn shipped(base: &Path) -> Vec<(String, Vec<u8>)> {
        let mut files = vec![(
            "LICENSE".to_owned(),
            std::fs::read(base.join("LICENSE")).unwrap(),
        )];
        for dir in ["assets", "locales"] {
            let Ok(entries) = std::fs::read_dir(base.join(dir)) else {
                continue;
            };
            for entry in entries {
                let path = entry.unwrap().path();
                assert!(
                    path.is_file(),
                    "{}: only files, no subdirectory",
                    path.display()
                );
                let rel = format!("{dir}/{}", path.file_name().unwrap().to_str().unwrap());
                files.push((rel, std::fs::read(&path).unwrap()));
            }
        }
        files.sort();
        files
    }
    deckpilot_manifest(); // the contract exists at the pinned commit
    let theirs = contract_dir();
    let (a, b) = (
        shipped(Path::new(env!("CARGO_MANIFEST_DIR"))),
        shipped(&theirs),
    );
    let names = |f: &[(String, Vec<u8>)]| f.iter().map(|(n, _)| n.clone()).collect::<Vec<_>>();
    assert_eq!(names(&a), names(&b), "shipped files");
    let added = host_api().map(|api| {
        let (ours, theirs) = (ours(), deckpilot_manifest());
        let mut keys = added_variables(&ours, &theirs, &api);
        if !additions(&api).actions.is_empty() {
            keys.extend(added_actions(&ours, &theirs, &api));
        }
        if !additions(&api).error_codes.is_empty() {
            keys.extend(added_error_codes(&ours, &theirs, &api));
        }
        keys.extend(widened_permissions(&ours, &theirs, Some(&api)));
        let fresh: BTreeSet<String> = additions(&api)
            .resources_open
            .filter(|k| keys.contains(*k))
            .map(str::to_owned)
            .into_iter()
            .collect();
        (keys, additions(&api).messages, fresh)
    });
    for ((name, ours), (_, theirs)) in a.iter().zip(&b) {
        match &added {
            // Held ahead of the pin: a locale keeps every text of the
            // contract and adds only those of the appended variables.
            Some((added, messages, fresh)) if name.starts_with("locales/") => {
                let (ours, theirs) = (flat(ours), flat(theirs));
                for key in fresh {
                    assert!(
                        !theirs.contains_key(key),
                        "{name}: `{key}` is DeckPilot's already; a widened permission names a new text"
                    );
                }
                for (key, text) in &theirs {
                    assert_eq!(
                        ours.get(key),
                        Some(text),
                        "{name}: `{key}` differs from DeckPilot's"
                    );
                }
                let new: BTreeSet<&String> = ours
                    .keys()
                    .filter(|k| !theirs.contains_key(*k))
                    .filter(|k| !(*messages && k.starts_with("messages.")))
                    .collect();
                for key in &new {
                    assert!(
                        added.contains(*key),
                        "{name}: `{key}` is added, but no addition names it"
                    );
                }
                for key in added {
                    assert!(
                        ours.contains_key(key),
                        "{name}: `{key}`, a text of an addition, is missing"
                    );
                }
            }
            _ => assert!(ours == theirs, "{name} differs from DeckPilot's"),
        }
    }
}

/// The additions rules themselves, on mutations of our manifest against a
/// base derived from it (the 1.13 additions taken out): no pinned
/// checkout needed.
mod additions_rules {
    use std::panic::{AssertUnwindSafe, catch_unwind};

    use serde_json::{Value, json};

    use super::{added_actions, ours, widened_permissions};

    /// What a mutation is, and the mutation.
    type Mutation = (&'static str, fn(&mut Value));

    fn base() -> Value {
        let mut m = ours();
        m["contributes"]["actions"]
            .as_array_mut()
            .unwrap()
            .retain(|a| a["id"] != "open-repository");
        let resources = m["permissions"]
            .as_array_mut()
            .unwrap()
            .iter_mut()
            .find(|p| p["kind"] == "resources")
            .unwrap();
        resources.as_object_mut().unwrap().remove("open");
        resources["justification"] = json!("t:permissions.resources");
        m
    }

    fn open_action(m: &mut Value) -> &mut Value {
        m["contributes"]["actions"]
            .as_array_mut()
            .unwrap()
            .iter_mut()
            .find(|a| a["id"] == "open-repository")
            .unwrap()
    }

    fn resources(m: &mut Value) -> &mut Value {
        m["permissions"]
            .as_array_mut()
            .unwrap()
            .iter_mut()
            .find(|p| p["kind"] == "resources")
            .unwrap()
    }

    fn refused(mutate: impl Fn(&mut Value)) -> bool {
        let mut m = ours();
        mutate(&mut m);
        let base = base();
        catch_unwind(AssertUnwindSafe(|| {
            added_actions(&m, &base, "1.13");
            widened_permissions(&m, &base, Some("1.13"));
        }))
        .is_err()
    }

    #[test]
    fn the_committed_additions_are_accepted() {
        assert!(!refused(|_| {}));
        // Its texts are free.
        assert!(!refused(
            |m| open_action(m)["name"] = json!("t:actions.other.name")
        ));
    }

    #[test]
    fn the_appended_action_is_exactly_its_reviewed_shape() {
        let mutations: [Mutation; 8] = [
            ("a 1.14 script parameter", |m| {
                open_action(m)["parameters"].as_array_mut().unwrap().push(
                    json!({"key": "script", "label": "t:x", "required": false, "kind": {"type": "script"}}),
                )
            }),
            ("node.openUrl", |m| {
                open_action(m)["node"]["openUrl"] = json!({"param": "url"})
            }),
            ("an extra secret output", |m| {
                open_action(m)["node"]["outputs"]
                    .as_array_mut()
                    .unwrap()
                    .push(
                        json!({"key": "token", "label": "t:x", "kind": "secret", "always": false}),
                    )
            }),
            ("effect modifies and retrySafe", |m| {
                open_action(m)["node"]["effect"] = json!("modifies");
                open_action(m)["node"]["retrySafe"] = json!(true);
            }),
            ("a required repository", |m| {
                open_action(m)["parameters"][0]["required"] = json!(true)
            }),
            ("a longer key", |m| {
                open_action(m)["parameters"][0]["kind"]["maxLength"] = json!(64)
            }),
            ("an output missing", |m| {
                open_action(m)["node"]["outputs"]
                    .as_array_mut()
                    .unwrap()
                    .pop();
            }),
            ("a plain-text name", |m| {
                open_action(m)["name"] = json!("Open")
            }),
        ];
        for (what, mutate) in mutations {
            assert!(refused(mutate), "{what} is accepted");
        }
    }

    #[test]
    fn opening_names_exactly_the_new_justification() {
        let mutations: [Mutation; 3] = [
            ("the plugin's name", |m| {
                resources(m)["justification"] = json!("t:plugin.name")
            }),
            ("the unchanged text", |m| {
                resources(m)["justification"] = json!("t:permissions.resources")
            }),
            ("another new key", |m| {
                resources(m)["justification"] = json!("t:permissions.other")
            }),
        ];
        for (what, mutate) in mutations {
            assert!(refused(mutate), "{what} is accepted");
        }
    }
}
