//! What the monitor knows: the sessions with what was said, the API log, the day's orders, the
//! services and the camera's distance. A worker owns the readers and sends snapshots.

use crate::apilog::{api_started, ApiLog};
use crate::clock::{self, Dt};
use crate::gate::{GateLive, GateNow};
use crate::gpu::{self, Gpu};
use crate::net;
use crate::orders::{all_orders, of_day, Order};
use crate::sessions::{self, Line, Names, Session, Tail};
use chrono::Duration;
use ratatui::crossterm::event::Event;
use serde_json::Value;
use std::collections::{HashMap, HashSet, VecDeque};
use std::path::PathBuf;
use std::sync::mpsc::{Receiver, Sender};
use std::sync::Arc;
use std::time::{Duration as Wait, Instant};

pub const SERVICES: [(&str, u16); 3] = [("API", 8080), ("Visual", 9877), ("Avatar", 8010)];
pub const LIVE_S: i64 = 20; // a rollout written this recently is a session in progress
pub const SESSIONS_SHOWN: usize = 5000; // all of them: orders of older days open theirs
const FILES_EVERY: Wait = Wait::from_millis(500);
const SLOW_EVERY: Wait = Wait::from_secs(2); // orders, services, timing
const PRESENCE_EVERY: Wait = Wait::from_millis(500); // the camera's last distance
const DISTANCES_KEPT: usize = 600; // 5 minutes at PRESENCE_EVERY
const GPU_EVERY: Wait = Wait::from_secs(5);
pub const HISTORY: usize = 60; // service checks kept, one per slow tick

pub struct Config {
    pub home: PathBuf,
    pub runtime: PathBuf,
    pub api: String,
}

pub enum Msg {
    Data(Arc<Data>),
    Presence(Arc<PresenceData>),
    Input(Event),
}

pub struct Row {
    pub generation: u64,
    pub session: Arc<Session>,
    pub ended: Dt,
    pub turns: usize,
    pub live: bool,
    pub lines: Arc<Vec<Line>>,
}

pub struct Data {
    pub version: u64,
    pub rows: Vec<Row>,
    /// Today's orders, and every order there is (both newest first).
    pub orders: Vec<Order>,
    pub all: Arc<Vec<Order>>,
    pub services: Vec<(&'static str, u16, bool)>,
    pub log_start: Option<Dt>,
    pub log: Arc<Vec<(Dt, Arc<str>)>>,
    log_gen: u64,
    pub timing: Value,
    pub gpu: Gpu,
    /// Per service (in `services` order) the last checks, oldest first (true = up).
    pub history: Vec<Vec<bool>>,
    pub gate: GateNow,
}

impl Data {
    pub fn empty() -> Data {
        Data {
            version: 0,
            rows: Vec::new(),
            orders: Vec::new(),
            all: Arc::new(Vec::new()),
            services: Vec::new(),
            log_start: None,
            log: Arc::new(Vec::new()),
            log_gen: 0,
            timing: Value::Null,
            gpu: Gpu::Unknown,
            history: Vec::new(),
            gate: GateNow { idle: true, ..GateNow::default() },
        }
    }

    pub fn log_between(&self, first: Dt, last: Dt) -> Vec<&str> {
        self.log.iter().filter(|(t, _)| first <= *t && *t <= last).map(|(_, s)| &**s).collect()
    }

    fn same_as(&self, other: &Data) -> bool {
        self.rows.len() == other.rows.len()
            && self.rows.iter().zip(&other.rows).all(|(a, b)| {
                a.session.id == b.session.id
                    && a.session.name == b.session.name
                    && a.session.archived == b.session.archived
                    && a.ended == b.ended
                    && a.turns == b.turns
                    && a.live == b.live
                    && a.generation == b.generation
            })
            && self.orders == other.orders
            && self.all == other.all
            && self.services == other.services
            && self.log_start == other.log_start
            && self.log_gen == other.log_gen
            && self.timing == other.timing
            && self.gpu == other.gpu
            && self.history == other.history
            && self.gate == other.gate
    }
}

#[derive(Clone, Default)]
pub struct PresenceData {
    /// The API's presence diagnostics (with `session_active` added), or None.
    pub presence: Option<Value>,
    pub distances: VecDeque<Option<f64>>,
}

impl PresenceData {
    pub fn nearest(&self) -> Option<f64> {
        self.distances.back().copied().flatten()
    }

    pub fn poll(&mut self, api: &str) {
        let status = net::api_json(api, "/api/kiosk/status");
        let presence =
            status.as_ref().and_then(|s| s.get("presence")).filter(|p| p.is_object()).cloned();
        self.presence = presence.map(|mut p| {
            let active = status
                .as_ref()
                .and_then(|s| s.get("session_active"))
                .is_some_and(crate::gate::truthy_value);
            p["session_active"] = Value::Bool(active);
            p
        });
        let value = self
            .presence
            .as_ref()
            .and_then(|p| p.get("last"))
            .and_then(|l| l.get("distance_m"))
            .and_then(Value::as_f64)
            .filter(|v| *v > 0.0);
        if self.distances.len() == DISTANCES_KEPT {
            self.distances.pop_front();
        }
        self.distances.push_back(value);
    }
}

/// Polls the camera's distance until the receiver is gone.
pub fn presence_loop(api: String, tx: Sender<Msg>) {
    let mut data = PresenceData::default();
    let mut next = Instant::now();
    loop {
        data.poll(&api);
        if tx.send(Msg::Presence(Arc::new(data.clone()))).is_err() {
            return;
        }
        next += PRESENCE_EVERY;
        std::thread::sleep(next.saturating_duration_since(Instant::now()));
    }
}

/// The readers behind the snapshots.
pub struct State {
    cfg: Config,
    tails: HashMap<PathBuf, Tail>,
    names: Names,
    log: ApiLog,
    log_gen: u64,
    log_snapshot: Arc<Vec<(Dt, Arc<str>)>>,
    orders: Vec<Order>,
    all: Arc<Vec<Order>>,
    orders_sig: Option<OrdersSig>,
    services: Vec<(&'static str, u16, bool)>,
    timing: Value,
    gpu: Gpu,
    gpu_at: Option<Instant>,
    history: Vec<VecDeque<bool>>,
    gate: GateLive,
    slow_at: Option<Instant>,
    version: u64,
    last: Option<Arc<Data>>,
}

/// What tells that the orders may have changed: the day and the database's files.
type OrdersSig = (chrono::NaiveDate, [Option<(std::time::SystemTime, u64)>; 2]);

fn stamp(path: &std::path::Path) -> Option<(std::time::SystemTime, u64)> {
    let meta = std::fs::metadata(path).ok()?;
    Some((meta.modified().ok()?, meta.len()))
}

impl State {
    pub fn new(cfg: Config) -> State {
        let log = ApiLog::new(cfg.runtime.join("kiosk-api.log"));
        State {
            cfg,
            tails: HashMap::new(),
            names: Names::default(),
            log,
            log_gen: 0,
            log_snapshot: Arc::new(Vec::new()),
            orders: Vec::new(),
            all: Arc::new(Vec::new()),
            orders_sig: None,
            services: Vec::new(),
            timing: Value::Null,
            gpu: Gpu::Unknown,
            gpu_at: None,
            history: Vec::new(),
            gate: GateLive::default(),
            slow_at: None,
            version: 0,
            last: None,
        }
    }

    /// Reads what changed; Some(snapshot) when there is anything new (always the first time).
    pub fn refresh(&mut self, force_slow: bool) -> Option<Arc<Data>> {
        let now = clock::now();
        let found: Vec<_> = sessions::find_with(&self.cfg.home, &mut self.names)
            .into_iter()
            .take(SESSIONS_SHOWN)
            .filter_map(|session| {
                let meta = std::fs::metadata(&session.path).ok()?;
                let modified = clock::from_system(meta.modified().ok()?);
                Some((session, meta, modified))
            })
            .collect();
        // The rollouts that changed are read in parallel (all of them at the start).
        let mut work: Vec<(usize, Tail)> = Vec::new();
        for (i, (session, meta, _)) in found.iter().enumerate() {
            let tail = self.tails.remove(&session.path).unwrap_or_default();
            if tail.stale(meta) {
                work.push((i, tail));
            } else {
                self.tails.insert(session.path.clone(), tail);
            }
        }
        let threads = std::thread::available_parallelism()
            .map_or(1, |n| n.get())
            .min(8)
            .min(work.len() / 4 + 1);
        let found_ref = &found;
        std::thread::scope(|scope| {
            let size = work.len().div_ceil(threads).max(1);
            for part in work.chunks_mut(size) {
                scope.spawn(move || {
                    for (i, tail) in part {
                        let (session, meta, _) = &found_ref[*i];
                        tail.update(&session.path, meta);
                    }
                });
            }
        });
        for (i, tail) in work {
            self.tails.insert(found[i].0.path.clone(), tail);
        }
        let mut rows = Vec::new();
        let mut seen = HashSet::new();
        for (session, _, modified) in found {
            let tail = &self.tails[&session.path];
            seen.insert(session.path.clone());
            rows.push(Row {
                generation: tail.generation,
                ended: tail.ended(&session.started).unwrap_or(modified),
                turns: tail.turns,
                live: !session.archived && (now - modified).num_seconds() < LIVE_S,
                lines: tail.lines.clone(),
                session: Arc::new(session),
            });
        }
        self.tails.retain(|path, _| seen.contains(path));
        if self.log.refresh(api_started(&self.cfg.runtime)) {
            self.log_gen += 1;
            self.log_snapshot = Arc::new(self.log.entries.clone());
        }
        if force_slow || self.slow_at.is_none_or(|t| t.elapsed() >= SLOW_EVERY) {
            let db = self.cfg.runtime.join("trendcoffee.db");
            let sig = (clock::date(&now), [stamp(&db), stamp(&db.with_extension("db-wal"))]);
            if force_slow || self.orders_sig != Some(sig) {
                self.all = Arc::new(all_orders(&db));
                self.orders = of_day(&self.all, sig.0);
                self.orders_sig = Some(sig);
            }
            self.services =
                SERVICES.iter().map(|&(name, port)| (name, port, net::listening(port))).collect();
            self.history.resize_with(self.services.len(), VecDeque::new);
            for (past, &(_, _, up)) in self.history.iter_mut().zip(&self.services) {
                if past.len() == HISTORY {
                    past.pop_front();
                }
                past.push_back(up);
            }
            if force_slow || self.gpu_at.is_none_or(|t| t.elapsed() >= GPU_EVERY) {
                self.gpu = gpu::read();
                self.gpu_at = Some(Instant::now());
            }
            if let Some(values) = net::api_json(&self.cfg.api, "/api/kiosk/timing")
                .and_then(|t| t.get("values").cloned())
                .filter(crate::gate::truthy_value)
            {
                self.timing = values;
            }
            self.slow_at = Some(Instant::now());
        }
        self.version += 1;
        let data = Data {
            version: self.version,
            rows,
            orders: self.orders.clone(),
            all: self.all.clone(),
            services: self.services.clone(),
            log_start: self.log.start,
            log: self.log_snapshot.clone(),
            log_gen: self.log_gen,
            timing: self.timing.clone(),
            gpu: self.gpu.clone(),
            history: self.history.iter().map(|h| h.iter().copied().collect()).collect(),
            gate: self.gate.refresh(&self.cfg.runtime.join("voice-gate")),
        };
        if self.last.as_ref().is_some_and(|last| last.same_as(&data)) {
            self.version -= 1;
            return None;
        }
        let data = Arc::new(data);
        self.last = Some(data.clone());
        Some(data)
    }
}

/// Refreshes on a timer, or at once when woken (the `r` key), until the receiver is gone.
pub fn data_loop(cfg: Config, tx: Sender<Msg>, wake: Receiver<()>) {
    let mut state = State::new(cfg);
    let mut force = true;
    loop {
        if let Some(data) = state.refresh(force) {
            if tx.send(Msg::Data(data)).is_err() {
                return;
            }
        }
        force = match wake.recv_timeout(FILES_EVERY) {
            Ok(()) => true,
            Err(std::sync::mpsc::RecvTimeoutError::Timeout) => false,
            Err(std::sync::mpsc::RecvTimeoutError::Disconnected) => return,
        };
    }
}

/// Does the order belong to this session? It was made while the session ran, or just after.
pub fn holds(row: &Row, created: &Dt) -> bool {
    row.session.started <= *created && *created <= row.ended + Duration::seconds(30)
}

/// `Duration` of a session, for the list (mm:ss).
pub fn span(row: &Row) -> (i64, i64) {
    let seconds = (row.ended - row.session.started).max(Duration::zero()).num_seconds();
    (seconds / 60, seconds % 60)
}

/// A session row for tests elsewhere.
#[cfg(test)]
pub fn tests_row() -> Row {
    let started = clock::now();
    Row {
        generation: 0,
        session: Arc::new(Session {
            id: "t".into(),
            name: String::new(),
            started,
            path: PathBuf::new(),
            archived: false,
        }),
        ended: started,
        turns: 0,
        live: false,
        lines: Arc::new(Vec::new()),
    }
}
