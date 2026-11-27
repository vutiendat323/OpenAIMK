//! Today's orders, from the kiosk's database opened read-only.

use crate::clock::{self, Dt};
use chrono::{DateTime, NaiveDate};
use rusqlite::{Connection, OpenFlags};
use serde_json::Value;
use std::path::Path;
use std::time::Duration;

#[derive(Clone, Debug, PartialEq)]
pub struct Order {
    pub created: Dt,
    pub card: Option<String>,
    pub lines: String,
    pub total: i64,
    pub paid: bool,
    pub payment: String,
    pub fulfillment: String,
    pub slug: String,
    pub print: String,
}

/// Python's `str(x)` for the JSON values an order holds; None for a missing value or null.
pub fn show(v: Option<&Value>) -> Option<String> {
    match v? {
        Value::Null => None,
        Value::String(s) => Some(s.clone()),
        Value::Bool(b) => Some(if *b { "True" } else { "False" }.into()),
        Value::Number(n) => Some(match n.as_f64() {
            Some(f) if n.is_f64() => float_repr(f),
            _ => n.to_string(),
        }),
        other => Some(other.to_string()),
    }
}

pub fn float_repr(f: f64) -> String {
    if f.fract() == 0.0 && f.abs() < 1e16 {
        format!("{f:.1}")
    } else {
        format!("{f}")
    }
}

fn nonempty(v: Option<&Value>) -> Option<String> {
    show(v).filter(|s| !s.is_empty())
}

/// The day's orders (kiosk time), newest first.
pub fn orders_on(db_path: &Path, day: NaiveDate) -> Vec<Order> {
    of_day(&all_orders(db_path), day)
}

/// The orders of one day (kiosk time) among `orders`, in their order.
pub fn of_day(orders: &[Order], day: NaiveDate) -> Vec<Order> {
    orders.iter().filter(|o| clock::date(&o.created) == day).cloned().collect()
}

/// Every order in the database, newest first.
pub fn all_orders(db_path: &Path) -> Vec<Order> {
    if !db_path.exists() {
        return Vec::new();
    }
    let Ok(db) = Connection::open_with_flags(
        db_path,
        OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX,
    ) else {
        return Vec::new();
    };
    let _ = db.busy_timeout(Duration::from_secs(1));
    let Ok(mut statement) = db.prepare(
        "SELECT o.id, o.data, p.state, p.error FROM orders o \
         LEFT JOIN print_jobs p ON p.order_id = o.id \
         ORDER BY json_extract(o.data,'$.created_at') DESC",
    ) else {
        return Vec::new();
    };
    let Ok(rows) = statement.query_map([], |r| {
        Ok((r.get::<_, String>(1)?, r.get::<_, Option<String>>(2)?, r.get::<_, Option<String>>(3)?))
    }) else {
        return Vec::new();
    };
    let mut found = Vec::new();
    for (data, state, error) in rows.flatten() {
        let Ok(order) = serde_json::from_str::<Value>(&data) else { continue };
        let Some(created) = order.get("created_at").and_then(Value::as_str) else { continue };
        let Ok(created) = DateTime::parse_from_rfc3339(created) else { continue };
        let created = created.with_timezone(&clock::tz());
        let payment = order.get("payment").filter(|p| p.is_object());
        let lines = order
            .get("lines")
            .and_then(Value::as_array)
            .map(|lines| {
                lines
                    .iter()
                    .map(|l| {
                        format!(
                            "{}x {}",
                            show(l.get("quantity")).unwrap_or_else(|| "1".into()),
                            show(l.get("name")).unwrap_or_else(|| "?".into())
                        )
                    })
                    .collect::<Vec<_>>()
                    .join(", ")
            })
            .unwrap_or_default();
        let total = order
            .get("total_vnd")
            .and_then(|t| t.as_i64().or_else(|| t.as_f64().map(|f| f as i64)))
            .unwrap_or(0);
        let payment_status = order.get("payment_status");
        let fulfillment = show(order.get("fulfillment")).unwrap_or_default();
        found.push(Order {
            created,
            card: show(order.get("vibrating_card")),
            lines,
            total,
            paid: payment_status.and_then(Value::as_str) == Some("paid"),
            payment: nonempty(payment.and_then(|p| p.get("status")))
                .or_else(|| nonempty(payment_status))
                .unwrap_or_else(|| "?".into()),
            fulfillment: match fulfillment.as_str() {
                "takeaway" => "mang đi".into(),
                "at_table" => "tại quán".into(),
                _ => fulfillment,
            },
            slug: nonempty(order.get("merchant").and_then(|m| m.get("order_slug")))
                .unwrap_or_default(),
            print: match state.filter(|s| !s.is_empty()) {
                Some(s) => match error.filter(|e| !e.is_empty()) {
                    Some(e) => format!("{s} {e}"),
                    None => s,
                },
                None => String::new(),
            },
        });
    }
    found
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testutil::tempdir;

    #[test]
    fn orders_are_today_only_with_payment_and_print_state() {
        let dir = tempdir("orders");
        let path = dir.join("trendcoffee.db");
        let db = Connection::open(&path).unwrap();
        db.execute_batch(
            "CREATE TABLE orders (id TEXT PRIMARY KEY, quote TEXT, session TEXT, data TEXT);
             CREATE TABLE print_jobs (order_id TEXT PRIMARY KEY, merchant_order_id TEXT, state TEXT, error TEXT);",
        )
        .unwrap();
        let order = |id: &str, created: &str, paid: bool| {
            let data = serde_json::json!({
                "created_at": created, "vibrating_card": 9,
                "lines": [{"quantity": 1, "name": "Cold Brew Original"}],
                "total_vnd": 52000,
                "payment_status": if paid { "paid" } else { "unverified" },
                "payment": {"status": if paid { "paid" } else { "pending" }},
                "fulfillment": "at_table", "merchant": {"order_slug": "6904b0fb53"},
            });
            db.execute("INSERT INTO orders (id, data) VALUES (?1, ?2)", [id, &data.to_string()])
                .unwrap();
        };
        order("a", "2026-11-18T04:39:20+00:00", true); // 11:39 in Vietnam
        order("b", "2026-11-17T16:59:00+00:00", false); // 23:59 the day before
        db.execute("INSERT INTO print_jobs VALUES ('a', '6904b0fb53', 'completed', '')", [])
            .unwrap();
        drop(db);
        let found = orders_on(&path, NaiveDate::from_ymd_opt(2026, 11, 18).unwrap());
        assert_eq!(found.len(), 1);
        assert_eq!(found[0].created.format("%H:%M:%S").to_string(), "11:39:20");
        assert_eq!(
            (found[0].card.as_deref(), found[0].paid, found[0].print.as_str()),
            (Some("9"), true, "completed")
        );
        assert_eq!(found[0].fulfillment, "tại quán");
        assert_eq!(crate::text::money(found[0].total), "52.000");
        assert_eq!(found[0].lines, "1x Cold Brew Original");
    }

    #[test]
    fn a_missing_database_has_no_orders() {
        assert!(orders_on(
            Path::new("/nonexistent/x.db"),
            NaiveDate::from_ymd_opt(2026, 11, 18).unwrap()
        )
        .is_empty());
    }
}
