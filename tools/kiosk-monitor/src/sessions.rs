//! The kiosk's Codex threads: which exist, and what was said in each (rollout files, read
//! incrementally as they grow).

use crate::clock::{self, Dt};
use chrono::{Duration, NaiveDateTime};
use serde_json::Value;
use std::fs::{self, File, Metadata};
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::SystemTime;

const PREFIX: &str = "rollout-";
const STAMP: &str = "%Y-%m-%dT%H-%M-%S"; // the start time in a rollout file name, local time

#[derive(Debug)]
pub struct Session {
    pub id: String,
    pub name: String,
    pub started: Dt,
    pub path: PathBuf,
    pub archived: bool,
}

/// The thread names of `session_index.jsonl`, read again only when the file changed.
#[derive(Default)]
pub struct Names {
    stamp: Option<(SystemTime, u64)>,
    names: std::collections::HashMap<String, String>,
}

impl Names {
    fn load(&mut self, path: &Path) -> &std::collections::HashMap<String, String> {
        let stamp = fs::metadata(path).ok().and_then(|m| Some((m.modified().ok()?, m.len())));
        if stamp.is_none() || stamp != self.stamp {
            self.stamp = stamp;
            self.names.clear();
            if let Ok(text) = fs::read_to_string(path) {
                for line in text.lines() {
                    if let Ok(entry) = serde_json::from_str::<Value>(line) {
                        if let Some(id) = entry.get("id").and_then(Value::as_str) {
                            let name =
                                entry.get("thread_name").and_then(Value::as_str).unwrap_or("");
                            self.names.insert(id.to_string(), name.to_string());
                        }
                    }
                }
            }
        }
        &self.names
    }
}

/// Every kiosk thread in `home`, newest first.
#[cfg(test)]
pub fn find(home: &Path) -> Vec<Session> {
    find_with(home, &mut Names::default())
}

pub fn find_with(home: &Path, index: &mut Names) -> Vec<Session> {
    let names = index.load(&home.join("session_index.jsonl"));
    let mut files = Vec::new();
    walk(&home.join("sessions"), true, false, &mut files);
    walk(&home.join("archived_sessions"), false, true, &mut files);
    let mut sessions = Vec::new();
    for (path, archived) in files {
        let Some(name) = path.file_name().and_then(|n| n.to_str()) else { continue };
        let Some(stem) = name.strip_suffix(".jsonl") else { continue };
        let Some(stem) = stem.strip_prefix(PREFIX) else { continue };
        let Some(stamp) = stem.get(..19) else { continue };
        let Ok(naive) = NaiveDateTime::parse_from_str(stamp, STAMP) else { continue };
        let Some(started) = naive.and_local_timezone(clock::tz()).single() else { continue };
        let thread = stem.get(20..).unwrap_or("").to_string();
        sessions.push(Session {
            name: names.get(&thread).cloned().unwrap_or_default(),
            id: thread,
            started,
            path,
            archived,
        });
    }
    sessions.sort_by_key(|s| std::cmp::Reverse(s.started));
    sessions
}

fn walk(dir: &Path, recurse: bool, archived: bool, out: &mut Vec<(PathBuf, bool)>) {
    let Ok(entries) = fs::read_dir(dir) else { return };
    for entry in entries.flatten() {
        let path = entry.path();
        let Ok(kind) = entry.file_type() else { continue };
        if kind.is_dir() {
            if recurse {
                walk(&path, true, archived, out);
            }
        } else if path
            .file_name()
            .and_then(|n| n.to_str())
            .is_some_and(|n| n.starts_with(PREFIX) && n.ends_with(".jsonl"))
        {
            out.push((path, archived));
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Who {
    Guest,
    Trend,
    Codex,
    Kiosk,
    Tool,
    Result,
}

impl Who {
    pub fn label(self) -> &'static str {
        match self {
            Who::Guest => t!("Khách", "Guest"),
            Who::Trend => "Trend",
            Who::Codex => "Codex",
            Who::Kiosk => "Kiosk",
            Who::Tool => t!("Công cụ", "Tool"),
            Who::Result => t!("Kết quả", "Result"),
        }
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct Line {
    pub at: String,
    pub who: Who,
    pub text: String,
}

/// One rollout read so far: its lines in order (spoken fragments of one speaker joined).
///
/// The file only grows, so a change reads just the new bytes; the bytes after the last newline
/// wait for their line to be finished. A file that shrank or changed without growing is read
/// again from the start.
#[derive(Default)]
pub struct Tail {
    pub lines: Arc<Vec<Line>>,
    pub turns: usize,
    /// Counts the changes, also across a restart of the reading.
    pub generation: u64,
    touched: bool, // a line was added or extended since the flag was cleared
    last_clock: Option<String>,
    spoken: Option<Who>, // the speaker of the last line, while it is still being spoken
    read: u64,
    rest: Vec<u8>,
    seen: Option<(SystemTime, u64)>,
}

impl Tail {
    /// Has the file changed since it was read?
    pub fn stale(&self, meta: &Metadata) -> bool {
        meta.modified().ok().map(|m| (m, meta.len())) != self.seen || self.seen.is_none()
    }

    /// Brings the lines up to date; true when they changed.
    pub fn update(&mut self, path: &Path, meta: &Metadata) -> bool {
        if !self.stale(meta) {
            return false;
        }
        let size = meta.len();
        let stamp = meta.modified().ok().map(|m| (m, size));
        let Ok(mut file) = File::open(path) else { return false };
        let mut changed = false;
        if size <= self.read && self.seen.is_some() {
            // shrank, or rewritten with the same size: start again
            let generation = self.generation;
            *self = Tail { generation, ..Tail::default() };
            changed = true;
        }
        if file.seek(SeekFrom::Start(self.read)).is_err() {
            return false;
        }
        let mut chunk = Vec::new();
        if file.take(size.saturating_sub(self.read)).read_to_end(&mut chunk).is_err() {
            return false;
        }
        self.read += chunk.len() as u64;
        self.seen = stamp;
        self.touched = false;
        self.feed(&chunk);
        changed |= self.touched;
        if changed {
            self.generation += 1;
        }
        changed
    }

    fn feed(&mut self, chunk: &[u8]) {
        let mut data = std::mem::take(&mut self.rest);
        data.extend_from_slice(chunk);
        let mut start = 0;
        while let Some(i) = memchr::memchr(b'\n', &data[start..]) {
            self.apply(&data[start..start + i]);
            start += i + 1;
        }
        let tail = &data[start..];
        // A last line without its newline counts once it is complete JSON.
        if !tail.is_empty() && serde_json::from_slice::<Value>(tail).is_ok() {
            self.apply(tail);
        } else {
            self.rest = tail.to_vec();
        }
    }

    fn push(&mut self, at: String, who: Who, text: String) {
        if who == Who::Guest {
            self.turns += 1;
        }
        if is_clock(&at) {
            self.last_clock = Some(at.clone());
        }
        self.touched = true;
        let text = if who == Who::Result { text } else { mask_spoken(&text) };
        Arc::make_mut(&mut self.lines).push(Line { at, who, text });
    }

    fn apply(&mut self, raw: &[u8]) {
        let Ok(record) = serde_json::from_slice::<Value>(raw) else { return };
        let Some(payload) = record.get("payload").filter(|p| p.is_object()) else { return };
        let kind = payload.get("type").and_then(Value::as_str).unwrap_or("");
        let role = payload.get("role").and_then(Value::as_str).unwrap_or("");
        let at = clock::clock(record.get("timestamp").and_then(Value::as_str).unwrap_or(""));
        // Spoken words: Codex before 0.171 wrote `transcript_segment` records, later ones write
        // a `frame` whose `voice_transcript` channel carries the same role and text.
        let spoken = match kind {
            "transcript_segment" => Some(payload),
            "frame" => payload.get("channels").and_then(|c| c.get("voice_transcript")),
            _ => None,
        };
        if let Some(spoken) = spoken.filter(|s| s.is_object()) {
            let role = spoken.get("role").and_then(Value::as_str).unwrap_or("");
            let who = if role == "user" { Who::Guest } else { Who::Trend };
            let said = spoken.get("text").and_then(Value::as_str).unwrap_or("");
            let text = said.split_whitespace().collect::<Vec<_>>().join(" ");
            if self.spoken == Some(who) && !self.lines.is_empty() {
                self.touched = true;
                let last = Arc::make_mut(&mut self.lines).last_mut().expect("not empty");
                // Masked after joining: a number may arrive in several spoken fragments.
                last.text = mask_spoken(format!("{} {}", last.text, text).trim());
            } else if !text.is_empty() {
                self.push(at, who, text);
                self.spoken = Some(who);
            }
            return;
        }
        let (who, text) = match kind {
            "message" if role == "assistant" => (Who::Codex, content_text(payload.get("content"))),
            "message" if role == "user" => {
                let text = content_text(payload.get("content"));
                if text.is_empty() || text.starts_with('<') {
                    return; // environment context, not the kiosk
                }
                (Who::Kiosk, text)
            }
            "custom_tool_call" => {
                (Who::Tool, mask_phone(py_str(payload.get("input")).trim().to_string()))
            }
            "function_call" => {
                let name = payload.get("name");
                let name =
                    if name.is_none_or(Value::is_null) { "None".into() } else { py_str(name) };
                let args = py_str(payload.get("arguments"));
                (Who::Tool, mask_phone(format!("{name} {args}")))
            }
            "custom_tool_call_output" | "function_call_output" => {
                let output = payload.get("output");
                let text = match output {
                    Some(Value::Array(_)) => content_text(output),
                    other => py_str(other),
                };
                (Who::Result, text.split_whitespace().collect::<Vec<_>>().join(" "))
            }
            _ => return,
        };
        self.push(at, who, text);
        self.spoken = None;
    }

    /// The time of the last line (a rollout file is rewritten long after, e.g. when it is
    /// unarchived, so its modification time is not the end).
    pub fn ended(&self, started: &Dt) -> Option<Dt> {
        let clock = self.last_clock.as_ref()?;
        let mut parts = clock.split(':').map(|p| p.parse::<u32>().unwrap_or(0));
        let (h, m, s) = (parts.next()?, parts.next()?, parts.next()?);
        let end = clock::at(clock::date(started), h, m, s)?;
        Some(if end < *started - Duration::minutes(1) { end + Duration::days(1) } else { end })
    }
}

fn is_clock(text: &str) -> bool {
    let b = text.as_bytes();
    b.len() == 8
        && b.iter()
            .enumerate()
            .all(|(i, c)| if i == 2 || i == 5 { *c == b':' } else { c.is_ascii_digit() })
}

/// A guest's phone number in a `kiosk_customer` call shows as its last 3 digits (2026-11-26),
/// as in `scripts/kiosk_sessions.py`: `phone: "0912 000 185"` becomes `phone: "···185"`.
fn mask_phone(text: String) -> String {
    if !text.contains("kiosk_customer") {
        return text;
    }
    let mut out = String::with_capacity(text.len());
    let mut rest = text.as_str();
    while let Some(found) = rest.find("phone") {
        let bytes = rest.as_bytes();
        let is_quote = |i: usize| i < bytes.len() && (bytes[i] == b'"' || bytes[i] == b'\'');
        let skip_spaces = |mut i: usize| {
            while i < bytes.len() && bytes[i].is_ascii_whitespace() {
                i += 1;
            }
            i
        };
        let mut i = found + "phone".len();
        if is_quote(i) {
            i += 1; // the key's closing quote
        }
        i = skip_spaces(i);
        let mut value = None;
        if i < bytes.len() && bytes[i] == b':' {
            i = skip_spaces(i + 1);
            if is_quote(i) {
                let quote = bytes[i];
                if let Some(len) = bytes[i + 1..].iter().position(|b| *b == quote) {
                    value = Some((i + 1, i + 1 + len));
                }
            }
        }
        match value {
            Some((start, end)) => {
                let digits: String =
                    rest[start..end].chars().filter(char::is_ascii_digit).collect();
                out.push_str(&rest[..start]);
                out.push_str("···");
                out.push_str(&digits[digits.len().saturating_sub(3)..]);
                rest = &rest[end..];
            }
            None => {
                out.push_str(&rest[..i]);
                rest = &rest[i..];
            }
        }
    }
    out.push_str(rest);
    out
}

/// A Vietnamese mobile number in what was said shows as its last 3 digits, as
/// `scripts/kiosk_sessions.py` `SPOKEN_PHONE` does: `(?<!\d)0[35789](?:[ .-]?\d){8}(?!\d)`.
fn mask_spoken(text: &str) -> String {
    let bytes = text.as_bytes();
    let digit = |i: usize| i < bytes.len() && bytes[i].is_ascii_digit();
    let mut out = String::with_capacity(text.len());
    let (mut copied, mut i) = (0, 0);
    while i < bytes.len() {
        let starts = bytes[i] == b'0'
            && (i == 0 || !bytes[i - 1].is_ascii_digit())
            && matches!(bytes.get(i + 1), Some(b'3' | b'5' | b'7' | b'8' | b'9'));
        if starts {
            let mut digits = vec![bytes[i], bytes[i + 1]];
            let mut j = i + 2;
            while digits.len() < 10 {
                if matches!(bytes.get(j), Some(b' ' | b'.' | b'-')) && digit(j + 1) {
                    j += 1;
                }
                if !digit(j) {
                    break;
                }
                digits.push(bytes[j]);
                j += 1;
            }
            if digits.len() == 10 && !digit(j) {
                out.push_str(&text[copied..i]);
                out.push_str("···");
                out.push_str(std::str::from_utf8(&digits[7..]).expect("ASCII digits"));
                copied = j;
                i = j;
                continue;
            }
        }
        i += 1;
    }
    out.push_str(&text[copied..]);
    out
}

/// Python's `str(value or "")` for the values a rollout carries.
fn py_str(value: Option<&Value>) -> String {
    match value {
        None | Some(Value::Null) => String::new(),
        Some(Value::String(s)) => s.clone(),
        Some(other) => other.to_string(),
    }
}

/// The texts of a message's content parts, joined.
fn content_text(content: Option<&Value>) -> String {
    let Some(Value::Array(parts)) = content else { return String::new() };
    let texts: Vec<&str> = parts
        .iter()
        .filter(|c| c.is_object())
        .map(|c| c.get("text").and_then(Value::as_str).unwrap_or(""))
        .collect();
    texts.join(" ").trim().to_string()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testutil::tempdir;
    use std::io::Write;

    fn record(timestamp: &str, payload: Value) -> String {
        format!("{}\n", serde_json::json!({"timestamp": timestamp, "payload": payload}))
    }

    fn segment(timestamp: &str, role: &str, text: &str) -> String {
        record(
            timestamp,
            serde_json::json!({"type": "transcript_segment", "role": role, "text": text}),
        )
    }

    fn read(path: &Path, tail: &mut Tail) -> bool {
        tail.update(path, &fs::metadata(path).unwrap())
    }

    #[test]
    fn spoken_words_in_a_voice_transcript_frame_are_read_like_segments() {
        let dir = tempdir("frame");
        let path = dir.join("rollout-x.jsonl");
        let frame = |at: &str, role: &str, text: &str| {
            record(
                at,
                serde_json::json!({"type": "frame", "channels": {"voice_transcript":
                    {"role": role, "text": text}}}),
            )
        };
        let mut text = String::new();
        text += &frame("2026-11-23T06:48:12Z", "user", "Một nước");
        text += &frame("2026-11-23T06:48:13Z", "user", " ép cam");
        text += &frame("2026-11-23T06:48:15Z", "assistant", " Dạ, đợi em chút ạ.");
        // a frame without a transcript channel says nothing
        text +=
            &record("2026-11-23T06:48:16Z", serde_json::json!({"type": "frame", "channels": {}}));
        fs::write(&path, text).unwrap();
        let mut tail = Tail::default();
        assert!(read(&path, &mut tail));
        let said: Vec<_> = tail.lines.iter().map(|l| (l.who, l.text.as_str())).collect();
        assert_eq!(said, [(Who::Guest, "Một nước ép cam"), (Who::Trend, "Dạ, đợi em chút ạ.")]);
        assert_eq!(tail.turns, 1);
    }

    #[test]
    fn a_phone_in_a_kiosk_customer_call_shows_only_its_last_digits() {
        let dir = tempdir("phone");
        let path = dir.join("rollout-p.jsonl");
        let mut text = String::new();
        text += &record(
            "2026-11-26T02:36:20Z",
            serde_json::json!({"type": "function_call", "name": "kiosk_customer",
                "arguments": "{\"phone\": \"0912000185\", \"action\": \"find\"}"}),
        );
        text += &record(
            "2026-11-26T02:36:21Z",
            serde_json::json!({"type": "custom_tool_call", "name": "exec",
                "input": "await tools.kiosk_customer({phone: '0912 000 185', action: 'find'})"}),
        );
        text += &record(
            "2026-11-26T02:36:22Z",
            serde_json::json!({"type": "function_call", "name": "kiosk_menu",
                "arguments": "{\"query\": \"phone 0912000185\"}"}),
        );
        fs::write(&path, text).unwrap();
        let mut tail = Tail::default();
        assert!(read(&path, &mut tail));
        let texts: Vec<_> = tail.lines.iter().map(|l| l.text.as_str()).collect();
        assert_eq!(texts[0], "kiosk_customer {\"phone\": \"···185\", \"action\": \"find\"}");
        assert_eq!(texts[1], "await tools.kiosk_customer({phone: '···185', action: 'find'})");
        // Another call keeps its other text; a mobile number in it is masked, as in Python.
        assert_eq!(texts[2], "kiosk_menu {\"query\": \"phone ···185\"}");
        assert_eq!(mask_phone("kiosk_customer {}".into()), "kiosk_customer {}");
        assert_eq!(mask_phone("kiosk_customer phone".into()), "kiosk_customer phone");
    }

    #[test]
    fn a_spoken_phone_shows_only_its_last_digits_even_across_fragments() {
        let dir = tempdir("spoken-phone");
        let path = dir.join("rollout-s.jsonl");
        let mut text = String::new();
        text += &segment("2026-11-26T02:36:20Z", "user", "Số mình là 0912");
        text += &segment("2026-11-26T02:36:21Z", "user", "000 185 nhé");
        text += &segment("2026-11-26T02:36:22Z", "assistant", "Dạ số 0912.000.185 phải không ạ?");
        text += &record(
            "2026-11-26T02:36:23Z",
            serde_json::json!({"type": "function_call_output", "output": "Hotline 0912000185"}),
        );
        text += &segment("2026-11-26T02:36:24Z", "user", "mã 09120001851 và 0912-000-185");
        fs::write(&path, text).unwrap();
        let mut tail = Tail::default();
        assert!(read(&path, &mut tail));
        let said: Vec<_> = tail.lines.iter().map(|l| (l.who, l.text.as_str())).collect();
        assert_eq!(
            said,
            [
                (Who::Guest, "Số mình là ···185 nhé"),
                (Who::Trend, "Dạ số ···185 phải không ạ?"),
                (Who::Result, "Hotline 0912000185"), // tool results keep the shop's own numbers
                (Who::Guest, "mã 09120001851 và ···185"), // a longer run is no phone number
            ]
        );
    }

    #[test]
    fn spoken_fragments_of_one_speaker_are_joined() {
        let dir = tempdir("join");
        let path = dir.join("rollout-x.jsonl");
        let mut text = String::new();
        text += &segment("2026-11-18T04:39:20Z", "user", "cho mình");
        text += &segment("2026-11-18T04:39:21Z", "user", "một  ly");
        text += &segment("2026-11-18T04:39:22Z", "assistant", "dạ");
        text += &record(
            "2026-11-18T04:39:23Z",
            serde_json::json!({"type": "function_call", "name": "menu", "arguments": "{}"}),
        );
        text += &segment("2026-11-18T04:39:24Z", "user", "cảm ơn");
        fs::write(&path, text).unwrap();
        let mut tail = Tail::default();
        assert!(read(&path, &mut tail));
        let rows: Vec<_> =
            tail.lines.iter().map(|l| (l.at.as_str(), l.who, l.text.as_str())).collect();
        assert_eq!(
            rows,
            vec![
                ("11:39:20", Who::Guest, "cho mình một ly"), // UTC+7
                ("11:39:22", Who::Trend, "dạ"),
                ("11:39:23", Who::Tool, "menu {}"),
                ("11:39:24", Who::Guest, "cảm ơn"),
            ]
        );
        assert_eq!(tail.turns, 2);
    }

    #[test]
    fn a_growing_file_is_read_by_its_new_bytes_and_keeps_a_half_written_line_back() {
        let dir = tempdir("grow");
        let path = dir.join("rollout-y.jsonl");
        let one = segment("2026-11-18T04:39:20Z", "user", "xin chào");
        let two = segment("2026-11-18T04:39:25Z", "assistant", "dạ chào anh");
        fs::write(&path, &one).unwrap();
        let mut tail = Tail::default();
        read(&path, &mut tail);
        assert_eq!(tail.lines.len(), 1);
        let (head, rest) = two.split_at(20);
        let mut file = fs::OpenOptions::new().append(true).open(&path).unwrap();
        file.write_all(head.as_bytes()).unwrap();
        read(&path, &mut tail);
        assert_eq!(tail.lines.len(), 1, "half a line is not a line");
        file.write_all(rest.as_bytes()).unwrap();
        read(&path, &mut tail);
        assert_eq!(tail.lines.len(), 2);
        assert_eq!(tail.lines[1].text, "dạ chào anh");
        // rewritten smaller: read again from the start
        fs::write(&path, &one).unwrap();
        read(&path, &mut tail);
        assert_eq!(tail.lines.len(), 1);
        assert_eq!(tail.turns, 1);
    }

    #[test]
    fn a_last_line_without_a_newline_counts_when_it_is_complete() {
        let dir = tempdir("nonl");
        let path = dir.join("rollout-z.jsonl");
        fs::write(&path, segment("2026-11-18T04:39:20Z", "user", "a").trim_end()).unwrap();
        let mut tail = Tail::default();
        read(&path, &mut tail);
        assert_eq!(tail.lines.len(), 1);
    }

    #[test]
    fn a_session_ends_at_its_last_line_not_when_its_file_was_rewritten() {
        let started =
            clock::at(chrono::NaiveDate::from_ymd_opt(2026, 11, 17).unwrap(), 23, 58, 0).unwrap();
        let mut tail = Tail::default();
        tail.push("23:58:05".into(), Who::Guest, "Cho mình".into());
        tail.push("00:01:30".into(), Who::Trend, "Dạ".into());
        let want =
            clock::at(chrono::NaiveDate::from_ymd_opt(2026, 11, 18).unwrap(), 0, 1, 30).unwrap();
        assert_eq!(tail.ended(&started), Some(want));
        assert_eq!(Tail::default().ended(&started), None);
    }

    #[test]
    fn threads_are_found_newest_first_with_their_names() {
        let home = tempdir("find");
        let day = home.join("sessions/2026/11/18");
        fs::create_dir_all(&day).unwrap();
        fs::create_dir_all(home.join("archived_sessions")).unwrap();
        fs::write(day.join("rollout-2026-11-18T09-00-00-abc.jsonl"), "").unwrap();
        fs::write(home.join("archived_sessions/rollout-2026-11-18T11-30-00-def.jsonl"), "")
            .unwrap();
        fs::write(home.join("sessions/rollout-bad.jsonl"), "").unwrap();
        fs::write(
            home.join("session_index.jsonl"),
            "{\"id\":\"abc\",\"thread_name\":\"Phiên\"}\nnot json\n",
        )
        .unwrap();
        let found = find(&home);
        let seen: Vec<_> =
            found.iter().map(|s| (s.id.as_str(), s.name.as_str(), s.archived)).collect();
        assert_eq!(seen, vec![("def", "", true), ("abc", "Phiên", false)]);
        assert_eq!(found[1].started.format("%H:%M").to_string(), "09:00");
    }
}
