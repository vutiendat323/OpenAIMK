//! The API's log: the current run's lines that carry a clock time ("… at HH:MM:SS …"), dated.
//!
//! The log has no dates. Lines are dated from the API's start record (`kiosk-api.json`, written
//! when the launcher starts it); a clock that goes back more than six hours is the next day.

use crate::clock::{self, Dt};
use chrono::Duration;
use std::fs::{self, File};
use std::io::{Read, Seek, SeekFrom};
use std::path::PathBuf;
use std::sync::Arc;

const START_LINE: &[u8] = b"Uvicorn running";
const NOISE: &[&str] = &["while the speaker was stopped; it is not played"];

pub struct ApiLog {
    path: PathBuf,
    pub start: Option<Dt>,
    pub entries: Vec<(Dt, Arc<str>)>,
    offset: u64,
    last: Option<Dt>,
    rest: Vec<u8>,
}

impl ApiLog {
    pub fn new(path: PathBuf) -> Self {
        ApiLog { path, start: None, entries: Vec::new(), offset: 0, last: None, rest: Vec::new() }
    }

    /// Reads what was added since the last call (all of the current run after a restart);
    /// true when the entries changed.
    pub fn refresh(&mut self, started: Option<Dt>) -> bool {
        let Ok(meta) = fs::metadata(&self.path) else {
            let changed = !self.entries.is_empty() || self.offset != 0;
            self.entries.clear();
            self.offset = 0;
            return changed;
        };
        let size = meta.len();
        if size < self.offset || self.offset == 0 || started != self.start {
            let Ok(data) = fs::read(&self.path) else { return false };
            let begin = memchr::memmem::rfind(&data, START_LINE)
                .map_or(0, |p| memchr::memrchr(b'\n', &data[..p]).map_or(0, |i| i + 1));
            self.start = started;
            self.entries.clear();
            self.last = None;
            self.rest.clear();
            self.feed(&data[begin..]);
            self.offset = data.len() as u64;
            return true;
        }
        if size > self.offset {
            let Ok(mut file) = File::open(&self.path) else { return false };
            if file.seek(SeekFrom::Start(self.offset)).is_err() {
                return false;
            }
            let mut chunk = Vec::new();
            if file.take(size - self.offset).read_to_end(&mut chunk).is_err() {
                return false;
            }
            self.offset += chunk.len() as u64;
            if memchr::memmem::find(&chunk, START_LINE).is_some() {
                self.offset = 0; // restarted: only the new run counts
                return self.refresh(started) || true;
            }
            let before = self.entries.len();
            self.feed(&chunk);
            return self.entries.len() != before;
        }
        false
    }

    fn feed(&mut self, chunk: &[u8]) {
        let mut data = std::mem::take(&mut self.rest);
        data.extend_from_slice(chunk);
        let mut lines: Vec<&[u8]> = data.split(|&b| b == b'\n').collect();
        let rest = lines.pop().unwrap_or_default().to_vec();
        let base = clock::date(&self.start.unwrap_or_else(clock::now));
        let mut entries = Vec::new();
        let mut last = self.last;
        for raw in lines {
            let text = String::from_utf8_lossy(raw);
            let text = text.trim_end();
            if text.is_empty()
                || text.starts_with("INFO:")
                || NOISE.iter().any(|n| text.contains(n))
            {
                continue;
            }
            if let Some((h, m, s)) = clock_in(text) {
                let day = last.map_or(base, |l| clock::date(&l));
                let Some(mut moment) = clock::at(day, h, m, s) else { continue };
                if last.is_some_and(|l| moment < l - Duration::hours(6)) {
                    moment += Duration::days(1);
                }
                last = Some(moment);
                entries.push((moment, Arc::from(text)));
            } else if let Some(l) = last {
                if text.contains("ERROR") || text.contains("Traceback") || text.contains("Error") {
                    entries.push((l, Arc::from(text)));
                }
            }
        }
        self.last = last;
        self.rest = rest;
        self.entries.extend(entries);
    }
}

fn is_word(c: char) -> bool {
    c.is_alphanumeric() || c == '_'
}

/// The first `\bat (\d{2}):(\d{2}):(\d{2})\b` in `text`.
fn clock_in(text: &str) -> Option<(u32, u32, u32)> {
    for (i, _) in text.match_indices("at ") {
        if text[..i].chars().next_back().is_some_and(is_word) {
            continue;
        }
        let tail = &text[i + 3..];
        let b = tail.as_bytes();
        if b.len() < 8 {
            continue;
        }
        let digits = |r: std::ops::Range<usize>| b[r].iter().all(u8::is_ascii_digit);
        if !(digits(0..2) && b[2] == b':' && digits(3..5) && b[5] == b':' && digits(6..8)) {
            continue;
        }
        if tail[8..].chars().next().is_some_and(is_word) {
            continue;
        }
        let n = |r: std::ops::Range<usize>| tail[r].parse::<u32>().ok();
        return Some((n(0..2)?, n(3..5)?, n(6..8)?));
    }
    None
}

/// When the launcher last started the API (its record's time), or None.
pub fn api_started(runtime: &std::path::Path) -> Option<Dt> {
    let modified = fs::metadata(runtime.join("kiosk-api.json")).ok()?.modified().ok()?;
    Some(clock::from_system(modified))
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::{NaiveDate, TimeZone};
    use std::io::Write;

    fn at(d: u32, h: u32, m: u32) -> Dt {
        clock::tz()
            .from_local_datetime(
                &NaiveDate::from_ymd_opt(2026, 11, d).unwrap().and_hms_opt(h, m, 0).unwrap(),
            )
            .unwrap()
    }

    #[test]
    fn the_api_log_keeps_only_the_current_run_and_dates_its_clock_times() {
        let dir = crate::testutil::tempdir("apilog");
        let log = dir.join("kiosk-api.log");
        fs::write(
            &log,
            "Kiosk guest session ended at 09:00:00: customer_left\n\
             INFO:     Uvicorn running on http://127.0.0.1:8080\n\
             INFO:     127.0.0.1:1 - \"GET /health HTTP/1.1\" 200 OK\n\
             Merchant checkout at 23:59:50 took 3.0 s (ok)\n\
             Trend's reply audio arrived at 23:59:51 while the speaker was stopped; it is not played\n\
             ERROR something broke\n\
             Kiosk guest session ended at 00:00:10: customer_left\n",
        )
        .unwrap();
        let mut reader = ApiLog::new(log.clone());
        let start = at(18, 23, 0);
        reader.refresh(Some(start));
        let seen: Vec<_> = reader
            .entries
            .iter()
            .map(|(t, s)| (t.format("%d %H:%M:%S").to_string(), s[..16].to_string()))
            .collect();
        assert_eq!(
            seen,
            vec![
                ("18 23:59:50".to_string(), "Merchant checkou".to_string()),
                ("18 23:59:50".to_string(), "ERROR something ".to_string()), // an undated error takes the line before's time
                ("19 00:00:10".to_string(), "Kiosk guest sess".to_string()), // the clock went back: the next day
            ]
        );
        let mut file = fs::OpenOptions::new().append(true).open(&log).unwrap();
        file.write_all(b"Kiosk guest found again as track 2 (was 1) at 00:01:00\n").unwrap();
        reader.refresh(Some(start));
        assert_eq!(reader.entries.last().unwrap().0, at(19, 0, 1));
        file.write_all(b"INFO:     Uvicorn running on http://127.0.0.1:8080\nMerchant checkout at 00:05:00 took 1.0 s (ok)\n").unwrap();
        reader.refresh(Some(start));
        let texts: Vec<_> = reader.entries.iter().map(|(_, s)| s[..17].to_string()).collect();
        assert_eq!(texts, vec!["Merchant checkout"]);
    }

    #[test]
    fn a_clock_needs_word_boundaries_and_two_digits() {
        assert_eq!(clock_in("done at 09:05:07 ok"), Some((9, 5, 7)));
        assert_eq!(clock_in("flat 09:05:07"), None);
        assert_eq!(clock_in("at 9:05:07"), None);
        assert_eq!(clock_in("at 09:05:073"), None);
        assert_eq!(clock_in("what at 1 then at 10:11:12."), Some((10, 11, 12)));
    }
}
