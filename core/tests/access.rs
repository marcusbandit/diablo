use diablo_core::access::{ensure_token, read_token, Access};
use diablo_core::serve::router;
use diablo_core::sessions::Store;
use reqwest::{Client, Method, StatusCode};
use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use tempfile::{tempdir, TempDir};

const TOKEN: &str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

struct Running {
    port: u16,
    client: Client,
    _dir: TempDir,
}

impl Running {
    async fn start() -> Self {
        let dir = tempdir().unwrap();
        let listener = tokio::net::TcpListener::bind(("127.0.0.1", 0)).await.unwrap();
        let port = listener.local_addr().unwrap().port();
        let store = Store::with_dir(dir.path().join("sessions"));
        let app = router(store, dir.path().to_path_buf(), Access::new(port, TOKEN.to_string()));
        tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
        let client = Client::builder().no_proxy().build().unwrap();
        Running { port, client, _dir: dir }
    }

    async fn ask(&self, method: Method, path: &str, headers: &[(&str, &str)]) -> StatusCode {
        let mut request = self.client.request(method, format!("http://127.0.0.1:{}{path}", self.port));
        for (name, value) in headers {
            request = request.header(*name, *value);
        }
        request.send().await.unwrap().status()
    }
}

fn mode(path: &Path) -> u32 {
    std::fs::metadata(path).unwrap().permissions().mode() & 0o777
}

fn set_mode(path: &Path, mode: u32) {
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(mode)).unwrap();
}

#[test]
fn the_token_is_kept_in_a_private_file() {
    let dir = tempdir().unwrap();
    let path = dir.path().join("state").join("core").join("token");
    let token = ensure_token(&path).unwrap();
    assert_eq!(token.len(), 64);
    assert_eq!(mode(&path), 0o600);
    assert_eq!(mode(path.parent().unwrap()), 0o700);
    assert_eq!(read_token(&path).unwrap(), token);
    assert_eq!(std::fs::read_dir(path.parent().unwrap()).unwrap().count(), 2);
}

#[test]
fn the_token_stays_the_same_between_starts() {
    let dir = tempdir().unwrap();
    let path = dir.path().join("core").join("token");
    let token = ensure_token(&path).unwrap();
    assert_eq!(ensure_token(&path).unwrap(), token);
    let other = dir.path().join("other").join("token");
    assert_ne!(ensure_token(&other).unwrap(), token);
}

fn share_one_token(path: &Path) {
    let starts: Vec<_> = (0..8)
        .map(|_| {
            let path = path.to_path_buf();
            std::thread::spawn(move || ensure_token(&path).unwrap())
        })
        .collect();
    let tokens: Vec<String> = starts.into_iter().map(|start| start.join().unwrap()).collect();
    assert!(tokens.iter().all(|token| *token == tokens[0]));
    assert_eq!(read_token(path).unwrap(), tokens[0]);
}

#[test]
fn cores_starting_together_share_one_token() {
    let dir = tempdir().unwrap();
    let path = dir.path().join("core").join("token");
    share_one_token(&path);
    for _ in 0..20 {
        std::fs::write(&path, "not whole").unwrap();
        share_one_token(&path);
    }
}

#[test]
fn a_file_that_is_not_private_or_not_whole_is_made_again() {
    let dir = tempdir().unwrap();
    let path = dir.path().join("core").join("token");
    let first = ensure_token(&path).unwrap();
    set_mode(&path, 0o644);
    set_mode(path.parent().unwrap(), 0o755);
    assert!(read_token(&path).is_none());
    let second = ensure_token(&path).unwrap();
    assert_ne!(second, first);
    assert_eq!(mode(&path), 0o600);
    assert_eq!(mode(path.parent().unwrap()), 0o700);
    std::fs::write(&path, "").unwrap();
    assert!(read_token(&path).is_none());
    assert_eq!(ensure_token(&path).unwrap().len(), 64);
}

#[tokio::test]
async fn the_right_token_is_answered() {
    let core = Running::start().await;
    let bearer = format!("Bearer {TOKEN}");
    let local = format!("localhost:{}", core.port);
    let origin = format!("http://127.0.0.1:{}", core.port);
    let auth = ("authorization", bearer.as_str());
    assert_eq!(core.ask(Method::GET, "/sessions", &[auth]).await, StatusCode::OK);
    assert_eq!(core.ask(Method::GET, "/sessions", &[auth, ("host", &local)]).await, StatusCode::OK);
    assert_eq!(core.ask(Method::GET, "/sessions", &[auth, ("origin", &origin)]).await, StatusCode::OK);
}

#[tokio::test]
async fn every_route_asks_for_the_token() {
    let core = Running::start().await;
    let routes = [
        (Method::GET, "/sessions"),
        (Method::POST, "/sessions"),
        (Method::GET, "/sessions/a"),
        (Method::POST, "/sessions/a/turn"),
        (Method::POST, "/sessions/a/turn/stream"),
        (Method::POST, "/sessions/a/cancel"),
        (Method::POST, "/sessions/a/interject"),
        (Method::GET, "/nothing-here"),
    ];
    let wrong = format!("Bearer {}", TOKEN.replace('0', "1"));
    let short = format!("Bearer {}", &TOKEN[..10]);
    for (method, path) in routes {
        assert_eq!(core.ask(method.clone(), path, &[]).await, StatusCode::UNAUTHORIZED, "{path}");
        for value in [wrong.as_str(), short.as_str(), "Bearer ", TOKEN] {
            let found = core.ask(method.clone(), path, &[("authorization", value)]).await;
            assert_eq!(found, StatusCode::UNAUTHORIZED, "{path}");
        }
    }
}

#[tokio::test]
async fn only_the_local_host_and_origin_are_served() {
    let core = Running::start().await;
    let bearer = format!("Bearer {TOKEN}");
    let auth = ("authorization", bearer.as_str());
    let named = format!("example.com:{}", core.port);
    let prefixed = format!("localhost:{}.example.com", core.port);
    for path in ["/sessions", "/health", "/nothing-here"] {
        for host in [named.as_str(), prefixed.as_str(), "127.0.0.1", "localhost:1"] {
            let found = core.ask(Method::GET, path, &[auth, ("host", host)]).await;
            assert_eq!(found, StatusCode::FORBIDDEN, "{path} {host}");
        }
        for origin in ["https://example.com", "null", "http://localhost:1"] {
            let found = core.ask(Method::GET, path, &[auth, ("origin", origin)]).await;
            assert_eq!(found, StatusCode::FORBIDDEN, "{path} {origin}");
        }
    }
}

#[tokio::test]
async fn health_answers_without_a_token() {
    let core = Running::start().await;
    assert_eq!(core.ask(Method::GET, "/health", &[]).await, StatusCode::OK);
}
