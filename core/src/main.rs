use diablo_core::{access, config, offline, serve, sessions, turn};
use std::path::PathBuf;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let result = match args.first().map(|s| s.as_str()) {
        Some("serve") => tokio::runtime::Runtime::new().unwrap().block_on(serve_main(&args[1..])),
        Some("run") => tokio::runtime::Runtime::new().unwrap().block_on(run_main(&args[1..])),
        Some("sessions") if args.get(1).map(|s| s.as_str()) == Some("list") => sessions_list(),
        Some("sync") => tokio::runtime::Runtime::new().unwrap().block_on(sync_main()),
        _ => {
            eprintln!("diablo core: the brain, database and agent loop in rust");
            eprintln!("  diablo-core serve [--port N]    the local api on 127.0.0.1, default port 8766");
            eprintln!("  diablo-core run \"task\"|- [--cwd path] [--brain rank] [--session-file path]  one headless turn, - reads the task from stdin; with --session-file it continues the session named there");
            eprintln!("  diablo-core sync                who he is and what he knows, from the hub to this box for offline work");
            eprintln!("  diablo-core sessions list       every stored session, newest first");
            std::process::exit(1);
        }
    };
    if let Err(error) = result {
        eprintln!("failed: {error}");
        std::process::exit(1);
    }
}

fn cwd_from(flag: Option<String>) -> PathBuf {
    flag.map(PathBuf::from)
        .unwrap_or_else(|| std::env::current_dir().unwrap_or_else(|_| PathBuf::from(".")))
}

async fn run_main(args: &[String]) -> anyhow::Result<()> {
    let mut text = String::new();
    let mut cwd = None;
    let mut brain = String::new();
    let mut session_file: Option<PathBuf> = None;
    let mut iter = args.iter();
    while let Some(arg) = iter.next() {
        match arg.as_str() {
            "--cwd" => cwd = iter.next().cloned(),
            "--brain" => brain = iter.next().cloned().unwrap_or_default(),
            "--session-file" => session_file = iter.next().map(PathBuf::from),
            other => {
                if text.is_empty() {
                    text = other.to_string();
                }
            }
        }
    }
    if text == "-" {
        use std::io::Read;
        text.clear();
        std::io::stdin().read_to_string(&mut text)?;
    }
    if text.trim().is_empty() {
        anyhow::bail!("give the task as the first argument, or - to read it from stdin");
    }
    let cwd = cwd_from(cwd);
    let local = config::load()?;
    let settings = config::settings(&local).await?;
    let brain_wanted = if brain.is_empty() {
        settings.get("llm_model").cloned().unwrap_or_default()
    } else {
        brain
    };
    let store = sessions::Store::new();
    let kept = session_file
        .as_ref()
        .and_then(|path| std::fs::read_to_string(path).ok())
        .and_then(|id| store.load(id.trim()));
    let mut record = kept.unwrap_or_else(|| sessions::new_record(&cwd, &turn::system_prompt(&cwd)));
    let runner = turn::Runner::new(&cwd);
    let mut session = record.messages.clone();
    // The reply streams as it is written; each tool step is one line, and a
    // stretch of thinking shows as one dim line instead of the whole thought.
    let mut tail = String::new();
    // the reply text streamed since the last tool step, to know at the end
    // whether the final answer is already on screen
    let mut streamed = String::new();
    let mut last_kind = String::new();
    let reply = {
        let mut sink = |event: turn::StepEvent| {
            use std::io::Write;
            let mut out = std::io::stdout();
            match event.kind.as_str() {
                "reply_delta" => {
                    tail.push_str(&event.detail);
                    streamed.push_str(&event.detail);
                    let _ = write!(out, "{}", event.detail);
                }
                "thinking" => {
                    if last_kind != "thinking" {
                        if !tail.is_empty() {
                            let _ = writeln!(out);
                        }
                        let _ = writeln!(out, "\x1b[2m· thinking\x1b[0m");
                        tail.clear();
                    }
                }
                _ => {
                    if !tail.is_empty() {
                        let _ = writeln!(out);
                    }
                    tail.clear();
                    streamed.clear();
                    let _ = writeln!(out, "\x1b[36m› {}\x1b[0m", event.detail);
                    for line in event.output.lines().filter(|l| !l.trim().is_empty()).take(4) {
                        let _ = writeln!(out, "\x1b[2m  {}\x1b[0m", line);
                    }
                }
            }
            last_kind = event.kind.clone();
            let _ = out.flush();
        };
        runner
            .run_turn(
                &settings,
                &brain_wanted,
                &mut session,
                &text,
                &std::sync::Arc::new(std::sync::Mutex::new(Vec::new())),
                &mut sink,
            )
            .await?
    };
    turn::Runner::trim(&mut session);
    record.messages = session;
    sessions::settle_title(&mut record);
    record.updated = chrono::Local::now().to_rfc3339();
    store.save(&record)?;
    if let Some(path) = &session_file {
        if let Some(dir) = path.parent() {
            std::fs::create_dir_all(dir)?;
        }
        std::fs::write(path, &record.id)?;
    }
    if streamed.trim() == reply.trim() {
        println!();
    } else {
        println!("\n{reply}");
    }
    Ok(())
}

async fn serve_main(args: &[String]) -> anyhow::Result<()> {
    let mut port: u16 = access::PORT;
    let mut cwd = None;
    let mut iter = args.iter();
    while let Some(arg) = iter.next() {
        match arg.as_str() {
            "--port" => port = iter.next().and_then(|v| v.parse().ok()).unwrap_or(port),
            "--cwd" => cwd = iter.next().cloned(),
            other => anyhow::bail!("unknown argument: {other}"),
        }
    }
    let cwd = cwd_from(cwd);
    serve::serve(port, cwd).await
}

async fn sync_main() -> anyhow::Result<()> {
    let found = offline::sync(&config::load()?).await?;
    println!("{} facts, {} characters, kept in {}", found.facts, found.prompt.len(), offline::path().display());
    Ok(())
}

fn sessions_list() -> anyhow::Result<()> {
    for record in sessions::Store::new().list() {
        println!(
            "{}  {:>4}  {:38}  {}",
            record.id,
            sessions::timeago(&record.updated),
            record.title.chars().take(38).collect::<String>(),
            record.cwd,
        );
    }
    Ok(())
}
