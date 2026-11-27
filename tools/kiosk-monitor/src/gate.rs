//! The voice gate's decision logs (`.runtime/voice-gate/gate-HHMMSS-<track>.jsonl`).

use crate::clock::{self, Dt};
use serde_json::Value;
use std::fs;
use std::path::{Path, PathBuf};

/// "gate-113814-56.jsonl" → (11, 38, 14).
fn start_of(name: &str) -> Option<(u32, u32, u32)> {
    let rest = name.strip_prefix("gate-")?.strip_suffix(".jsonl")?;
    let (stamp, track) = rest.split_once('-')?;
    if stamp.len() != 6
        || !stamp.bytes().all(|b| b.is_ascii_digit())
        || track.is_empty()
        || !track.chars().all(|c| c.is_alphanumeric() || c == '_')
    {
        return None;
    }
    let n = |r: std::ops::Range<usize>| stamp[r].parse().ok();
    Some((n(0..2)?, n(2..4)?, n(4..6)?))
}

/// The gate logs that started inside [first, last]; a file's date is its modification day.
pub fn gate_files(folder: &Path, first: Dt, last: Dt) -> Vec<PathBuf> {
    let Ok(entries) = fs::read_dir(folder) else { return Vec::new() };
    let mut names: Vec<PathBuf> = entries.flatten().map(|e| e.path()).collect();
    names.sort();
    let mut found = Vec::new();
    for path in names {
        let Some((h, m, s)) = path.file_name().and_then(|n| n.to_str()).and_then(start_of) else {
            continue;
        };
        let Some(modified) = fs::metadata(&path).ok().and_then(|m| m.modified().ok()) else {
            continue;
        };
        let day = clock::date(&clock::from_system(modified));
        if let Some(started) = clock::at(day, h, m, s) {
            if first <= started && started <= last {
                found.push(path);
            }
        }
    }
    found
}

fn py_str(v: &Value) -> String {
    match v {
        Value::Null => "None".into(),
        Value::String(s) => s.clone(),
        other => other.to_string(),
    }
}

pub fn truthy_value(v: &Value) -> bool {
    truthy(Some(v))
}

pub fn truthy(v: Option<&Value>) -> bool {
    match v {
        None | Some(Value::Null) => false,
        Some(Value::Bool(b)) => *b,
        Some(Value::Number(n)) => n.as_f64().is_some_and(|f| f != 0.0),
        Some(Value::String(s)) => !s.is_empty(),
        Some(Value::Array(a)) => !a.is_empty(),
        Some(Value::Object(o)) => !o.is_empty(),
    }
}

/// Packet counts per decision, then the decisions as runs over time.
pub fn gate_summary(path: &Path) -> Vec<String> {
    let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("");
    let text = fs::read(path).map(|b| String::from_utf8_lossy(&b).into_owned()).unwrap_or_default();
    let rows: Vec<Value> = text.lines().filter_map(|l| serde_json::from_str(l).ok()).collect();
    if rows.is_empty() {
        return vec![t!(format!("{name}: trống"), format!("{name}: empty"))];
    }
    let accepted = rows.iter().filter(|r| truthy(r.get("accepted"))).count();
    let mut reasons: Vec<(String, usize)> = Vec::new();
    for r in &rows {
        let reason = py_str(r.get("reason").unwrap_or(&Value::Null));
        match reasons.iter_mut().find(|(k, _)| *k == reason) {
            Some(entry) => entry.1 += 1,
            None => reasons.push((reason, 1)),
        }
    }
    reasons.sort_by_key(|(_, count)| std::cmp::Reverse(*count)); // stable: ties keep first-seen order
    let mut out = vec![
        t!(
            format!(
                "{name}: {} gói 80 ms, cho qua {accepted} ({} %)",
                rows.len(),
                100 * accepted / rows.len()
            ),
            format!(
                "{name}: {} packets of 80 ms, passed {accepted} ({} %)",
                rows.len(),
                100 * accepted / rows.len()
            )
        ),
        format!(
            "  {}",
            reasons.iter().map(|(r, c)| format!("{r} {c}")).collect::<Vec<_>>().join(", ")
        ),
        String::new(),
    ];
    let null = Value::Null;
    let sentinel = serde_json::json!({"t": null, "reason": null});
    let (mut run_start, mut run_reason, mut run_accepted, mut count) =
        (None::<f64>, Value::Null, false, 0usize);
    for row in rows.iter().chain(std::iter::once(&sentinel)) {
        let reason = row.get("reason").unwrap_or(&null);
        if *reason != run_reason {
            if !run_reason.is_null() {
                if let Some(start) = run_start {
                    let clock = clock::from_unix(start).map(|t| clock::hms(&t)).unwrap_or_default();
                    let mark = if run_accepted { "+" } else { "-" };
                    out.push(format!("  {clock}  {mark} {} ×{count}", py_str(&run_reason)));
                }
            }
            run_start = row.get("t").and_then(Value::as_f64);
            run_reason = reason.clone();
            count = 0;
            run_accepted = truthy(row.get("accepted"));
        }
        count += 1;
    }
    out
}

/// How long after its last packet a gate log still counts as the guest being heard.
const IDLE_AFTER: std::time::Duration = std::time::Duration::from_secs(8);
const RECENT: usize = 160;
const RUNS: usize = 40;

/// The last packet's own values.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Packet {
    pub accepted: bool,
    pub reason: String,
    pub speech: bool,
    pub vad: f64,
    /// How well the guest's lips match the sound (the face's "active speaker" score).
    pub asd: Option<f64>,
    pub guest_visible: bool,
    pub others_talking: bool,
    /// Trend's own voice is playing.
    pub playing: bool,
    /// How much of the sound looks like Trend's voice (echo).
    pub trend_voice: Option<f64>,
    pub sync: Option<f64>,
    pub voiceprint_ready: bool,
    pub tse_ready: bool,
    pub delay_ms: f64,
    pub late: bool,
    pub dbfs: f64,
}

/// A stretch of packets with the same decision.
#[derive(Clone, Debug, PartialEq)]
pub struct Run {
    pub clock: String,
    pub accepted: bool,
    pub reason: String,
    pub count: usize,
}

/// The gate log being written now: the pass rate, the newest packets, why they were passed or
/// held back, how late they came.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct GateNow {
    /// No log, or none written for a few seconds: nobody is being heard.
    pub idle: bool,
    pub name: String,
    pub packets: usize,
    pub accepted: usize,
    /// The newest packets, oldest first (true = passed).
    pub recent: Vec<bool>,
    pub reason: String,
    pub last: Option<Packet>,
    /// Each reason with its packets and whether it passes them, most frequent first.
    pub reasons: Vec<(String, usize, bool)>,
    /// The newest stretches, oldest first.
    pub runs: Vec<Run>,
    pub vad: Vec<f64>,
    pub dbfs: Vec<f64>,
    /// The lips' score and the share of Trend's voice in the sound, per packet (None: not known).
    pub asd: Vec<Option<f64>>,
    pub trend: Vec<Option<f64>>,
    /// Trend speaking, others talking and the guest in view, per packet.
    pub playing: Vec<bool>,
    pub others: Vec<bool>,
    pub visible: Vec<bool>,
    pub delay_avg: f64,
    pub delay_max: f64,
    pub late: usize,
    pub dropped: u64,
}

impl GateNow {
    pub fn percent(&self) -> Option<usize> {
        (self.packets > 0).then(|| 100 * self.accepted / self.packets)
    }
}

/// Follows the newest gate log by reading only what was added to it.
#[derive(Default)]
pub struct GateLive {
    path: Option<PathBuf>,
    read: u64,
    rest: Vec<u8>,
    recent: std::collections::VecDeque<bool>,
    packets: usize,
    accepted: usize,
    reason: String,
    last: Option<Packet>,
    reasons: Vec<(String, usize, bool)>,
    runs: std::collections::VecDeque<(f64, bool, String, usize)>,
    vad: std::collections::VecDeque<f64>,
    dbfs: std::collections::VecDeque<f64>,
    asd: std::collections::VecDeque<Option<f64>>,
    trend: std::collections::VecDeque<Option<f64>>,
    playing: std::collections::VecDeque<bool>,
    others: std::collections::VecDeque<bool>,
    visible: std::collections::VecDeque<bool>,
    delay_sum: f64,
    delay_max: f64,
    late: usize,
    dropped: u64,
}

/// Adds to a queue that keeps the newest `RECENT` values.
fn keep<T>(queue: &mut std::collections::VecDeque<T>, value: T) {
    if queue.len() == RECENT {
        queue.pop_front();
    }
    queue.push_back(value);
}

fn number(row: &Value, key: &str) -> Option<f64> {
    row.get(key).and_then(Value::as_f64)
}

impl GateLive {
    fn restart(&mut self, path: Option<PathBuf>) {
        *self = GateLive { path, ..GateLive::default() };
    }

    fn feed(&mut self, bytes: &[u8]) {
        self.rest.extend_from_slice(bytes);
        while let Some(end) = self.rest.iter().position(|&b| b == b'\n') {
            let line: Vec<u8> = self.rest.drain(..=end).collect();
            let Ok(row) = serde_json::from_slice::<Value>(&line) else { continue };
            let packet = Packet {
                accepted: truthy(row.get("accepted")),
                reason: row.get("reason").map(py_str).unwrap_or_default(),
                speech: truthy(row.get("speech")),
                vad: number(&row, "vad").unwrap_or(0.0),
                asd: number(&row, "guest_asd"),
                guest_visible: truthy(row.get("guest_visible")),
                others_talking: truthy(row.get("others_talking")),
                playing: truthy(row.get("playing")),
                trend_voice: number(&row, "trend_voice"),
                sync: number(&row, "guest_sync"),
                voiceprint_ready: truthy(row.get("voiceprint_ready")),
                tse_ready: truthy(row.get("tse_ready")),
                delay_ms: number(&row, "delay_ms").unwrap_or(0.0),
                late: truthy(row.get("late")),
                dbfs: number(&row, "rms_dbfs").unwrap_or(-96.0),
            };
            self.packets += 1;
            self.accepted += usize::from(packet.accepted);
            keep(&mut self.vad, packet.vad);
            keep(&mut self.dbfs, packet.dbfs);
            keep(&mut self.recent, packet.accepted);
            keep(&mut self.asd, packet.asd);
            keep(&mut self.trend, packet.trend_voice);
            keep(&mut self.playing, packet.playing);
            keep(&mut self.others, packet.others_talking);
            keep(&mut self.visible, packet.guest_visible);
            match self.reasons.iter_mut().find(|(r, _, _)| *r == packet.reason) {
                Some(entry) => entry.1 += 1,
                None => self.reasons.push((packet.reason.clone(), 1, packet.accepted)),
            }
            let t = number(&row, "t").unwrap_or(0.0);
            match self.runs.back_mut() {
                Some(run) if run.2 == packet.reason => run.3 += 1,
                _ => {
                    if self.runs.len() == RUNS {
                        self.runs.pop_front();
                    }
                    self.runs.push_back((t, packet.accepted, packet.reason.clone(), 1));
                }
            }
            self.delay_sum += packet.delay_ms;
            self.delay_max = self.delay_max.max(packet.delay_ms);
            self.late += usize::from(packet.late);
            self.dropped = row.get("dropped").and_then(Value::as_u64).unwrap_or(self.dropped);
            self.reason.clone_from(&packet.reason);
            self.last = Some(packet);
        }
    }

    pub fn refresh(&mut self, folder: &Path) -> GateNow {
        let newest = fs::read_dir(folder)
            .into_iter()
            .flatten()
            .flatten()
            .filter(|e| e.file_name().to_str().is_some_and(|n| start_of(n).is_some()))
            .filter_map(|e| Some((e.metadata().ok()?.modified().ok()?, e.path())))
            .max();
        let Some((modified, path)) = newest else {
            self.restart(None);
            return GateNow { idle: true, ..GateNow::default() };
        };
        let size = fs::metadata(&path).map_or(0, |m| m.len());
        if self.path.as_ref() != Some(&path) || size < self.read {
            self.restart(Some(path.clone()));
        }
        if size > self.read {
            if let Ok(mut file) = fs::File::open(&path) {
                use std::io::{Read, Seek, SeekFrom};
                let mut bytes = Vec::new();
                if file.seek(SeekFrom::Start(self.read)).is_ok()
                    && file.take(size - self.read).read_to_end(&mut bytes).is_ok()
                {
                    self.read += bytes.len() as u64;
                    self.feed(&bytes);
                }
            }
        }
        let mut reasons = self.reasons.clone();
        reasons.sort_by_key(|(_, count, _)| std::cmp::Reverse(*count)); // stable
        GateNow {
            idle: modified.elapsed().is_ok_and(|age| age > IDLE_AFTER),
            name: path.file_name().and_then(|n| n.to_str()).unwrap_or("").to_string(),
            packets: self.packets,
            accepted: self.accepted,
            recent: self.recent.iter().copied().collect(),
            reason: self.reason.clone(),
            last: self.last.clone(),
            reasons,
            runs: self
                .runs
                .iter()
                .map(|(t, accepted, reason, count)| Run {
                    clock: clock::from_unix(*t).map(|t| clock::hms(&t)).unwrap_or_default(),
                    accepted: *accepted,
                    reason: reason.clone(),
                    count: *count,
                })
                .collect(),
            vad: self.vad.iter().copied().collect(),
            dbfs: self.dbfs.iter().copied().collect(),
            asd: self.asd.iter().copied().collect(),
            trend: self.trend.iter().copied().collect(),
            playing: self.playing.iter().copied().collect(),
            others: self.others.iter().copied().collect(),
            visible: self.visible.iter().copied().collect(),
            delay_avg: if self.packets > 0 { self.delay_sum / self.packets as f64 } else { 0.0 },
            delay_max: self.delay_max,
            late: self.late,
            dropped: self.dropped,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testutil::tempdir;
    use chrono::{Duration, NaiveDate};

    #[test]
    fn gate_summary_counts_decisions_and_shows_them_as_runs() {
        let dir = tempdir("gate-summary");
        let path = dir.join("gate-113814-56.jsonl");
        let t = clock::at(NaiveDate::from_ymd_opt(2026, 11, 18).unwrap(), 11, 38, 14)
            .unwrap()
            .timestamp() as f64;
        let rows = [
            ("silenced_echo", false),
            ("silenced_echo", false),
            ("silenced_echo", false),
            ("kept_confirmed", true),
            ("kept_confirmed", true),
        ];
        let text: String = rows
            .iter()
            .enumerate()
            .map(|(i, (r, a))| {
                format!(
                    "{}\n",
                    serde_json::json!({"t": t + i as f64 * 0.08, "reason": r, "accepted": a})
                )
            })
            .collect();
        fs::write(&path, text).unwrap();
        let summary = gate_summary(&path);
        assert_eq!(summary[0], "gate-113814-56.jsonl: 5 gói 80 ms, cho qua 2 (40 %)");
        assert_eq!(summary[1], "  silenced_echo 3, kept_confirmed 2");
        assert_eq!(
            &summary[3..],
            ["  11:38:14  - silenced_echo ×3", "  11:38:14  + kept_confirmed ×2"]
        );
    }

    #[test]
    fn an_empty_log_says_so() {
        let dir = tempdir("gate-empty");
        let path = dir.join("gate-1-2.jsonl");
        fs::write(&path, "").unwrap();
        assert_eq!(gate_summary(&path), ["gate-1-2.jsonl: trống"]);
    }

    #[test]
    fn gate_files_are_picked_by_their_start_time() {
        let dir = tempdir("gate-files");
        for name in [
            "gate-113752-53.jsonl",
            "gate-113814-56.jsonl",
            "gate-114419-62.jsonl",
            "gate-bad.jsonl",
        ] {
            fs::write(dir.join(name), "").unwrap();
        }
        let day = clock::date(&clock::now());
        let first = clock::at(day, 11, 38, 0).unwrap();
        let found = gate_files(&dir, first, first + Duration::minutes(3));
        let names: Vec<_> =
            found.iter().map(|p| p.file_name().unwrap().to_str().unwrap()).collect();
        assert_eq!(names, ["gate-113814-56.jsonl"]);
    }

    #[test]
    fn the_newest_log_is_followed_and_goes_idle() {
        let dir = crate::testutil::tempdir("gate-live");
        let mut live = GateLive::default();
        assert!(live.refresh(&dir).idle, "no log: idle");
        let old = dir.join("gate-235959-1.jsonl");
        fs::write(&old, "{\"accepted\": true}\n").unwrap();
        let file = dir.join("gate-000001-2.jsonl"); // a smaller name, but newer
        std::thread::sleep(std::time::Duration::from_millis(30));
        fs::write(&file, "{\"accepted\": true, \"reason\": \"a\"}\n{\"accepted\": false, \"reason\": \"b\"}\n{\"acc").unwrap();
        let now = live.refresh(&dir);
        assert_eq!((now.name.as_str(), now.packets, now.accepted), ("gate-000001-2.jsonl", 2, 1));
        assert_eq!((now.percent(), now.reason.as_str(), now.idle), (Some(50), "b", false));
        assert_eq!(now.recent, vec![true, false]);
        let mut more = fs::OpenOptions::new().append(true).open(&file).unwrap();
        std::io::Write::write_all(&mut more, b"epted\": true}\n").unwrap(); // the unfinished line completes
        let now = live.refresh(&dir);
        assert_eq!((now.packets, now.accepted), (3, 2));
        assert_eq!(
            now.reasons,
            vec![("a".to_string(), 1, true), ("b".to_string(), 1, false), (String::new(), 1, true)]
        );
        assert_eq!(now.runs.len(), 3, "each reason change starts a stretch");
        assert_eq!(now.last.as_ref().map(|p| p.accepted), Some(true));
    }
}
