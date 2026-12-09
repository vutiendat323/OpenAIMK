//! A live, read-only terminal monitor of the kiosk: guest sessions, what was said, the API log,
//! the voice gate, today's orders and the camera's distance. The Rust version of
//! `scripts/kiosk_monitor.py` (same data and keys, reading the same files).
//!
//!     kiosk-monitor [--home DIR] [--runtime DIR] [--api HOST:PORT]
//!     kiosk-monitor --list | --dump TAB [SESSION] [--cells N] | --bench

#[macro_use]
mod lang;
mod apilog;
mod clip;
mod clock;
mod gate;
mod gpu;
mod model;
mod net;
mod orders;
mod sessions;
#[cfg(test)]
mod testutil;
mod text;
mod tree;
mod ui;
mod view;

use model::{data_loop, presence_loop, Config, Msg, PresenceData, State};
use ratatui::crossterm::event::{self, DisableMouseCapture, EnableMouseCapture};
use ratatui::crossterm::execute;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::mpsc;
use std::time::Instant;

struct Args {
    cfg: Config,
    list: bool,
    bench: bool,
    dump: Option<(usize, usize)>, // tab (0-based), session (1-based)
    cells: usize,
}

/// The nearest directory above `start` that holds `.runtime`.
fn find_runtime(start: &Path) -> Option<PathBuf> {
    start.ancestors().map(|d| d.join(".runtime")).find(|d| d.is_dir())
}

fn parse() -> Result<Args, String> {
    let mut args = std::env::args().skip(1);
    let (mut home, mut runtime, mut api) = (None, None, "127.0.0.1:8080".to_string());
    let (mut list, mut bench, mut dump, mut cells) = (false, false, None, 100);
    let mut positional = Vec::new();
    while let Some(arg) = args.next() {
        let mut value = |name: &str| args.next().ok_or(format!("{name} needs a value"));
        match arg.as_str() {
            "--home" => home = Some(PathBuf::from(value("--home")?)),
            "--runtime" => runtime = Some(PathBuf::from(value("--runtime")?)),
            "--api" => api = value("--api")?,
            "--cells" => cells = value("--cells")?.parse().map_err(|_| "--cells needs a number")?,
            "--list" => list = true,
            "--bench" => bench = true,
            "--lang" => lang::set(match value("--lang")?.as_str() {
                "en" => true,
                "vi" => false,
                _ => return Err("--lang needs vi or en".into()),
            }),
            "--dump" => dump = Some(value("--dump")?),
            "-h" | "--help" => return Err(String::new()),
            other if other.starts_with('-') => return Err(format!("unknown option {other}")),
            other => positional.push(other.to_string()),
        }
    }
    let runtime = runtime
        .or_else(|| std::env::var_os("KIOSK_RUNTIME").map(PathBuf::from))
        .or_else(|| std::env::current_dir().ok().and_then(|d| find_runtime(&d)))
        .or_else(|| std::env::current_exe().ok().and_then(|e| find_runtime(&e)))
        .ok_or("no .runtime directory found: run from the project or pass --runtime")?;
    let home = home.unwrap_or_else(|| runtime.join("codex-home"));
    let dump = match dump {
        Some(tab) => {
            let tab: usize = tab.parse().map_err(|_| "--dump needs a tab number 1-6")?;
            if !(1..=6).contains(&tab) {
                return Err("--dump needs a tab number 1-6".into());
            }
            let session = positional
                .first()
                .map_or(Ok(1), |s| s.parse().map_err(|_| "SESSION is a list number"))?;
            Some((tab - 1, session))
        }
        None => None,
    };
    Ok(Args { cfg: Config { home, runtime, api }, list, bench, dump, cells })
}

fn main() -> ExitCode {
    let args = match parse() {
        Ok(args) => args,
        Err(message) => {
            if !message.is_empty() {
                eprintln!("kiosk-monitor: {message}");
            }
            eprintln!("usage: kiosk-monitor [--home DIR] [--runtime DIR] [--api HOST:PORT] [--lang vi|en]\n       kiosk-monitor --list | --dump TAB [SESSION] [--cells N] | --bench");
            return ExitCode::from(2);
        }
    };
    if args.bench {
        return bench(args.cfg);
    }
    if args.list || args.dump.is_some() {
        return dump(args);
    }
    run(args.cfg)
}

fn run(cfg: Config) -> ExitCode {
    let (tx, rx) = mpsc::channel();
    let (wake_tx, wake_rx) = mpsc::channel();
    let runtime = cfg.runtime.clone();
    let api = cfg.api.clone();
    {
        let tx = tx.clone();
        std::thread::spawn(move || data_loop(cfg, tx, wake_rx));
    }
    {
        let tx = tx.clone();
        std::thread::spawn(move || presence_loop(api, tx));
    }
    std::thread::spawn(move || {
        while let Ok(input) = event::read() {
            if tx.send(Msg::Input(input)).is_err() {
                break;
            }
        }
    });
    let mut terminal = ratatui::init(); // also restores the terminal if a thread panics
    let _ = execute!(std::io::stdout(), EnableMouseCapture);
    let restore = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        let _ = execute!(std::io::stdout(), DisableMouseCapture);
        restore(info);
    }));
    let result = ui::App::new(runtime, wake_tx).run(&mut terminal, rx);
    let _ = execute!(std::io::stdout(), DisableMouseCapture);
    ratatui::restore();
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("kiosk-monitor: {error}");
            ExitCode::FAILURE
        }
    }
}

/// Plain text for `--list` and `--dump`: what the screen would show, for scripts and checks.
fn dump(args: Args) -> ExitCode {
    let runtime = args.cfg.runtime.clone();
    let api = args.cfg.api.clone();
    let mut state = State::new(args.cfg);
    let data =
        state.refresh(true).unwrap_or_else(|| unreachable!("the first refresh always has data"));
    if args.list {
        for (n, row) in data.rows.iter().enumerate() {
            let (minutes, seconds) = model::span(row);
            println!(
                "{:3} {} {} {} {:>2}:{seconds:02} {} {:>2} {}",
                n + 1,
                if row.live { '●' } else { ' ' },
                row.session.started.format("%Y-%m-%d %H:%M:%S"),
                clock::hms(&row.ended),
                minutes,
                t!("khách", "guest"),
                row.turns,
                row.session.id
            );
        }
    }
    if let Some((tab, session)) = args.dump {
        let mut presence = PresenceData::default();
        presence.poll(&api);
        let row = data.rows.get(session.wrapping_sub(1));
        for (text, _) in view::lines(tab, &data, &presence, &runtime, row, args.cells) {
            println!("{text}");
        }
    }
    ExitCode::SUCCESS
}

/// Cold and warm refresh times, to compare with the Python monitor.
fn bench(cfg: Config) -> ExitCode {
    let (home, runtime, api) = (cfg.home.clone(), cfg.runtime.clone(), cfg.api.clone());
    let mut state = State::new(cfg);
    let start = Instant::now();
    let data = state.refresh(true);
    let cold = start.elapsed();
    let rows = data.map_or(0, |d| d.rows.len());
    let start = Instant::now();
    for _ in 0..20 {
        state.refresh(false);
    }
    let warm = start.elapsed() / 20;
    println!("rows {rows}  cold refresh {cold:.1?}  warm refresh {warm:.1?}");
    let time = |what: &str, work: &mut dyn FnMut()| {
        let start = Instant::now();
        for _ in 0..20 {
            work();
        }
        println!("  {what:<22} {:.1?}", start.elapsed() / 20);
    };
    time("find sessions", &mut || {
        sessions::find_with(&home, &mut sessions::Names::default());
    });
    time("today's orders", &mut || {
        orders::orders_on(&runtime.join("trendcoffee.db"), clock::date(&clock::now()));
    });
    time("service ports", &mut || {
        model::SERVICES.iter().for_each(|&(_, port)| {
            net::listening(port);
        });
    });
    time("API timing", &mut || {
        net::api_json(&api, "/api/kiosk/timing");
    });
    time("API status", &mut || {
        net::api_json(&api, "/api/kiosk/status");
    });
    ExitCode::SUCCESS
}
