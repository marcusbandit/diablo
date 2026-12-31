use crate::sessions;
use anyhow::{anyhow, bail, Context, Result};
use axum::extract::{Request, State};
use axum::http::header::{HeaderName, AUTHORIZATION, HOST, ORIGIN};
use axum::http::{HeaderMap, StatusCode};
use axum::middleware::Next;
use axum::response::{IntoResponse, Response};
use std::io::Write;
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use subtle::ConstantTimeEq;

pub const PORT: u16 = 8766;
pub const HEALTH: &str = "/health";
const TOKEN_LENGTH: usize = 64;

pub fn token_path() -> PathBuf {
    sessions::state_dir().join("core").join("token")
}

pub fn read_token(path: &Path) -> Option<String> {
    let found = std::fs::symlink_metadata(path).ok()?;
    if !found.is_file() || found.permissions().mode() & 0o077 != 0 {
        return None;
    }
    let token = std::fs::read_to_string(path).ok()?.trim().to_string();
    let whole = token.len() == TOKEN_LENGTH && token.bytes().all(|byte| byte.is_ascii_hexdigit());
    whole.then_some(token)
}

pub fn ensure_token(path: &Path) -> Result<String> {
    let dir = path.parent().ok_or_else(|| anyhow!("the token file has no directory"))?;
    private_dir(dir)?;
    let lock = private_file(std::fs::OpenOptions::new().write(true).create(true), &dir.join(".lock"))?;
    lock.lock()?;
    if let Some(token) = read_token(path) {
        return Ok(token);
    }
    let staged = dir.join(format!(".token.{}", uuid::Uuid::new_v4().simple()));
    let placed = place_token(&staged, path);
    if placed.is_err() {
        let _ = std::fs::remove_file(&staged);
    }
    placed.with_context(|| format!("could not write {}", path.display()))?;
    read_token(path).ok_or_else(|| anyhow!("could not read {}", path.display()))
}

fn private_file(options: &mut std::fs::OpenOptions, path: &Path) -> std::io::Result<std::fs::File> {
    options.mode(0o600).open(path)
}

fn place_token(staged: &Path, path: &Path) -> std::io::Result<()> {
    let token = format!("{}{}", uuid::Uuid::new_v4().simple(), uuid::Uuid::new_v4().simple());
    let mut file = private_file(std::fs::OpenOptions::new().write(true).create_new(true), staged)?;
    writeln!(file, "{token}")?;
    file.sync_all()?;
    std::fs::rename(staged, path)
}

fn private_dir(dir: &Path) -> Result<()> {
    if let Some(parent) = dir.parent() {
        std::fs::create_dir_all(parent)?;
    }
    match std::fs::DirBuilder::new().mode(0o700).create(dir) {
        Err(error) if error.kind() != std::io::ErrorKind::AlreadyExists => {
            return Err(error).with_context(|| format!("could not make {}", dir.display()));
        }
        _ => {}
    }
    let found = std::fs::symlink_metadata(dir)?;
    if !found.is_dir() {
        bail!("{} is not a directory", dir.display());
    }
    if found.permissions().mode() & 0o777 != 0o700 {
        std::fs::set_permissions(dir, std::fs::Permissions::from_mode(0o700))?;
    }
    Ok(())
}

pub struct Access {
    hosts: [String; 2],
    origins: [String; 2],
    token: String,
}

impl Access {
    pub fn new(port: u16, token: String) -> Self {
        let hosts = [format!("127.0.0.1:{port}"), format!("localhost:{port}")];
        let origins = hosts.clone().map(|host| format!("http://{host}"));
        Access { hosts, origins, token }
    }

    fn local(&self, headers: &HeaderMap) -> bool {
        headers.get_all(HOST).iter().count() == 1
            && every(headers, HOST, &self.hosts)
            && every(headers, ORIGIN, &self.origins)
    }

    fn known(&self, headers: &HeaderMap) -> bool {
        headers
            .get(AUTHORIZATION)
            .and_then(|value| value.as_bytes().strip_prefix(b"Bearer "))
            .is_some_and(|token| token.ct_eq(self.token.as_bytes()).into())
    }
}

fn every(headers: &HeaderMap, name: HeaderName, allowed: &[String]) -> bool {
    headers.get_all(name).iter().all(|value| {
        value
            .to_str()
            .is_ok_and(|value| allowed.iter().any(|one| one.eq_ignore_ascii_case(value)))
    })
}

pub async fn check(State(access): State<Arc<Access>>, request: Request, next: Next) -> Response {
    if !access.local(request.headers()) {
        return (StatusCode::FORBIDDEN, "only this box's own address is served").into_response();
    }
    if request.uri().path() != HEALTH && !access.known(request.headers()) {
        return (StatusCode::UNAUTHORIZED, "the token is missing or wrong").into_response();
    }
    next.run(request).await
}
