use axum::extract::Request;
use axum::http::{HeaderMap, StatusCode};
use axum::routing::{get, post};
use axum::{Json, Router};
use diablo_core::access::{ensure_token, Access};
use diablo_core::serve::router;
use diablo_core::sessions::{new_record, Store};
use diablo_tui::api::{Core, Probe};
use diablo_tui::listener::{only, ours, owners};
use serde_json::json;
use std::path::Path;
use std::sync::{Arc, Mutex};
use tempfile::tempdir;

async fn listen() -> (tokio::net::TcpListener, u16) {
    let listener = tokio::net::TcpListener::bind(("127.0.0.1", 0)).await.unwrap();
    let port = listener.local_addr().unwrap().port();
    (listener, port)
}

async fn start(dir: &Path, token: String) -> u16 {
    let (listener, port) = listen().await;
    let app = router(Store::with_dir(dir.join("sessions")), dir.to_path_buf(), Access::new(port, token));
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    port
}

#[tokio::test]
async fn the_terminal_reads_sessions_with_the_kept_token() {
    let dir = tempdir().unwrap();
    let path = dir.path().join("core").join("token");
    let record = new_record(Path::new("/one"), "system");
    Store::with_dir(dir.path().join("sessions")).save(&record).unwrap();
    let port = start(dir.path(), ensure_token(&path).unwrap()).await;
    let core = Core::at(port, path);
    assert_eq!(core.probe().await, Probe::Ready);
    core.wait_or_spawn().await.unwrap();
    assert_eq!(core.list_sessions().await.unwrap()[0].id, record.id);
    assert_eq!(core.load_session(&record.id).await.unwrap()["cwd"], "/one");
    core.interject(&record.id, "one more").await.unwrap();
    core.cancel(&record.id).await.unwrap();
}

#[tokio::test]
async fn every_call_carries_the_token() {
    let dir = tempdir().unwrap();
    let path = dir.path().join("core").join("token");
    let token = ensure_token(&path).unwrap();
    let seen: Arc<Mutex<Vec<String>>> = Arc::default();
    let note = |seen: &Arc<Mutex<Vec<String>>>| {
        let seen = seen.clone();
        move |headers: HeaderMap| async move {
            let value = headers.get("authorization").map(|value| value.to_str().unwrap().to_string());
            seen.lock().unwrap().push(value.unwrap_or_default());
            Json(json!({"id": "a", "sessions": []}))
        }
    };
    let app = Router::new()
        .route("/health", get(|| async { Json(json!({"ok": true})) }))
        .route("/sessions", get(note(&seen)).post(note(&seen)))
        .route("/sessions/{id}", get(note(&seen)))
        .route("/sessions/{id}/cancel", post(note(&seen)))
        .route("/sessions/{id}/interject", post(note(&seen)))
        .route("/sessions/{id}/turn/stream", post(note(&seen)));
    let (listener, port) = listen().await;
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    let core = Core::at(port, path);
    core.list_sessions().await.unwrap();
    core.load_session("a").await.unwrap();
    core.create_session(dir.path()).await.unwrap();
    core.cancel("a").await.unwrap();
    core.interject("a", "hello").await.unwrap();
    core.turn_stream("a", "hello", |_| {}).await.unwrap();
    assert_eq!(*seen.lock().unwrap(), vec![format!("Bearer {token}"); 6]);
}

#[tokio::test]
async fn another_token_ends_the_start_with_a_message() {
    let dir = tempdir().unwrap();
    let path = dir.path().join("core").join("token");
    ensure_token(&path).unwrap();
    let port = start(dir.path(), "another".to_string()).await;
    let core = Core::at(port, path);
    assert_eq!(core.probe().await, Probe::Refused);
    let error = core.wait_or_spawn().await.unwrap_err().to_string();
    assert!(error.contains("diablo-tui -R"), "{error}");
}

#[tokio::test]
async fn an_older_core_is_asked_for_its_health_only() {
    let dir = tempdir().unwrap();
    let path = dir.path().join("core").join("token");
    ensure_token(&path).unwrap();
    let seen: Arc<Mutex<Vec<(String, bool)>>> = Arc::default();
    let noted = seen.clone();
    let app = Router::new().fallback(move |request: Request| async move {
        let token = request.headers().contains_key("authorization");
        noted.lock().unwrap().push((request.uri().path().to_string(), token));
        StatusCode::NOT_FOUND
    });
    let (listener, port) = listen().await;
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    let core = Core::at(port, path);
    assert_eq!(core.probe().await, Probe::Older);
    let error = core.wait_or_spawn().await.unwrap_err().to_string();
    assert!(error.starts_with("an older core is running"), "{error}");
    assert!(core.list_sessions().await.is_err());
    assert!(core.create_session(dir.path()).await.is_err());
    assert!(core.turn_stream("a", "hello", |_| {}).await.is_err());
    assert_eq!(*seen.lock().unwrap(), vec![("/health".to_string(), false); 5]);
}

#[test]
fn the_listener_is_read_from_the_socket_table() {
    let local = format!("{:08X}", u32::from_ne_bytes([127, 0, 0, 1]));
    let line = |address: &str, state: &str, uid: u32| {
        format!("   0: {address}:223E 00000000:0000 {state} 00000000:00000000 00:00000000 00000000  {uid}        0 1 1\n")
    };
    let table = format!(
        "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n{}{}{}",
        line(&local, "0A", 1000),
        line(&local, "01", 7),
        line("00000000", "0A", 8),
    );
    assert_eq!(owners(&table, 8766), vec![1000]);
    assert!(owners(&table, 8767).is_empty());
    assert!(only(&[1000], 1000));
    assert!(!only(&[1000], 1001));
    assert!(!only(&[1000, 1001], 1000));
    assert!(!only(&[], 1000));
}

#[tokio::test]
async fn a_listener_of_this_user_is_ours() {
    let (_listener, port) = listen().await;
    assert!(ours(port));
}

#[tokio::test]
async fn a_closed_port_is_quiet() {
    let dir = tempdir().unwrap();
    let (listener, port) = listen().await;
    drop(listener);
    assert_eq!(Core::at(port, dir.path().join("token")).probe().await, Probe::Quiet);
}
