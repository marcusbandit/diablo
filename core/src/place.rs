use std::path::PathBuf;

/// What belongs to this box and not to the code: the values in local.env, the
/// same file the hub and the deploy scripts read (hub/localenv.py).
pub fn setting(key: &str) -> String {
    if let Ok(value) = std::env::var(key) {
        if !value.trim().is_empty() {
            return value.trim().to_string();
        }
    }
    let path = match std::env::var("DIABLO_LOCAL_ENV") {
        Ok(chosen) if !chosen.is_empty() => PathBuf::from(chosen),
        _ => home().join(".config/diablo/local.env"),
    };
    from_env_file(&std::fs::read_to_string(path).unwrap_or_default(), key)
}

/// The last value a KEY=VALUE file gives a key, without its quotes.
pub fn from_env_file(text: &str, key: &str) -> String {
    let mut found = String::new();
    for line in text.lines() {
        let line = line.trim();
        let line = line.strip_prefix("export ").unwrap_or(line);
        let Some((name, value)) = line.split_once('=') else { continue };
        if name.trim() != key {
            continue;
        }
        let value = value.trim();
        let bare = ['"', '\'']
            .iter()
            .find_map(|quote| value.strip_prefix(*quote)?.strip_suffix(*quote))
            .unwrap_or(value);
        found = bare.to_string();
    }
    found
}

/// The owner's first name: DIABLO_OWNER_NAME, else the first word of the name
/// git commits with on this box, else "your owner".
pub fn owner() -> String {
    let named = setting("DIABLO_OWNER_NAME");
    if !named.is_empty() {
        return named;
    }
    std::process::Command::new("git")
        .args(["config", "--global", "user.name"])
        .output()
        .ok()
        .filter(|out| out.status.success())
        .and_then(|out| String::from_utf8_lossy(&out.stdout).split_whitespace().next().map(str::to_string))
        .unwrap_or_else(|| "your owner".to_string())
}

/// The checkout this box runs from: DIABLO_REPO_DIR, else ~/Projects/diablo.
pub fn checkout() -> PathBuf {
    let named = setting("DIABLO_REPO_DIR");
    let inside = named.strip_prefix("~/").or_else(|| named.strip_prefix("$HOME/"));
    match inside {
        Some(rest) => home().join(rest),
        None if named.is_empty() => home().join("Projects/diablo"),
        None => PathBuf::from(named),
    }
}

fn home() -> PathBuf {
    dirs::home_dir().unwrap_or_else(|| PathBuf::from("."))
}
