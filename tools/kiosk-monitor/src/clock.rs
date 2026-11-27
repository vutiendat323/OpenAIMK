//! The kiosk's time: Vietnam, a fixed UTC+7 (no daylight saving).

use chrono::{DateTime, FixedOffset, NaiveDate, TimeZone, Utc};

pub type Dt = DateTime<FixedOffset>;

pub fn tz() -> FixedOffset {
    FixedOffset::east_opt(7 * 3600).expect("UTC+7")
}

pub fn now() -> Dt {
    Utc::now().with_timezone(&tz())
}

/// From Unix seconds (fractions kept to the microsecond).
pub fn from_unix(secs: f64) -> Option<Dt> {
    let whole = secs.floor();
    let nanos = ((secs - whole) * 1e9) as u32;
    DateTime::from_timestamp(whole as i64, nanos.min(999_999_999)).map(|t| t.with_timezone(&tz()))
}

pub fn from_system(t: std::time::SystemTime) -> Dt {
    DateTime::<Utc>::from(t).with_timezone(&tz())
}

/// `date` at h:m:s kiosk time, or None when the numbers are not a time.
pub fn at(date: NaiveDate, h: u32, m: u32, s: u32) -> Option<Dt> {
    tz().from_local_datetime(&date.and_hms_opt(h, m, s)?).single()
}

pub fn hms(t: &Dt) -> String {
    t.format("%H:%M:%S").to_string()
}

/// HH:MM:SS of an ISO timestamp in kiosk time ("--:--:--" when it is not one).
pub fn clock(timestamp: &str) -> String {
    DateTime::parse_from_rfc3339(timestamp)
        .map(|t| hms(&t.with_timezone(&tz())))
        .unwrap_or_else(|_| "--:--:--".to_string())
}

pub fn date(t: &Dt) -> NaiveDate {
    t.date_naive()
}
