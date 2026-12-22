use crate::config::LocalConfig;
use anyhow::{Context, Result};
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};

/// What the hub hands a box while it answers, so Diablo stays himself when it
/// does not (hub/offline.py, docs/local-brain.md).
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct Snapshot {
    #[serde(default)]
    pub version: u32,
    #[serde(default)]
    pub made: f64,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub facts: u64,
    /// The whole of him for a chat while the hub is away.
    #[serde(default)]
    pub prompt: String,
    /// Who he is and what he knows of his owner, without the fleet's conversation.
    #[serde(default)]
    pub local: String,
}

pub fn path() -> PathBuf {
    if let Ok(chosen) = std::env::var("DIABLO_OFFLINE_SNAPSHOT") {
        if !chosen.is_empty() {
            return PathBuf::from(chosen);
        }
    }
    dirs::data_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join("diablo/offline.json")
}

pub fn read(path: &Path) -> Option<Snapshot> {
    let text = std::fs::read_to_string(path).ok()?;
    let found: Snapshot = serde_json::from_str(&text).ok()?;
    (!found.prompt.trim().is_empty()).then_some(found)
}

pub fn load() -> Option<Snapshot> {
    read(&path())
}

pub fn write(path: &Path, body: &str) -> Result<Snapshot> {
    let found: Snapshot = serde_json::from_str(body).context("the hub sent a snapshot that is not json")?;
    if found.prompt.trim().is_empty() {
        anyhow::bail!("the hub sent an empty snapshot");
    }
    let dir = path.parent().unwrap_or_else(|| Path::new("."));
    std::fs::create_dir_all(dir)?;
    let tmp = dir.join(format!(".offline.json.{}.tmp", std::process::id()));
    {
        use std::io::Write;
        use std::os::unix::fs::OpenOptionsExt;
        let mut file = std::fs::OpenOptions::new()
            .write(true)
            .create(true)
            .truncate(true)
            .mode(0o600)
            .open(&tmp)?;
        file.write_all(body.as_bytes())?;
        file.sync_all()?;
    }
    std::fs::rename(&tmp, path)?;
    Ok(found)
}

fn host() -> String {
    std::fs::read_to_string("/etc/hostname")
        .map(|name| name.trim().to_string())
        .unwrap_or_default()
}

/// Fetch the snapshot from the hub and keep it on this box.
pub async fn sync(config: &LocalConfig) -> Result<Snapshot> {
    if config.hub_url.is_empty() {
        anyhow::bail!("no hub_url in config.toml");
    }
    let url = format!("{}/v1/offline", config.hub_url.trim_end_matches('/'));
    let response = reqwest::Client::builder()
        .connect_timeout(std::time::Duration::from_secs(5))
        .build()?
        .get(url)
        .query(&[("host", host())])
        .header("X-Diablo-Token", &config.hub_token)
        .timeout(std::time::Duration::from_secs(30))
        .send()
        .await?;
    let status = response.status();
    let body = response.text().await.unwrap_or_default();
    if !status.is_success() {
        anyhow::bail!("hub returned {}: {}", status, body.chars().take(200).collect::<String>());
    }
    write(&path(), &body)
}
