use anyhow::{Context, Result};
use serde::Deserialize;
use std::collections::HashMap;
use std::path::PathBuf;

#[derive(Deserialize, Clone, Default)]
pub struct LocalConfig {
    #[serde(default)]
    pub hub_url: String,
    #[serde(default)]
    pub hub_token: String,
    /// A model on this box, for work with no network. See docs/local-brain.md.
    #[serde(default)]
    pub local: Option<LocalBrain>,
}

#[derive(Deserialize, Clone, Debug, PartialEq)]
pub struct LocalBrain {
    /// An OpenAI compatible endpoint on this box (Ollama, llama-server).
    #[serde(default = "default_local_base")]
    pub base_url: String,
    pub model: String,
    /// "always": every turn on this box runs on the local model and the hub is
    /// never asked. "offline": the hub's brain while the hub answers, the local
    /// model when it does not.
    #[serde(default = "default_local_mode")]
    pub mode: String,
    /// reasoning_effort for models that think: low, medium or high.
    #[serde(default)]
    pub reasoning: String,
}

fn default_local_base() -> String {
    "http://127.0.0.1:11434/v1".to_string()
}

fn default_local_mode() -> String {
    "always".to_string()
}

pub fn config_path() -> PathBuf {
    dirs::home_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join(".config/diablo/config.toml")
}

pub fn load() -> Result<LocalConfig> {
    let path = config_path();
    let raw = std::fs::read_to_string(&path)
        .with_context(|| format!("reading {}", path.display()))?;
    parse(&raw)
}

pub fn parse(raw: &str) -> Result<LocalConfig> {
    toml::from_str(raw).context("parsing config.toml")
}

/// The settings a local brain runs on: the same keys the hub serves, so
/// brains::resolve and the tool loop need no second path.
pub fn local_settings(brain: &LocalBrain) -> HashMap<String, String> {
    let mut map = HashMap::new();
    map.insert("llm_base_url".to_string(), brain.base_url.clone());
    // Ollama and llama-server take any key; resolve wants one to be set.
    map.insert("llm_api_key".to_string(), "local".to_string());
    map.insert("llm_model".to_string(), brain.model.clone());
    map.insert("brain.local".to_string(), "1".to_string());
    if !brain.reasoning.is_empty() {
        map.insert("brain.reasoning".to_string(), brain.reasoning.clone());
    }
    map
}

/// The settings for a turn. With `[local] mode = "always"` the hub is never
/// asked, so nothing leaves the box. With mode "offline" the hub is asked
/// first and the local model takes over when it cannot be reached.
pub async fn settings(config: &LocalConfig) -> Result<HashMap<String, String>> {
    if let Some(local) = &config.local {
        return match local.mode.as_str() {
            "always" => Ok(local_settings(local)),
            "offline" => match hub_settings(config, std::time::Duration::from_secs(3)).await {
                Ok(map) => Ok(map),
                // only an unreachable hub hands the turn to the local model;
                // a hub that answers with an error is reported as one
                Err(error) if hub_unreachable(&error) => Ok(local_settings(local)),
                Err(error) => Err(error),
            },
            other => anyhow::bail!("[local] mode must be \"always\" or \"offline\", not {other:?}"),
        };
    }
    hub_settings(config, std::time::Duration::from_secs(15)).await
}

fn hub_unreachable(error: &anyhow::Error) -> bool {
    error
        .downcast_ref::<reqwest::Error>()
        .map(|e| e.is_connect() || e.is_timeout())
        .unwrap_or(false)
}

async fn hub_settings(
    config: &LocalConfig,
    connect_timeout: std::time::Duration,
) -> Result<HashMap<String, String>> {
    if config.hub_url.is_empty() {
        anyhow::bail!("no hub_url in config.toml and no [local] brain");
    }
    let url = format!("{}/v1/settings", config.hub_url.trim_end_matches('/'));
    let response = reqwest::Client::builder()
        .connect_timeout(connect_timeout)
        .build()?
        .get(url)
        .header("X-Diablo-Token", &config.hub_token)
        .timeout(std::time::Duration::from_secs(15))
        .send()
        .await?;
    let status = response.status();
    let body_text = response.text().await.unwrap_or_default();
    if !status.is_success() {
        anyhow::bail!(
            "hub returned {}: {}",
            status,
            body_text.chars().take(200).collect::<String>()
        );
    }
    let body: serde_json::Value = serde_json::from_str(&body_text).context("bad settings json")?;
    let mut map = HashMap::new();
    if let Some(entries) = body.get("settings").and_then(|v| v.as_object()) {
        for (key, value) in entries {
            let text = match value {
                serde_json::Value::String(text) => text.clone(),
                serde_json::Value::Null => String::new(),
                other => other.to_string(),
            };
            map.insert(key.clone(), text);
        }
    }
    Ok(map)
}
