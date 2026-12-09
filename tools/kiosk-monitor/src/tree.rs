//! The session list as a tree: month, week (ISO, Monday first) and day, each with what happened in
//! it. The sessions come newest first, so a group's sessions are next to each other and one pass
//! builds the tree. A group that is closed hides everything under it.

use crate::clock::{self, Dt};
use crate::model::{holds, Row};
use crate::orders::Order;
use chrono::{Datelike, NaiveDate};
use std::collections::HashMap;

/// What happened in a group.
#[derive(Clone, Copy, Default, Debug, PartialEq, Eq)]
pub struct Stats {
    pub sessions: usize,
    /// Sessions where the guest said something.
    pub chats: usize,
    pub orders: usize,
    /// Orders the shop confirmed as paid.
    pub paid: usize,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Level {
    Month,
    Week,
    Day,
}

#[derive(Clone, Debug)]
pub struct Group {
    /// Unique and the same on every build: "2026-11", "2026-11/W48", "2026-11-30".
    pub key: String,
    pub level: Level,
    /// Any day of the group, for its label.
    pub date: NaiveDate,
    pub stats: Stats,
    pub open: bool,
}

#[derive(Clone, Debug)]
pub enum Entry {
    Group(Group),
    /// A session: its index in the data's rows.
    Row(usize),
}

/// The keys of the month, the week (in that month) and the day a moment falls in.
pub fn keys(at: &Dt) -> [String; 3] {
    let date = clock::date(at);
    let month = format!("{:04}-{:02}", date.year(), date.month());
    let week = format!("{month}/W{:02}", date.iso_week().week());
    [month, week, date.to_string()]
}

/// The tree of `shown` (indexes into `rows`, newest first). The newest month, week and day are
/// open unless `folds` says otherwise; `all_open` opens every group (a filter's matches).
/// With `by_session`, a group's orders are those of its sessions; otherwise every order made
/// in its period, even one made without a voice session.
pub fn build(
    rows: &[Row],
    shown: &[usize],
    orders: &[Order],
    by_session: bool,
    folds: &HashMap<String, bool>,
    all_open: bool,
) -> Vec<Entry> {
    let mut period: HashMap<String, (usize, usize)> = HashMap::new();
    if !by_session {
        for order in orders {
            for key in keys(&order.created) {
                let (all, paid) = period.entry(key).or_default();
                *all += 1;
                *paid += usize::from(order.paid);
            }
        }
    }
    let mut entries: Vec<Entry> = Vec::new();
    // the open group of each level, as an index into `entries`
    let mut current: [Option<usize>; 3] = [None; 3];
    let levels = [Level::Month, Level::Week, Level::Day];
    for &i in shown {
        let row = &rows[i];
        let date = clock::date(&row.session.started);
        let names = keys(&row.session.started);
        for level in 0..3 {
            let same = current[level]
                .is_some_and(|at| matches!(&entries[at], Entry::Group(g) if g.key == names[level]));
            if same {
                continue;
            }
            // a new group; the ones under it start over too
            let first =
                !entries.iter().any(|e| matches!(e, Entry::Group(g) if g.level == levels[level]));
            let open = all_open || folds.get(&names[level]).copied().unwrap_or(first);
            let stats = match period.get(&names[level]) {
                Some(&(orders, paid)) => Stats { orders, paid, ..Stats::default() },
                None => Stats::default(),
            };
            current[level] = Some(entries.len());
            entries.push(Entry::Group(Group {
                key: names[level].clone(),
                level: levels[level],
                date,
                stats,
                open,
            }));
            current[level + 1..].fill(None);
        }
        let (mut made, mut paid) = (0, 0);
        if by_session {
            for order in orders.iter().filter(|o| holds(row, &o.created)) {
                made += 1;
                paid += usize::from(order.paid);
            }
        }
        for at in current.into_iter().flatten() {
            if let Entry::Group(g) = &mut entries[at] {
                g.stats.sessions += 1;
                g.stats.chats += usize::from(row.turns > 0);
                g.stats.orders += made;
                g.stats.paid += paid;
            }
        }
        entries.push(Entry::Row(i));
    }
    hide_closed(entries)
}

/// Drops what lies under a closed group.
fn hide_closed(entries: Vec<Entry>) -> Vec<Entry> {
    let mut open = [true; 3];
    let mut kept = Vec::with_capacity(entries.len());
    for entry in entries {
        let shown = match &entry {
            Entry::Group(g) => {
                let level = g.level as usize;
                let above = open[..level].iter().all(|&o| o);
                open[level] = g.open;
                above
            }
            Entry::Row(_) => open.iter().all(|&o| o),
        };
        if shown {
            kept.push(entry);
        }
    }
    kept
}

/// Opens the groups a session is under, so that it can be seen.
pub fn reveal(folds: &mut HashMap<String, bool>, started: &Dt) {
    for key in keys(started) {
        folds.insert(key, true);
    }
}

/// The group a line belongs to one level up: the day of a session, the week of a day, the month
/// of a week. None for a month.
pub fn parent(entries: &[Entry], line: usize) -> Option<usize> {
    let above = match entries.get(line)? {
        Entry::Row(_) => 3,
        Entry::Group(g) => g.level as usize,
    };
    if above == 0 {
        return None;
    }
    entries[..line]
        .iter()
        .rposition(|e| matches!(e, Entry::Group(g) if (g.level as usize) + 1 == above))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sessions::Session;
    use chrono::Duration;
    use std::path::PathBuf;
    use std::sync::Arc;

    fn at(day: u32, month: u32, hour: u32) -> Dt {
        clock::at(NaiveDate::from_ymd_opt(2026, month, day).unwrap(), hour, 0, 0).unwrap()
    }

    fn row(n: usize, started: Dt, turns: usize) -> Row {
        Row {
            generation: 0,
            session: Arc::new(Session {
                id: format!("s{n}"),
                name: String::new(),
                started,
                path: PathBuf::new(),
                archived: true,
            }),
            ended: started + Duration::seconds(60),
            turns,
            live: false,
            lines: Arc::new(Vec::new()),
        }
    }

    fn order(created: Dt, paid: bool) -> Order {
        Order {
            created,
            card: None,
            lines: String::new(),
            total: 40_000,
            paid,
            payment: String::new(),
            fulfillment: String::new(),
            slug: String::new(),
            print: String::new(),
        }
    }

    /// 1 Dec (Tue) twice, 30 Nov (Mon) once, 29 Nov (Sun, the week before) once, 5 Oct once.
    fn sessions() -> Vec<Row> {
        vec![
            row(0, at(1, 12, 10), 3),
            row(1, at(1, 12, 9), 0),
            row(2, at(30, 11, 18), 2),
            row(3, at(29, 11, 8), 0),
            row(4, at(5, 10, 8), 1),
        ]
    }

    fn all(rows: &[Row]) -> Vec<usize> {
        (0..rows.len()).collect()
    }

    fn group(entries: &[Entry], key: &str) -> Group {
        entries
            .iter()
            .find_map(|e| match e {
                Entry::Group(g) if g.key == key => Some(g.clone()),
                _ => None,
            })
            .unwrap_or_else(|| panic!("no group {key}"))
    }

    #[test]
    fn months_weeks_and_days_nest_and_only_the_newest_path_is_open() {
        let rows = sessions();
        let entries = build(&rows, &all(&rows), &[], true, &HashMap::new(), false);
        let shape: Vec<String> = entries
            .iter()
            .map(|e| match e {
                Entry::Group(g) => g.key.clone(),
                Entry::Row(i) => format!("row{i}"),
            })
            .collect();
        assert_eq!(
            shape,
            [
                "2026-12",
                "2026-12/W49",
                "2026-12-01",
                "row0",
                "row1",    // newest path: open
                "2026-11", // closed
                "2026-10", // closed
            ]
        );
    }

    #[test]
    fn a_group_adds_up_its_sessions_with_a_chat_and_its_orders() {
        let rows = sessions();
        let orders =
            [order(at(1, 12, 10), true), order(at(1, 12, 10), false), order(at(30, 11, 18), true)];
        let mut open = HashMap::new();
        open.insert("2026-11".to_string(), true);
        let entries = build(&rows, &all(&rows), &orders, true, &open, false);
        let dec = group(&entries, "2026-12");
        assert_eq!(dec.stats, Stats { sessions: 2, chats: 1, orders: 2, paid: 1 });
        let nov = group(&entries, "2026-11");
        assert_eq!(nov.stats, Stats { sessions: 2, chats: 1, orders: 1, paid: 1 });
        // 30 Nov (Monday) and 29 Nov (Sunday) are in different weeks
        assert_eq!(group(&entries, "2026-11/W49").stats.sessions, 1);
        assert_eq!(group(&entries, "2026-11/W48").stats.sessions, 1);
    }

    #[test]
    fn without_a_filter_every_order_of_the_period_counts_even_without_a_session() {
        let rows = sessions();
        let orders = [order(at(2, 12, 15), true), order(at(1, 12, 10), false)];
        let entries = build(&rows, &all(&rows), &orders, false, &HashMap::new(), false);
        assert_eq!(group(&entries, "2026-12").stats.orders, 2);
        assert_eq!(group(&entries, "2026-12").stats.paid, 1);
        assert_eq!(group(&entries, "2026-12-01").stats.orders, 1);
    }

    #[test]
    fn a_fold_overrides_the_default_and_a_filter_opens_everything() {
        let rows = sessions();
        let mut folds = HashMap::new();
        folds.insert("2026-12".to_string(), false);
        let entries = build(&rows, &all(&rows), &[], true, &folds, false);
        assert_eq!(
            entries.len(),
            3,
            "December closed hides its week, day and sessions: {entries:?}"
        );
        let entries = build(&rows, &all(&rows), &[], true, &folds, true);
        assert_eq!(entries.len(), 16, "{entries:?}");
        assert!(entries.iter().all(|e| !matches!(e, Entry::Group(g) if !g.open)));
    }

    #[test]
    fn revealing_a_session_opens_the_groups_over_it() {
        let rows = sessions();
        let mut folds = HashMap::new();
        reveal(&mut folds, &rows[4].session.started);
        let entries = build(&rows, &all(&rows), &[], true, &folds, false);
        assert!(entries.iter().any(|e| matches!(e, Entry::Row(4))));
    }

    #[test]
    fn the_parent_of_a_line_is_the_group_one_level_up() {
        let rows = sessions();
        let entries = build(&rows, &all(&rows), &[], true, &HashMap::new(), false);
        assert_eq!(parent(&entries, 3), Some(2)); // session -> day
        assert_eq!(parent(&entries, 2), Some(1)); // day -> week
        assert_eq!(parent(&entries, 1), Some(0)); // week -> month
        assert_eq!(parent(&entries, 0), None);
    }
}
