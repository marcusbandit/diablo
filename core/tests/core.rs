use diablo_core::sessions::{self, Record, Store};
use serde_json::json;
use tempfile::tempdir;

fn record_with(id: &str, cwd: &str, updated: &str) -> Record {
    Record {
        id: id.to_string(),
        title: "new session".to_string(),
        cwd: cwd.to_string(),
        created: updated.to_string(),
        updated: updated.to_string(),
        messages: vec![json!({"role": "user", "content": "hello"})],
    }
}

#[test]
fn list_is_sorted_newest_first() {
    let dir = tempdir().unwrap();
    let store = Store::with_dir(dir.path().to_path_buf());
    store.save(&record_with("a", "/one", "2026-01-01T00:00:00+00:00")).unwrap();
    store.save(&record_with("b", "/two", "2026-01-02T00:00:00+00:00")).unwrap();
    let ids: Vec<String> = store.list().into_iter().map(|r| r.id).collect();
    assert_eq!(ids, vec!["b", "a"]);
}

#[test]
fn last_for_matches_the_directory() {
    let dir = tempdir().unwrap();
    let store = Store::with_dir(dir.path().to_path_buf());
    store.save(&record_with("a", "/one", "2026-01-01T00:00:00+00:00")).unwrap();
    store.save(&record_with("b", "/two", "2026-01-02T00:00:00+00:00")).unwrap();
    assert_eq!(store.last_for("/one").unwrap().id, "a");
    assert!(store.last_for("/nowhere").is_none());
}

#[test]
fn broken_files_are_skipped() {
    let dir = tempdir().unwrap();
    std::fs::write(dir.path().join("junk.json"), "{not json").unwrap();
    let store = Store::with_dir(dir.path().to_path_buf());
    assert!(store.list().is_empty());
}

#[test]
fn settle_title_takes_the_first_user_line() {
    let mut record = sessions::new_record(std::path::Path::new("/tmp/one"), "system");
    record.messages.push(json!({"role": "user", "content": "fix the   failing tests\nand run them"}));
    sessions::settle_title(&mut record);
    assert_eq!(record.title, "fix the failing tests and run them");
}

#[test]
fn settle_title_keeps_a_chosen_title() {
    let mut record = sessions::new_record(std::path::Path::new("/tmp/one"), "system");
    record.title = "the ledger work".to_string();
    sessions::settle_title(&mut record);
    assert_eq!(record.title, "the ledger work");
}

#[test]
fn timeago_buckets() {
    let now = chrono::Local::now().to_rfc3339();
    assert_eq!(sessions::timeago(&now), "now");
    let minutes = (chrono::Local::now() - chrono::Duration::minutes(5)).to_rfc3339();
    assert_eq!(sessions::timeago(&minutes), "5m");
    let hours = (chrono::Local::now() - chrono::Duration::hours(3)).to_rfc3339();
    assert_eq!(sessions::timeago(&hours), "3h");
    let days = (chrono::Local::now() - chrono::Duration::days(2)).to_rfc3339();
    assert_eq!(sessions::timeago(&days), "2d");
}

#[test]
fn brain_resolution_mirrors_the_python_rules() {
    use diablo_core::brains::{resolve, Brain};
    use std::collections::HashMap;

    let mut settings = HashMap::new();
    settings.insert("llm_base_url".to_string(), "http://default.test/v1/".to_string());
    settings.insert("llm_api_key".to_string(), "default-key".to_string());
    settings.insert("llm_model".to_string(), "default-model".to_string());
    settings.insert("rank.baron".to_string(), "fireworks|fw-model".to_string());
    settings.insert("provider.fireworks.base_url".to_string(), "http://fireworks.test/v1".to_string());
    settings.insert("provider.fireworks.api_key".to_string(), "fw-key".to_string());

    assert_eq!(
        resolve(&settings, "baron").unwrap(),
        Brain { base: "http://fireworks.test/v1".into(), key: "fw-key".into(), model: "fw-model".into(), local: false, reasoning: "low".into() }
    );
    assert_eq!(
        resolve(&settings, "fireworks|any-model").unwrap(),
        Brain { base: "http://fireworks.test/v1".into(), key: "fw-key".into(), model: "any-model".into(), local: false, reasoning: "low".into() }
    );
    assert_eq!(
        resolve(&settings, "plain-model").unwrap(),
        Brain { base: "http://default.test/v1".into(), key: "default-key".into(), model: "plain-model".into(), local: false, reasoning: "low".into() }
    );
    assert_eq!(
        resolve(&settings, "").unwrap(),
        Brain { base: "http://default.test/v1".into(), key: "default-key".into(), model: "default-model".into(), local: false, reasoning: "low".into() }
    );
    assert!(resolve(&settings, "ghost|any-model").is_err());
    assert!(resolve(&HashMap::new(), "plain-model").is_err());
}

#[test]
fn tool_loop_refuses_destructive_commands() {
    let runtime = tokio::runtime::Runtime::new().unwrap();
    let (refusal, unknown) = runtime.block_on(async {
        let refusal = diablo_core::tools::run(
            "run_shell", &json!({"command": "sudo rm -rf /"}), std::path::Path::new("/"),
        ).await;
        let unknown = diablo_core::tools::run("conjure", &json!({}), std::path::Path::new("/")).await;
        (refusal, unknown)
    });
    assert_eq!(refusal, "refused: destructive command");
    assert_eq!(unknown, "unknown tool: conjure");
}

#[test]
fn write_read_edit_roundtrip() {
    let dir = tempdir().unwrap();
    let target = dir.path().join("note.txt");
    let runtime = tokio::runtime::Runtime::new().unwrap();
    let cwd = dir.path();
    let out = runtime.block_on(async {
        let written = diablo_core::tools::run("write_file", &json!({"path": "note.txt", "content": "hello demon"}), cwd).await;
        let read = diablo_core::tools::run("read_file", &json!({"path": "note.txt"}), cwd).await;
        let edited = diablo_core::tools::run("edit_file", &json!({"path": "note.txt", "old": "hello", "new": "goodbye"}), cwd).await;
        let missed = diablo_core::tools::run("edit_file", &json!({"path": "note.txt", "old": "missing", "new": "x"}), cwd).await;
        let shown = diablo_core::tools::run("read_file", &json!({"path": "note.txt"}), cwd).await;
        (written, read, edited, missed, shown)
    });
    assert!(out.0.starts_with("wrote "));
    assert!(out.1.contains("hello demon"));
    assert_eq!(out.2, "edited");
    assert!(out.3.contains("not in the file"));
    assert!(out.4.contains("goodbye demon"));
    assert!(target.exists());
}

#[test]
fn relative_paths_resolve_against_the_session_cwd() {
    let dir = tempdir().unwrap();
    let runtime = tokio::runtime::Runtime::new().unwrap();
    let out = runtime.block_on(diablo_core::tools::run(
        "write_file",
        &json!({"path": "nested/thing.txt", "content": "in place"}),
        dir.path(),
    ));
    assert!(out.starts_with("wrote "));
    assert!(dir.path().join("nested/thing.txt").exists());
}

#[test]
fn local_brain_is_read_from_config_toml() {
    use diablo_core::config;

    let none = config::parse("hub_url = \"http://hub.test:8755\"\nhub_token = \"t\"\n").unwrap();
    assert!(none.local.is_none());

    let local = config::parse("[local]\nmodel = \"diablo-local\"\n").unwrap();
    let brain = local.local.expect("a [local] table");
    assert_eq!(brain.base_url, "http://127.0.0.1:11434/v1");
    assert_eq!(brain.mode, "always");
    assert_eq!(local.hub_url, "");

    let offline = config::parse(
        "hub_url = \"http://hub.test:8755\"\nhub_token = \"t\"\n[local]\nmodel = \"m\"\nmode = \"offline\"\nbase_url = \"http://127.0.0.1:8080/v1\"\nreasoning = \"medium\"\n",
    )
    .unwrap();
    let brain = offline.local.unwrap();
    assert_eq!(brain.mode, "offline");
    assert_eq!(brain.base_url, "http://127.0.0.1:8080/v1");
}

#[test]
fn local_brain_resolves_without_the_hub() {
    use diablo_core::brains::resolve;
    use diablo_core::config;

    let local = config::parse("[local]\nmodel = \"diablo-local\"\nreasoning = \"medium\"\n").unwrap();
    let runtime = tokio::runtime::Runtime::new().unwrap();
    // mode "always" never asks the hub, so this needs no network at all
    let settings = runtime.block_on(config::settings(&local)).unwrap();
    let brain = resolve(&settings, "").unwrap();
    assert!(brain.local);
    assert_eq!(brain.model, "diablo-local");
    assert_eq!(brain.base, "http://127.0.0.1:11434/v1");
    assert_eq!(brain.reasoning, "medium");
    // ranks fall through to the one local model
    assert_eq!(resolve(&settings, "baron").unwrap().model, "diablo-local");
}

#[test]
fn offline_mode_falls_back_when_the_hub_is_gone() {
    use diablo_core::config;

    // a port that was free a moment ago: nothing listens, so the hub "is down"
    let port = std::net::TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap().port();
    let cfg = config::parse(&format!(
        "hub_url = \"http://127.0.0.1:{port}\"\nhub_token = \"t\"\n[local]\nmodel = \"m\"\nmode = \"offline\"\n"
    ))
    .unwrap();
    let runtime = tokio::runtime::Runtime::new().unwrap();
    let settings = runtime.block_on(config::settings(&cfg)).unwrap();
    assert_eq!(settings.get("brain.local").map(String::as_str), Some("1"));
    assert_eq!(settings.get("llm_model").map(String::as_str), Some("m"));
}

#[test]
fn unknown_local_mode_is_refused() {
    use diablo_core::config;

    let cfg = config::parse("[local]\nmodel = \"m\"\nmode = \"ofline\"\n").unwrap();
    let runtime = tokio::runtime::Runtime::new().unwrap();
    assert!(runtime.block_on(config::settings(&cfg)).is_err());
}

#[test]
fn the_snapshot_is_kept_private_and_read_back() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("diablo/offline.json");
    let body = r#"{"version":1,"made":1.0,"name":"Diablo","facts":2,"prompt":"You are Diablo.","local":"You are Diablo, at home."}"#;
    diablo_core::offline::write(&path, body).unwrap();
    use std::os::unix::fs::PermissionsExt;
    assert_eq!(std::fs::metadata(&path).unwrap().permissions().mode() & 0o777, 0o600);
    let found = diablo_core::offline::read(&path).unwrap();
    assert_eq!((found.facts, found.local.as_str()), (2, "You are Diablo, at home."));
    assert!(diablo_core::offline::write(&path, r#"{"prompt":"  "}"#).is_err());
    assert!(diablo_core::offline::write(&path, "not json").is_err());
    assert_eq!(diablo_core::offline::read(&path).unwrap().prompt, "You are Diablo.");
}

#[test]
fn the_terminal_prompt_opens_with_who_he_is() {
    let dir = tempfile::tempdir().unwrap();
    let plain = diablo_core::turn::system_prompt_with(dir.path(), None);
    assert!(plain.starts_with("You are Diablo, the primordial demon butler"));
    let known = diablo_core::turn::system_prompt_with(dir.path(), Some("You are Diablo.\n\n# What you know about him\n- Alex Example likes tea".to_string()));
    assert!(known.starts_with("You are Diablo.\n\n# What you know about him"));
    assert!(known.contains("# This session\n\nYou are his hands-on agent in the terminal"));
    assert!(known.contains("nothing of it goes to the hub"));
    assert!(!known.contains("serving the person at this keyboard"));
}

#[test]
fn the_checkout_comes_from_the_setting_then_local_env_then_the_binary() {
    use diablo_core::tools::{local_env_value, repo_dir_from};
    let home = dirs::home_dir().unwrap();
    assert_eq!(repo_dir_from(Some("/srv/diablo".into()), Some("DIABLO_REPO_DIR=/other".into()), None), Some("/srv/diablo".into()));
    assert_eq!(repo_dir_from(None, Some("# DIABLO_REPO_DIR=/no\nexport DIABLO_REPO_DIR=\"~/src/diablo\"\n".into()), None), Some(home.join("src/diablo")));
    assert_eq!(repo_dir_from(Some(" ".into()), Some("DIABLO_REPO_DIR=$HOME/code/diablo".into()), None), Some(home.join("code/diablo")));
    let checkout = tempfile::tempdir().unwrap();
    for part in ["tui", "core"] {
        std::fs::create_dir_all(checkout.path().join(part)).unwrap();
        std::fs::write(checkout.path().join(part).join("Cargo.toml"), "").unwrap();
    }
    let exe = checkout.path().join("target/release/diablo-core");
    assert_eq!(repo_dir_from(None, Some("OTHER=1".into()), Some(exe)), Some(checkout.path().to_path_buf()));
    assert_eq!(repo_dir_from(None, None, Some("/usr/local/bin/diablo-core".into())), None);
    assert_eq!(local_env_value("A=1\nDIABLO_REPO_DIR='/x'\n", "DIABLO_REPO_DIR"), Some("/x".to_string()));
}

#[test]
fn trim_keeps_the_system_message_and_starts_on_a_user_line() {
    let mut session = vec![json!({"role": "system", "content": "who he is"})];
    for n in 0..60 {
        session.push(json!({"role": "user", "content": format!("task {n}")}));
        session.push(json!({"role": "assistant", "content": "", "tool_calls": [{"id": format!("c{n}")}]}));
        session.push(json!({"role": "tool", "tool_call_id": format!("c{n}"), "content": "ok"}));
    }
    diablo_core::turn::Runner::trim(&mut session);
    assert!(session.len() <= diablo_core::turn::HISTORY_KEEP);
    assert_eq!(session[0]["content"], "who he is");
    assert_eq!(session[1]["role"], "user");
    assert_eq!(session.last().unwrap()["role"], "tool");
}
