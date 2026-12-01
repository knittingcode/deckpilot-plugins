//! Native unit tests: the definition agrees with manifest.json, the
//! manifest and its translations are valid, and every action behaves, with
//! the agent replaced by `MockHost` (a profile's projects, the active one
//! and their roles, switched as the agent's `ProjectSwitcher` does). The
//! run through the real agent is `apps/agent/tests/plugins_projects.rs`.

use std::cell::RefCell;
use std::collections::BTreeMap;
use std::rc::Rc;

use deckpilot_plugin_sdk::testing::{MockHost, manifest_mismatches};
use deckpilot_plugin_sdk::{ActionOutcome, CallErrorCode, CallResult, CapabilityRequest};
use serde_json::{Value, json};

use super::*;

const MANIFEST: &str = include_str!("../manifest.json");
const EN: &str = include_str!("../locales/en.json");
const PL: &str = include_str!("../locales/pl.json");
const SCHEMA: &str = include_str!("../../../schemas/plugin-manifest.schema.json");

fn manifest() -> Value {
    serde_json::from_str(MANIFEST).unwrap()
}

/// The plugin API 1.13 the manifest needs (`repository.open`, after 1.12's
/// typed repository variables); the pinned SDK knows 1.9 only.
const REPOSITORY_OPEN_API: &str = "^1.13";

/// The manifest as the pinned SDK and schema can read it: without the
/// variables of plugin API 1.12 (asserted exactly below), at the SDK's
/// level.
fn manifest_at_the_pinned_api() -> Value {
    let mut m = manifest();
    assert_eq!(m["engines"]["pluginApi"], REPOSITORY_OPEN_API);
    m["engines"]["pluginApi"] = json!(format!("^{}", plugin().api_level()));
    m["contributes"]["variables"]
        .as_array_mut()
        .unwrap()
        .retain(|v| !matches!(v["valueType"]["type"].as_str(), Some("map" | "object")));
    m
}

#[test]
fn the_definition_matches_the_manifest() {
    // The pinned SDK describes at most plugin API 1.9 (the host computes
    // the 1.12 variables; 1.13's `repository.open` is a raw host call).
    assert_eq!(plugin().api_level(), PRIVILEGED_API_LEVEL);
    assert_eq!(
        manifest_mismatches(&plugin(), &manifest_at_the_pinned_api()),
        Vec::<String>::new()
    );
    plugin().validate().unwrap();
}

#[test]
fn the_manifest_is_valid_and_declares_the_projects_screen() {
    let schema: Value = serde_json::from_str(SCHEMA).unwrap();
    let validator = jsonschema::validator_for(&schema).unwrap();
    let errors: Vec<String> = validator
        .iter_errors(&manifest_at_the_pinned_api())
        .map(|e| format!("{}: {e}", e.instance_path()))
        .collect();
    assert!(errors.is_empty(), "{errors:?}");
    let m = manifest();
    assert_eq!(m["engines"]["deckpilot"], ">=0.16.0 <1.0.0");
    let kinds: Vec<Value> = m["permissions"]
        .as_array()
        .unwrap()
        .iter()
        .map(|p| {
            let mut p = p.clone();
            p.as_object_mut().unwrap().remove("justification");
            p
        })
        .collect();
    assert_eq!(
        kinds,
        [
            json!({"kind": "projectContext", "select": true}),
            // `open` (0.3.0): `repository.open`, like `resource.open`, only
            // in runs the user started.
            json!({"kind": "resources", "paths": true, "open": true}),
            json!({"kind": "profile", "read": ["project"]}),
            json!({"kind": "hostViews"}),
        ]
    );
    assert_eq!(
        m["contributes"]["views"],
        json!([{"id": "projects", "kind": "projects", "context": "profile"}])
    );
    assert_eq!(m["contributes"]["navigation"][0]["view"], "projects");
    assert_eq!(m["contributes"]["statusItems"], json!(["activeProject"]));
    assert_eq!(m["contributes"]["dashboardCards"], json!(["activeProject"]));
    // The host-published variables: the built-in's `projects.current.*`,
    // then the typed repository variables of plugin API 1.12 (DeckPilot's
    // VariableHostSource::value_type), all project values.
    let variables: Vec<(&str, &str, Value)> = m["contributes"]["variables"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| {
            assert_eq!(v["scope"], "project");
            assert_eq!(v["requires"], json!(["project"]));
            (
                v["id"].as_str().unwrap(),
                v["source"].as_str().unwrap(),
                v["valueType"].clone(),
            )
        })
        .collect();
    assert_eq!(
        variables,
        [
            ("current.id", "host:project.id", json!({"type": "string"})),
            ("current.key", "host:project.key", json!({"type": "string"})),
            (
                "current.name",
                "host:project.name",
                json!({"type": "string"})
            ),
            (
                "current.repositories",
                "host:project.repositories",
                json!({"type": "map", "of": "repository"})
            ),
            (
                "current.repository",
                "host:project.repository",
                json!({"type": "object", "shape": "repository"})
            ),
        ]
    );
    // Every action of the built-in, the deprecated ones flagged and
    // pointing at their replacement.
    let actions: Vec<(&str, bool)> = m["contributes"]["actions"]
        .as_array()
        .unwrap()
        .iter()
        .map(|a| (a["id"].as_str().unwrap(), a["deprecated"] == true))
        .collect();
    assert_eq!(
        actions,
        [
            ("cycle", false),
            ("select", false),
            ("current", false),
            ("repository", false),
            ("documentation", false),
            ("resolve-resource", false),
            ("next", true),
            ("previous", true),
            ("active", true),
            ("open-repository", false),
        ]
    );
    // `open-repository` changes no context and has no privileged usage of
    // its own: the `resources` grant with `open` is what it needs.
    let open = &m["contributes"]["actions"][9];
    assert_eq!(open["node"]["effect"], "opens");
    assert_eq!(open["node"].get("changesContext"), None);
    let params: Vec<(&str, &str)> = open["parameters"]
        .as_array()
        .unwrap()
        .iter()
        .map(|p| {
            assert_eq!(p["required"], false);
            (
                p["key"].as_str().unwrap(),
                p["kind"]["type"].as_str().unwrap(),
            )
        })
        .collect();
    assert_eq!(
        params,
        [
            (REPOSITORY, "text"),
            (PROJECT_ID, "project"),
            (REPOSITORY_ID, "text")
        ]
    );
    let outputs: Vec<&str> = open["node"]["outputs"]
        .as_array()
        .unwrap()
        .iter()
        .map(|o| o["key"].as_str().unwrap())
        .collect();
    assert_eq!(
        outputs,
        [
            "projectId",
            "projectKey",
            "projectName",
            "repositoryId",
            "repositoryKey",
            "repositoryName",
            "ide"
        ]
    );
    // Every code `repository.open` names that is not a shared one.
    let declared: Vec<&String> = m["contributes"]["errorCodes"]
        .as_object()
        .unwrap()
        .keys()
        .collect();
    for code in open::codes::ALL {
        let shared = [codes::NO_ACTIVE_PROJECT, codes::NOT_PERMITTED].contains(&code);
        assert_eq!(declared.iter().any(|d| *d == code), !shared, "{code}");
    }
    assert_eq!(
        m["contributes"]["settings"]["fields"][0]["key"],
        WRAP_AROUND
    );
}

fn flat(text: &str) -> BTreeMap<String, String> {
    fn walk(prefix: &str, value: &Value, out: &mut BTreeMap<String, String>) {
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
            Value::String(s) => {
                out.insert(prefix.to_owned(), s.clone());
            }
            other => panic!("{prefix}: {other}"),
        }
    }
    let mut out = BTreeMap::new();
    walk("", &serde_json::from_str(text).unwrap(), &mut out);
    out
}

#[test]
fn every_text_is_translated_into_english_and_polish() {
    let (en, pl) = (flat(EN), flat(PL));
    assert_eq!(en.keys().collect::<Vec<_>>(), pl.keys().collect::<Vec<_>>());
    for key in MANIFEST.split('"').filter_map(|s| s.strip_prefix("t:")) {
        assert!(en.contains_key(key), "en lacks {key}");
    }
    for (key, english) in messages::ALL {
        assert_eq!(
            en.get(&format!("messages.{key}")).map(String::as_str),
            Some(*english),
            "messages.{key}"
        );
    }
    assert_eq!(
        en.keys().filter(|k| k.starts_with("messages.")).count(),
        messages::ALL.len()
    );
}

// ------------------------------------------------------------ the agent

/// A profile's projects as the agent keeps them, and what it was asked.
#[derive(Debug, Clone)]
struct Profile {
    /// Key, name; ids are `p<index>`.
    projects: Vec<(&'static str, &'static str)>,
    active: Option<usize>,
    /// Bound roles: `(project index, role) → (kind, label, path)`.
    roles: BTreeMap<(usize, &'static str), (ResourceKind, &'static str, Option<&'static str>)>,
    wrap: bool,
    /// A run the user did not start: switches are refused.
    not_user: bool,
    /// The app shows Polish: `locale.translate` answers from `pl.json`.
    polish: bool,
}

fn shop() -> Profile {
    Profile {
        projects: vec![("SHOP", "Shop"), ("CMR", "Customer"), ("CMS", "Content")],
        active: Some(0),
        roles: [
            (
                (0, "repository"),
                (ResourceKind::Directory, "shop.repo", Some("/src/shop")),
            ),
            ((0, "docs"), (ResourceKind::Url, "shop.docs", None)),
            (
                (0, "compose"),
                (ResourceKind::DockerEnvironment, "shop.docker", None),
            ),
            (
                (1, "repository"),
                (ResourceKind::Directory, "cmr.repo", Some("/src/cmr")),
            ),
        ]
        .into(),
        wrap: true,
        not_user: false,
        polish: false,
    }
}

fn info(profile: &Profile, index: usize) -> Value {
    let (key, name) = profile.projects[index];
    json!({"id": format!("p{index}"), "key": key, "name": name})
}

struct Agent {
    host: MockHost,
    profile: Rc<RefCell<Profile>>,
    switches: Rc<RefCell<Vec<String>>>,
}

fn agent(profile: Profile) -> Agent {
    let state = Rc::new(RefCell::new(profile));
    let switches = Rc::new(RefCell::new(Vec::new()));
    let (seen, switched) = (state.clone(), switches.clone());
    let host = MockHost::new(move |request| {
        let mut p = seen.borrow_mut();
        let refuse_switch = || {
            CallResult::error(
                CallErrorCode::NotPermitted,
                "privileged operations need a run the user started",
            )
        };
        match request {
            CapabilityRequest::SettingsGet(_) => CallResult::Ok(json!({ WRAP_AROUND: p.wrap })),
            CapabilityRequest::ProjectList(_) => CallResult::Ok(json!({
                "projects": (0..p.projects.len()).map(|i| info(&p, i)).collect::<Vec<_>>()
            })),
            CapabilityRequest::ProjectCurrent(_) => {
                CallResult::Ok(p.active.map_or(Value::Null, |i| info(&p, i)))
            }
            CapabilityRequest::ProjectSelect(s) => {
                if p.not_user {
                    return refuse_switch();
                }
                let Some(index) = (0..p.projects.len()).find(|i| format!("p{i}") == s.id) else {
                    return CallResult::error(
                        CallErrorCode::Failed,
                        "not-found: the active profile has no such project",
                    );
                };
                p.active = Some(index);
                switched.borrow_mut().push(format!("p{index}"));
                CallResult::Ok(info(&p, index))
            }
            CapabilityRequest::ProjectCycle(c) => {
                if p.not_user {
                    return refuse_switch();
                }
                let n = p.projects.len();
                if n == 0 {
                    return CallResult::error(
                        CallErrorCode::Failed,
                        "no-projects: this profile has no projects",
                    );
                }
                let wrap = c.wrap.unwrap_or(true);
                let next = match (c.direction, p.active) {
                    (CycleDirection::Next, Some(i)) if i + 1 == n && !wrap => {
                        return CallResult::error(
                            CallErrorCode::Failed,
                            "at-last-project: already at the last project",
                        );
                    }
                    (CycleDirection::Previous, Some(0)) if !wrap => {
                        return CallResult::error(
                            CallErrorCode::Failed,
                            "at-first-project: already at the first project",
                        );
                    }
                    (CycleDirection::Next, Some(i)) => (i + 1) % n,
                    (CycleDirection::Previous, Some(i)) => (i + n - 1) % n,
                    (CycleDirection::Next, None) => 0,
                    (CycleDirection::Previous, None) => n - 1,
                };
                p.active = Some(next);
                switched.borrow_mut().push(format!("p{next}"));
                CallResult::Ok(info(&p, next))
            }
            CapabilityRequest::ResourceResolve(r) => {
                let role = r.role.as_deref().unwrap();
                let index = match &r.project_id {
                    Some(id) => (0..p.projects.len())
                        .find(|i| format!("p{i}") == *id)
                        .unwrap(),
                    None => match p.active {
                        Some(i) => i,
                        None => {
                            return CallResult::error(
                                CallErrorCode::Unavailable,
                                "no-active-project: no project is active",
                            );
                        }
                    },
                };
                let Some((kind, label, path)) = p.roles.get(&(index, role)).copied() else {
                    return CallResult::error(
                        CallErrorCode::Failed,
                        format!(
                            "resource-role-missing: the project does not define the resource \
                             role `{role}`"
                        ),
                    );
                };
                if !r.kinds.contains(&kind) {
                    return CallResult::error(
                        CallErrorCode::NotPermitted,
                        format!("resource-kind-mismatch: `{label}` is not of that kind"),
                    );
                }
                CallResult::Ok(
                    json!({"handle": "a".repeat(32), "kind": kind, "label": label,
                                      "displayPath": path}),
                )
            }
            CapabilityRequest::LocaleTranslate(t) if p.polish => {
                let params: Vec<(&str, TranslateArg)> = t
                    .params
                    .iter()
                    .map(|(k, v)| (k.as_str(), v.clone()))
                    .collect();
                match flat(PL).get(&t.key) {
                    Some(text) => CallResult::Ok(json!({"text": fill(text, &params)})),
                    None => CallResult::Ok(json!({"text": t.key, "missing": true})),
                }
            }
            CapabilityRequest::LocaleTranslate(_) => {
                CallResult::error(CallErrorCode::UnsupportedOp, "an older agent")
            }
            other => panic!("unexpected request {other:?}"),
        }
    });
    Agent {
        host,
        profile: state,
        switches,
    }
}

type Answer = Result<(String, BTreeMap<String, String>), (String, String)>;

impl Agent {
    fn run(&mut self, action: &str, params: Value) -> Answer {
        match self.host.invoke(&plugin(), action, params) {
            ActionOutcome::Ok { message, data } => Ok((
                message.unwrap_or_default(),
                data.into_iter()
                    .map(|(k, v)| {
                        let v = serde_json::to_value(v).unwrap();
                        (k, v.as_str().map_or_else(|| v.to_string(), str::to_owned))
                    })
                    .collect(),
            )),
            ActionOutcome::Failed { code, message, .. } => Err((code, message.unwrap_or_default())),
            other => panic!("{other:?}"),
        }
    }

    fn active(&self) -> Option<usize> {
        self.profile.borrow().active
    }

    fn switches(&self) -> Vec<String> {
        self.switches.borrow().clone()
    }
}

fn key_of(answer: &Answer) -> &str {
    &answer.as_ref().unwrap().1["projectKey"]
}

// ----------------------------------------------------------- switching

#[test]
fn cycle_moves_in_either_direction_and_wraps() {
    let mut agent = agent(shop());
    let answer = agent.run("cycle", json!({"direction": "next"}));
    assert_eq!(answer.as_ref().unwrap().0, "switched to CMR");
    assert_eq!(key_of(&answer), "CMR");
    assert_eq!(answer.as_ref().unwrap().1["projectId"], "p1");
    assert_eq!(answer.as_ref().unwrap().1["projectName"], "Customer");
    assert_eq!(key_of(&agent.run("cycle", json!({}))), "CMS");
    assert_eq!(key_of(&agent.run("cycle", json!({}))), "SHOP", "wraps");
    assert_eq!(
        key_of(&agent.run("cycle", json!({"direction": "previous"}))),
        "CMS"
    );
    assert_eq!(agent.switches(), ["p1", "p2", "p0", "p2"]);
}

#[test]
fn cycle_follows_the_wrap_setting() {
    let mut agent = agent(Profile {
        wrap: false,
        active: Some(2),
        ..shop()
    });
    assert_eq!(
        agent
            .run("cycle", json!({"direction": "next"}))
            .unwrap_err(),
        (
            codes::AT_LAST.to_owned(),
            "already at the last project".to_owned()
        )
    );
    agent.profile.borrow_mut().active = Some(0);
    assert_eq!(
        agent.run("previous", json!({})).unwrap_err().0,
        codes::AT_FIRST
    );
    assert_eq!(agent.switches(), Vec::<String>::new());
}

#[test]
fn cycle_without_projects_fails_and_with_one_changes_nothing() {
    let mut agent = agent(Profile {
        projects: vec![],
        active: None,
        roles: BTreeMap::new(),
        ..shop()
    });
    assert_eq!(
        agent.run("cycle", json!({})).unwrap_err().0,
        codes::NO_PROJECTS
    );
    let mut agent = self::agent(Profile {
        projects: vec![("SHOP", "Shop")],
        ..shop()
    });
    let answer = agent.run("next", json!({}));
    assert_eq!(answer.as_ref().unwrap().0, "SHOP is the only project");
    assert_eq!(agent.switches(), Vec::<String>::new());
    // A single project that is not active yet is selected.
    let mut agent = self::agent(Profile {
        projects: vec![("SHOP", "Shop")],
        active: None,
        ..shop()
    });
    assert_eq!(key_of(&agent.run("cycle", json!({}))), "SHOP");
}

#[test]
fn next_and_previous_are_cycle() {
    let mut agent = agent(shop());
    assert_eq!(key_of(&agent.run("next", json!({}))), "CMR");
    assert_eq!(key_of(&agent.run("previous", json!({}))), "SHOP");
    assert_eq!(key_of(&agent.run("previous", json!({}))), "CMS");
}

#[test]
fn switching_is_refused_in_runs_the_user_did_not_start() {
    let mut agent = agent(Profile {
        not_user: true,
        ..shop()
    });
    for (action, params) in [
        ("cycle", json!({})),
        ("next", json!({})),
        ("previous", json!({})),
        ("select", json!({"projectId": "p1"})),
    ] {
        let (code, _) = agent.run(action, params).unwrap_err();
        assert_eq!(code, "not-permitted", "{action}");
    }
    assert_eq!(agent.active(), Some(0));
    assert_eq!(agent.switches(), Vec::<String>::new());
}

#[test]
fn select_switches_to_a_project_of_the_profile() {
    let mut agent = agent(shop());
    let answer = agent.run("select", json!({"projectId": "p2"}));
    assert_eq!(answer.as_ref().unwrap().0, "selected CMS");
    assert_eq!(agent.active(), Some(2));
    // Without a project: the current one, nothing changes.
    let answer = agent.run("select", json!({}));
    assert_eq!(answer.as_ref().unwrap().0, "CMS is active");
    assert_eq!(agent.switches(), ["p2"]);
    // A project of another profile.
    assert_eq!(
        agent.run("select", json!({"projectId": "p9"})).unwrap_err(),
        (
            codes::NOT_IN_PROFILE.to_owned(),
            "the project does not belong to the active profile".to_owned()
        )
    );
    let mut agent = self::agent(Profile {
        active: None,
        ..shop()
    });
    assert_eq!(
        agent.run("select", json!({})).unwrap_err().0,
        codes::NO_ACTIVE_PROJECT
    );
}

// ------------------------------------------------------------- reading

#[test]
fn current_and_active_report_the_project_without_changing_it() {
    let mut agent = agent(shop());
    for action in ["current", "active"] {
        let (message, data) = agent.run(action, json!({})).unwrap();
        assert_eq!(message, "SHOP (Shop)");
        assert_eq!(data["projectId"], "p0");
        assert_eq!(data["projectKey"], "SHOP");
        assert_eq!(data["projectName"], "Shop");
    }
    assert_eq!(agent.switches(), Vec::<String>::new());
    let mut agent = self::agent(Profile {
        active: None,
        ..shop()
    });
    assert_eq!(
        agent.run("current", json!({})).unwrap_err(),
        (
            codes::NO_ACTIVE_PROJECT.to_owned(),
            "no project is active".to_owned()
        )
    );
}

#[test]
fn resource_actions_resolve_roles_of_the_current_or_a_named_project() {
    let mut agent = agent(shop());
    let (message, data) = agent.run("repository", json!({})).unwrap();
    assert_eq!(message, "SHOP repository: /src/shop");
    assert_eq!(data["resource"], "repository");
    assert_eq!(data["resourceKey"], "shop.repo");
    assert_eq!(data["kind"], "directory");
    assert_eq!(data["value"], "/src/shop");
    // A page: its key, never its address.
    let (message, data) = agent.run("documentation", json!({})).unwrap();
    assert_eq!(message, "SHOP docs: shop.docs");
    assert_eq!(data["kind"], "url");
    assert_eq!(data["value"], "");
    // Docker environments through the second lookup.
    let (_, data) = agent
        .run("resolve-resource", json!({"resource": " compose "}))
        .unwrap();
    assert_eq!(data["kind"], "dockerEnvironment");
    assert_eq!(data["resource"], "compose");
    // Another project of the profile, named by the action.
    let (message, data) = agent.run("repository", json!({"projectId": "p1"})).unwrap();
    assert_eq!(message, "CMR repository: /src/cmr");
    assert_eq!(data["projectKey"], "CMR");
    assert_eq!(agent.active(), Some(0), "nothing switched");
}

#[test]
fn missing_resources_are_reported() {
    let mut agent = agent(shop());
    assert_eq!(
        agent
            .run("documentation", json!({"projectId": "p1"}))
            .unwrap_err()
            .0,
        "resource-role-missing"
    );
    assert_eq!(
        agent
            .run("resolve-resource", json!({"resource": "  "}))
            .unwrap_err(),
        (
            codes::INVALID_PARAMETERS.to_owned(),
            "no resource configured".to_owned()
        )
    );
    assert_eq!(
        agent
            .run("repository", json!({"projectId": "p7"}))
            .unwrap_err()
            .0,
        codes::NOT_IN_PROFILE
    );
    let mut agent = self::agent(Profile {
        active: None,
        ..shop()
    });
    assert_eq!(
        agent.run("repository", json!({})).unwrap_err().0,
        codes::NO_ACTIVE_PROJECT
    );
}

#[test]
fn messages_follow_the_apps_language() {
    let mut host = MockHost::localized("pl", &[("messages.current", "{{key}}: {{name}}")]);
    // `allow_all` answers no project: the current one is missing.
    match host.invoke(&plugin(), "current", json!({})) {
        ActionOutcome::Failed { code, .. } => assert_eq!(code, codes::NO_ACTIVE_PROJECT),
        other => panic!("{other:?}"),
    }
    assert_eq!(
        fill(
            messages::RESOLVED.1,
            &[
                ("key", arg("A")),
                ("role", arg("docs")),
                ("value", arg("x"))
            ]
        ),
        "A docs: x"
    );
}

// ------------------------------------------------------------- opening
//
// The owner's scenario, as a fixture only: PLG has CMS, SCRIPTS and WWW,
// FRG has SCRIPTS and WWW, Shared has CMS. The same key is another
// repository (another id, folder and IDE) in each project. The SDK's
// `MockHost` is the agent for the typed operations; `repository.open` goes
// through the raw host call (`open::test_host`), answered as the agent
// does: by key within the named project only, or by id.

/// `(project id, key, repository id, name, IDE kind)`.
const REPOSITORIES: [(&str, &str, &str, &str, &str); 6] = [
    (
        "p0",
        "cms",
        "00000000-0000-4000-8000-000000000001",
        "CMS",
        "phpstorm",
    ),
    (
        "p0",
        "scripts",
        "00000000-0000-4000-8000-000000000002",
        "SCRIPTS",
        "phpstorm",
    ),
    (
        "p0",
        "www",
        "00000000-0000-4000-8000-000000000003",
        "WWW",
        "phpstorm",
    ),
    (
        "p1",
        "scripts",
        "00000000-0000-4000-8000-000000000004",
        "SCRIPTS",
        "vscode",
    ),
    (
        "p1",
        "www",
        "00000000-0000-4000-8000-000000000005",
        "WWW",
        "vscode",
    ),
    (
        "p2",
        "cms",
        "00000000-0000-4000-8000-000000000006",
        "CMS",
        "system",
    ),
];

fn workspaces() -> Profile {
    Profile {
        projects: vec![("PLG", "PLG"), ("FRG", "FRG"), ("SHARED", "Shared")],
        active: Some(0),
        roles: BTreeMap::new(),
        ..shop()
    }
}

/// The agent's `repository.open` for [`workspaces`]: the repository of
/// `projectId` by key, or any by id, opened in its IDE.
fn open_host() {
    open::test_host::set(|request| {
        assert_eq!(request["op"], open::OP);
        let args = &request["args"];
        let project = args["projectId"]
            .as_str()
            .expect("the plugin names the project");
        let (projects, keys, names) = (
            ["p0", "p1", "p2"],
            ["PLG", "FRG", "SHARED"],
            ["PLG", "FRG", "Shared"],
        );
        let Some(index) = projects.iter().position(|p| *p == project) else {
            return Some(json!({"error": {"code": "failed",
                "message": "project-not-in-profile: the project does not belong to the active profile"}}));
        };
        let found = REPOSITORIES.iter().find(|(p, key, id, _, _)| {
            match (args["repository"].as_str(), args["repositoryId"].as_str()) {
                (Some(k), None) => *p == project && *key == k,
                (None, Some(i)) => *p == project && *id == i,
                _ => panic!("exactly one of repository and repositoryId: {args}"),
            }
        });
        Some(match found {
            Some((_, key, id, name, ide)) => json!({"ok": {
                "projectId": project, "projectKey": keys[index],
                "projectName": names[index], "repositoryId": id, "repositoryKey": key,
                "repositoryName": name, "ide": ide, "futureField": 1}}),
            None => json!({"error": {"code": "failed",
                "message": "repository-not-in-project: the project has no such repository"}}),
        })
    });
}

fn sent() -> Vec<Value> {
    open::test_host::sent()
}

fn open_args(project: &str, repository: (&str, &str)) -> Value {
    json!({"op": "repository.open", "args": {"projectId": project, repository.0: repository.1}})
}

#[test]
fn open_repository_opens_the_key_of_the_active_project() {
    let mut agent = agent(workspaces());
    open_host();
    let (message, data) = agent
        .run("open-repository", json!({"repository": "www"}))
        .unwrap();
    assert_eq!(sent(), [open_args("p0", ("repository", "www"))]);
    assert_eq!(message, "PLG: opened WWW");
    assert_eq!(data["projectId"], "p0");
    assert_eq!(data["projectKey"], "PLG");
    assert_eq!(data["projectName"], "PLG");
    assert_eq!(data["repositoryId"], REPOSITORIES[2].2);
    assert_eq!(data["repositoryKey"], "www");
    assert_eq!(data["repositoryName"], "WWW");
    assert_eq!(data["ide"], "phpstorm");
    // The project switched by a key: the same key is FRG's repository.
    assert_eq!(key_of(&agent.run("cycle", json!({}))), "FRG");
    open_host();
    let (message, data) = agent
        .run("open-repository", json!({"repository": " WWW "}))
        .unwrap();
    assert_eq!(
        sent(),
        [open_args("p1", ("repository", "www"))],
        "keys are lowercase"
    );
    assert_eq!(message, "FRG: opened WWW");
    assert_eq!(data["repositoryId"], REPOSITORIES[4].2);
    assert_eq!(data["ide"], "vscode");
    assert_eq!(agent.switches(), ["p1"], "opening switches nothing");
}

#[test]
fn a_key_the_active_project_lacks_is_not_in_the_project() {
    let mut agent = agent(Profile {
        active: Some(2),
        ..workspaces()
    });
    open_host();
    // Never another project's repository of that key.
    assert_eq!(
        agent
            .run("open-repository", json!({"repository": "WWW"}))
            .unwrap_err(),
        (
            codes::REPOSITORY_NOT_IN_PROJECT.to_owned(),
            "WWW is not configured for Shared".to_owned()
        )
    );
    assert_eq!(sent(), [open_args("p2", ("repository", "www"))]);
    let (_, data) = agent
        .run("open-repository", json!({"repository": "cms"}))
        .unwrap();
    assert_eq!(data["ide"], "system");
    assert_eq!(data["repositoryId"], REPOSITORIES[5].2);
    // In Polish.
    let mut agent = self::agent(Profile {
        active: Some(2),
        polish: true,
        ..workspaces()
    });
    open_host();
    assert_eq!(
        agent
            .run("open-repository", json!({"repository": "WWW"}))
            .unwrap_err(),
        (
            codes::REPOSITORY_NOT_IN_PROJECT.to_owned(),
            "WWW nie jest skonfigurowane w projekcie Shared".to_owned()
        )
    );
    let (message, _) = agent
        .run("open-repository", json!({"repository": "cms"}))
        .unwrap();
    assert_eq!(message, "SHARED: otwarto CMS");
}

#[test]
fn a_named_project_overrides_the_active_one() {
    let mut agent = agent(workspaces());
    open_host();
    let (_, data) = agent
        .run(
            "open-repository",
            json!({"repository": "www", "projectId": "p1"}),
        )
        .unwrap();
    assert_eq!(sent(), [open_args("p1", ("repository", "www"))]);
    assert_eq!(data["projectKey"], "FRG");
    assert_eq!(data["ide"], "vscode");
    assert_eq!(agent.active(), Some(0), "nothing switched");
    // A project of another profile never reaches the host.
    open_host();
    assert_eq!(
        agent
            .run(
                "open-repository",
                json!({"repository": "www", "projectId": "p9"})
            )
            .unwrap_err(),
        (
            codes::NOT_IN_PROFILE.to_owned(),
            "the project does not belong to the active profile".to_owned()
        )
    );
    // Nor does a run without an active project.
    let mut agent = self::agent(Profile {
        active: None,
        ..workspaces()
    });
    assert_eq!(
        agent
            .run("open-repository", json!({"repository": "www"}))
            .unwrap_err(),
        (
            codes::NO_ACTIVE_PROJECT.to_owned(),
            "no project is active".to_owned()
        )
    );
    assert_eq!(sent(), Vec::<Value>::new());
}

#[test]
fn a_repository_id_names_the_repository_instead_of_its_key() {
    let mut agent = agent(Profile {
        active: Some(1),
        ..workspaces()
    });
    open_host();
    let id = REPOSITORIES[3].2;
    let (_, data) = agent
        .run(
            "open-repository",
            json!({"repositoryId": id.to_uppercase()}),
        )
        .unwrap();
    assert_eq!(sent(), [open_args("p1", ("repositoryId", id))]);
    assert_eq!(data["repositoryKey"], "scripts");
    // PLG's id within FRG: not FRG's repository.
    assert_eq!(
        agent
            .run(
                "open-repository",
                json!({"repositoryId": REPOSITORIES[0].2})
            )
            .unwrap_err()
            .0,
        codes::REPOSITORY_NOT_IN_PROJECT
    );
}

#[test]
fn the_repository_parameters_are_checked_before_the_host() {
    let mut agent = agent(workspaces());
    open_host();
    for (params, message) in [
        (json!({}), "name one repository: its key or its id"),
        (
            json!({"repository": "  "}),
            "name one repository: its key or its id",
        ),
        (
            json!({"repository": "www", "repositoryId": REPOSITORIES[2].2}),
            "name one repository: its key or its id",
        ),
        (
            json!({"repository": "w w"}),
            "w w is not a repository key or id",
        ),
        (
            json!({"repository": "1www"}),
            "1www is not a repository key or id",
        ),
        (
            json!({"repository": "www/../cms"}),
            "www/../cms is not a repository key or id",
        ),
        (
            json!({"repositoryId": "not-an-id"}),
            "not-an-id is not a repository key or id",
        ),
        (
            json!({"repositoryId": "00000000-0000-4000-8000-00000000000g"}),
            "00000000-0000-4000-8000-00000000000g is not a repository key or id",
        ),
    ] {
        assert_eq!(
            agent.run("open-repository", params.clone()).unwrap_err(),
            (codes::INVALID_PARAMETERS.to_owned(), message.to_owned()),
            "{params}"
        );
    }
    assert_eq!(sent(), Vec::<Value>::new());
    assert!(
        is_repository_key("a_1") && !is_repository_key("A") && !is_repository_key(&"a".repeat(33))
    );
}

#[test]
fn every_refusal_of_the_host_has_its_code_and_message() {
    let cases: [(&str, &str, &str, &str); 14] = [
        (
            "failed",
            "repository-not-in-project: no such repository",
            codes::REPOSITORY_NOT_IN_PROJECT,
            "www is not configured for PLG",
        ),
        (
            "failed",
            "repository-unbound: no binding",
            codes::REPOSITORY_UNBOUND,
            "www has no folder on this computer",
        ),
        (
            "failed",
            "not-found: /x",
            codes::NOT_FOUND,
            "the folder of www is missing",
        ),
        (
            "failed",
            "invalid-path: ..",
            codes::INVALID_PATH,
            "the folder or working directory of www is not valid",
        ),
        (
            "failed",
            "ide-not-found: PhpStorm",
            codes::IDE_NOT_FOUND,
            "the IDE of www is not installed",
        ),
        (
            "unavailable",
            "no-active-project: no project is active",
            codes::NO_ACTIVE_PROJECT,
            "no project is active",
        ),
        (
            "failed",
            "project-not-in-profile: elsewhere",
            codes::NOT_IN_PROFILE,
            "the project does not belong to the active profile",
        ),
        (
            "not-permitted",
            "not-permitted: the user has not allowed opening",
            codes::NOT_PERMITTED,
            "the user has not allowed opening",
        ),
        // The broker's refusals carry no reason code.
        (
            "not-permitted",
            "privileged operations need a run the user started",
            codes::NOT_PERMITTED,
            "privileged operations need a run the user started",
        ),
        (
            "throttled",
            "1 per second",
            codes::THROTTLED,
            "1 per second",
        ),
        (
            "bad-request",
            "the request's repository is invalid",
            codes::INVALID_PARAMETERS,
            "the request's repository is invalid",
        ),
        (
            "unsupported-op",
            "unknown op",
            codes::UNSUPPORTED,
            "this DeckPilot cannot open repositories",
        ),
        (
            "unavailable",
            "the agent is stopping",
            codes::UNAVAILABLE,
            "the agent is stopping",
        ),
        (
            "failed",
            "something else",
            codes::PLUGIN_ERROR,
            "something else",
        ),
    ];
    for (abi, host, code, message) in cases {
        let mut agent = agent(workspaces());
        open::test_host::set(move |_| Some(json!({"error": {"code": abi, "message": host}})));
        assert_eq!(
            agent
                .run("open-repository", json!({"repository": "www"}))
                .unwrap_err(),
            (code.to_owned(), message.to_owned()),
            "{abi}: {host}"
        );
    }
    // Every code the agent names is mapped above.
    for code in open::codes::ALL {
        assert!(
            cases.iter().any(|(_, host, _, _)| host.starts_with(code)),
            "{code}"
        );
    }
    // An answer for another project than the one asked for.
    let mut agent = self::agent(workspaces());
    open::test_host::set(|_| {
        Some(
            json!({"ok": {"projectId": "p1", "projectKey": "FRG", "projectName": "FRG",
                           "repositoryId": REPOSITORIES[4].2, "repositoryKey": "www",
                           "repositoryName": "WWW", "ide": "vscode"}}),
        )
    });
    assert_eq!(
        agent
            .run("open-repository", json!({"repository": "www"}))
            .unwrap_err()
            .0,
        codes::INVALID_RESULT
    );
    // An IDE kind of a newer agent: opened, reported as `other`.
    let mut agent = self::agent(workspaces());
    open::test_host::set(|_| {
        Some(
            json!({"ok": {"projectId": "p0", "projectKey": "PLG", "projectName": "PLG",
                           "repositoryId": REPOSITORIES[2].2, "repositoryKey": "www",
                           "repositoryName": "WWW", "ide": "zed"}}),
        )
    });
    let (_, data) = agent
        .run("open-repository", json!({"repository": "www"}))
        .unwrap();
    assert_eq!(data["ide"], "other");
    // No host, and replies the plugin cannot read.
    let mut agent = self::agent(workspaces());
    open::test_host::set(|_| None);
    assert_eq!(
        agent
            .run("open-repository", json!({"repository": "www"}))
            .unwrap_err()
            .0,
        codes::UNAVAILABLE
    );
    for reply in [
        json!({"ok": null}),
        json!({"ok": {"projectId": "p0"}}),
        json!({"ok": {"projectId": "p0", "projectKey": "PLG", "projectName": "PLG",
                      "repositoryId": "x", "repositoryKey": "www", "repositoryName": "WWW"}}),
        json!({"neither": 1}),
    ] {
        open::test_host::set(move |_| Some(reply.clone()));
        assert_eq!(
            agent
                .run("open-repository", json!({"repository": "www"}))
                .unwrap_err()
                .0,
            codes::INVALID_RESULT
        );
    }
}
