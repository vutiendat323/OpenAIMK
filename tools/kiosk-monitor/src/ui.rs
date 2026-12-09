//! The screen and the keys, laid out like btop: boxes with titles, each of them a pane that takes
//! the keys and the mouse on its own. Redraws only when something happened (a key, the mouse, new
//! data, a camera reading, the clock's second); the lines of the long panes are kept until the
//! data, the session, the width or the language changes.
//!
//! The panes are Sessions (1), Conversation (2), API log (3), Voice gate (4), Orders (5) and
//! Camera (6). A pane shows a short form of its content in the dashboard and the full text of the
//! old tabs when it is zoomed (`z`); on a small terminal only the focused pane is shown, zoomed.

use crate::clip;
use crate::gpu::Gpu;
use crate::lang;
use crate::model::{span, Data, Msg, PresenceData};
use crate::orders::{of_day, Order};
use crate::sessions::Who;
use crate::text::{cut_cells, find_cells, fit, fold, width, word_cells};
use crate::tree::{self, Entry, Level};
use crate::view::{self, Out, Style};
use chrono::{Datelike, NaiveDate};
use ratatui::buffer::Buffer;
use ratatui::crossterm::event::{
    Event, KeyCode, KeyEvent, KeyEventKind, KeyModifiers, MouseButton, MouseEvent, MouseEventKind,
};
use ratatui::layout::{Constraint, Layout, Rect};
use ratatui::style::{Color, Modifier, Style as Paint};
use ratatui::text::{Line, Span};
use ratatui::widgets::{Block, BorderType, Widget};
use ratatui::{DefaultTerminal, Frame};
use std::borrow::Cow;
use std::collections::HashMap;
use std::path::PathBuf;
use std::rc::Rc;
use std::sync::mpsc::{Receiver, RecvTimeoutError, Sender};
use std::sync::Arc;
use std::time::{Duration, Instant};

const NOTICE: Duration = Duration::from_secs(3);
const WHEEL: usize = 3;
/// The dashboard needs this much room; a smaller terminal shows one pane at a time.
const DASHBOARD: (u16, u16) = (100, 30);

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Pane {
    Sessions,
    Chat,
    Log,
    Gate,
    Orders,
    Camera,
}

const PANES: [Pane; 6] =
    [Pane::Sessions, Pane::Chat, Pane::Log, Pane::Gate, Pane::Orders, Pane::Camera];

impl Pane {
    fn index(self) -> usize {
        self as usize
    }

    fn title(self) -> &'static str {
        match self {
            Pane::Sessions => t!("Phiên", "Sessions"),
            Pane::Chat => t!("Hội thoại", "Conversation"),
            Pane::Log => "Log API",
            Pane::Gate => "Voice gate",
            Pane::Orders => t!("Đơn hôm nay", "Orders today"),
            Pane::Camera => "Camera",
        }
    }

    /// The old tab whose text this pane shows when zoomed.
    fn tab(self, talk: Talk) -> usize {
        match self {
            Pane::Sessions | Pane::Chat => usize::from(talk == Talk::Full),
            Pane::Log => 2,
            Pane::Gate => 3,
            Pane::Orders => 4,
            Pane::Camera => 5,
        }
    }

    /// New lines come at the end, so a live view stays at the end.
    fn sticks(self) -> bool {
        matches!(self, Pane::Chat | Pane::Log)
    }
}

fn paint(style: Style) -> Paint {
    let base = Paint::default();
    match style {
        Style::Plain => base,
        Style::Dim => base.add_modifier(Modifier::DIM),
        Style::Title => base.add_modifier(Modifier::BOLD),
        Style::Guest => base.fg(Color::Cyan),
        Style::Trend | Style::Good => base.fg(Color::Green),
        Style::Codex => base.fg(Color::Yellow),
        Style::Tool => base.fg(Color::Magenta),
        Style::Bad => base.fg(Color::Red),
    }
}

fn head() -> Paint {
    Paint::default().fg(Color::Black).bg(Color::Cyan).add_modifier(Modifier::BOLD)
}

/// The chosen lines of a pane.
fn chosen() -> Paint {
    Paint::default().bg(Color::Indexed(24))
}

/// The places a pane's search found.
fn found() -> Paint {
    Paint::default().bg(Color::Yellow).fg(Color::Black).remove_modifier(Modifier::DIM)
}

/// The selected session while another pane has the keys.
fn resting() -> Paint {
    Paint::default().bg(Color::Indexed(238)).add_modifier(Modifier::BOLD)
}

fn put(buf: &mut Buffer, x: usize, y: usize, text: &str, cells: usize, paint: Paint) {
    if cells > 0 {
        buf.set_stringn(x as u16, y as u16, fit(text, cells), cells, paint);
    }
}

fn contains(rect: Rect, column: u16, row: u16) -> bool {
    column >= rect.x && column < rect.x + rect.width && row >= rect.y && row < rect.y + rect.height
}

fn keys(focus: Pane, filtering: bool) -> &'static str {
    if !filtering && focus == Pane::Orders {
        return if lang::english() {
            "j/k order · [ ] older/newer day · t today · / find (/20/11 Enter goes to that day) · Enter open its session · click selects its session · y copy · z zoom · Esc back · l language · q quit"
        } else {
            "j/k đơn · [ ] ngày trước/sau · t hôm nay · / tìm (/20/11 Enter đến ngày đó) · Enter mở phiên của đơn · bấm chọn phiên · y chép · z phóng to · Esc về · l ngôn ngữ · q thoát"
        };
    }
    match (filtering, focus == Pane::Sessions, lang::english()) {
        (true, _, false) => "gõ để lọc phiên (không dấu cũng được) · Enter giữ bộ lọc · Esc xóa",
        (true, _, true) => "type to filter sessions (accents optional) · Enter keeps · Esc clears",
        (_, true, false) => "j/k phiên · ←/→ đóng/mở nhóm · Enter xem hội thoại · t cây/phẳng · / lọc · Tab, 1-6 khung · z phóng to · c kiểu hội thoại · f theo dõi · l ngôn ngữ · q thoát",
        (_, true, true) => "j/k session · ←/→ close/open group · Enter open conversation · t tree/flat · / filter · Tab, 1-6 pane · z zoom · c conversation view · f follow · l language · q quit",
        (_, false, false) => "j/k dòng · / tìm trong khung · n/N kết quả · PgUp/PgDn · v chọn · y chép · Y chép hết · z phóng to · Esc về danh sách phiên · Tab, 1-6 khung · l ngôn ngữ · q thoát",
        (_, false, true) => "j/k line · / find in pane · n/N match · PgUp/PgDn · v select · y copy · Y copy all · z zoom · Esc back to sessions · Tab, 1-6 pane · l language · q quit",
    }
}

fn find_keys() -> &'static str {
    t!(
        "gõ để tìm trong khung này (không dấu cũng được) · ↑/↓ kết quả · Enter giữ · Esc bỏ",
        "type to find in this pane (accents optional) · ↑/↓ match · Enter keeps · Esc clears"
    )
}

/// The cells of the orders box, from its left edge, that step a day back and on.
const DAY_BACK: std::ops::RangeInclusive<u16> = 3..=4;
const DAY_ON: std::ops::RangeInclusive<u16> = 5..=7;

/// A group of the tree: the arrow, what it is, and what happened in it, flush right
/// ("▾ 11/2026   1074p 310h 52đ 47✓"; the units are in the heading of the list).
fn group_line(group: &tree::Group, cells: usize) -> String {
    let date = group.date;
    let (indent, name) = match group.level {
        Level::Month => (0, date.format("%m/%Y").to_string()),
        Level::Week => (2, format!("{} {}", t!("Tuần", "Week"), date.iso_week().week())),
        Level::Day => (4, format!("{} {}", date.format("%d/%m"), weekday(date))),
    };
    let arrow = if group.open { '▾' } else { '▸' };
    let stats = tree::Stats { ..group.stats };
    let sums = format!(
        "{}{} {}{} {}{} {}✓",
        stats.sessions,
        t!("p", "s"),
        stats.chats,
        t!("h", "c"),
        stats.orders,
        t!("đ", "o"),
        stats.paid
    );
    let left = format!("{}{arrow} {name}", " ".repeat(indent));
    let gap = cells.saturating_sub(width(&left) + width(&sums)).max(1);
    format!("{left}{}{sums}", " ".repeat(gap))
}

fn weekday(date: NaiveDate) -> &'static str {
    use chrono::Weekday::*;
    match (date.weekday(), lang::english()) {
        (Mon, false) => "T2",
        (Tue, false) => "T3",
        (Wed, false) => "T4",
        (Thu, false) => "T5",
        (Fri, false) => "T6",
        (Sat, false) => "T7",
        (Sun, false) => "CN",
        (Mon, true) => "Mon",
        (Tue, true) => "Tue",
        (Wed, true) => "Wed",
        (Thu, true) => "Thu",
        (Fri, true) => "Fri",
        (Sat, true) => "Sat",
        (Sun, true) => "Sun",
    }
}

/// A session of the list: its start, length, what the guest said times and its orders. In the tree
/// the day is above it, so only the time shows.
fn session_line(row: &crate::model::Row, orders: usize, tree: bool) -> String {
    let (minutes, seconds) = span(row);
    let dot = if row.live { '●' } else { ' ' };
    if tree {
        format!(
            "{dot}     {} {minutes:>2}:{seconds:02} {:>2} {} {orders} {}",
            row.session.started.format("%H:%M"),
            row.turns,
            t!("lượt", "turns"),
            t!("đơn", "ord")
        )
    } else {
        format!(
            "{dot} {:<11} {minutes:>2}:{seconds:02} {:>5} {:>3}",
            row.session.started.format("%d/%m %H:%M"),
            row.turns,
            orders
        )
    }
}

/// Where everything is on the screen.
#[derive(Default, Clone)]
struct Frames {
    title: Rect,
    services: Rect,
    keys: Rect,
    lang: Rect,
    panes: [Rect; 6],
}

fn frames(area: Rect, zoomed: Option<Pane>) -> Frames {
    let [title, _alert, middle, keys] = Layout::vertical([
        Constraint::Length(1),
        Constraint::Length(1),
        Constraint::Fill(1),
        Constraint::Length(1),
    ])
    .areas(area);
    let mut frames = Frames {
        title,
        keys,
        lang: Rect::new(title.x + title.width.saturating_sub(4), title.y, 4.min(title.width), 1),
        ..Frames::default()
    };
    if let Some(pane) = zoomed {
        frames.panes[pane.index()] = middle;
        return frames;
    }
    let [top, main, bottom] =
        Layout::vertical([Constraint::Length(6), Constraint::Fill(3), Constraint::Fill(2)])
            .areas(middle);
    // The services are a narrow box, with the API log beside it; the camera is in the bottom row.
    let [services, log] =
        Layout::horizontal([Constraint::Length(36.min(top.width / 3)), Constraint::Fill(1)])
            .areas(top);
    let [sessions, chat] =
        Layout::horizontal([Constraint::Length(34.min(main.width / 3)), Constraint::Fill(1)])
            .areas(main);
    let [orders, camera, gate] = Layout::horizontal([
        Constraint::Percentage(30),
        Constraint::Percentage(30),
        Constraint::Fill(1),
    ])
    .areas(bottom);
    frames.services = services;
    frames.panes = [sessions, chat, log, gate, orders, camera];
    frames
}

/// A place in a pane's text: a line and a cell in it.
#[derive(Default, Clone, Copy, PartialEq, Eq, Debug)]
struct Pos {
    line: usize,
    col: usize,
}

/// One pane's own scrolling, cursor and selection. The mouse selects characters (a drag), a word
/// (a double click) or a line (a triple click); the keys select whole lines.
#[derive(Default, Clone)]
struct View {
    scroll: usize,
    /// The line of the cursor, and the cell the pointer is on (when it is the mouse that chooses).
    cursor: usize,
    cursor_col: usize,
    anchor: Option<Pos>,
    /// The selection takes whole lines.
    whole: bool,
    dragging: bool,
    /// The cursor moved by a key: the next draw scrolls it into view.
    reveal: bool,
    bottom: usize,
    /// The text area and the lines in it, from the last draw.
    inner: Rect,
    shown: Rc<Out>,
    /// What this pane is searched for, the lines that have it (and the search they are for),
    /// and the jump the next draw makes.
    find: String,
    hits: Vec<usize>,
    hits_for: String,
    seek: Option<Seek>,
}

/// A jump to a found line: the next one below or above `from` (`from` itself counts too while
/// the search is being typed), going round at the ends.
#[derive(Clone, Copy)]
struct Seek {
    from: usize,
    down: bool,
    inclusive: bool,
}

impl View {
    /// Brings `hits` up to date with `lines` and makes the pending jump.
    fn search(&mut self, lines: &Rc<Out>) {
        if self.hits_for != self.find || !Rc::ptr_eq(&self.shown, lines) {
            let needle = fold(&self.find);
            self.hits = match needle.is_empty() {
                true => Vec::new(),
                false => {
                    (0..lines.len()).filter(|&i| fold(&lines[i].0).contains(&needle)).collect()
                }
            };
            self.hits_for = self.find.clone();
        }
        let Some(Seek { from, down, inclusive }) = self.seek.take() else { return };
        let here = |l: &&usize| inclusive && **l == from;
        let next = if down {
            self.hits.iter().find(|l| **l > from || here(l)).or(self.hits.first())
        } else {
            self.hits.iter().rev().find(|l| **l < from || here(l)).or(self.hits.last())
        };
        match next {
            Some(&line) => self.cursor = line,
            None if inclusive => self.cursor = from, // nothing yet: stay where the search began
            None => return,
        }
        self.reveal = true;
        if !self.whole {
            self.anchor = None;
        }
    }

    /// The pane's title while it is searched: the words and which match the cursor is on.
    fn find_label(&self) -> String {
        let count = match self.hits.iter().position(|&l| l == self.cursor) {
            _ if self.find.is_empty() => String::new(),
            _ if self.hits.is_empty() => t!("không thấy", "no match").into(),
            Some(at) => format!("{}/{}", at + 1, self.hits.len()),
            None => t!(format!("{} dòng", self.hits.len()), format!("{} lines", self.hits.len())),
        };
        format!("/{}  {count}", self.find)
    }

    /// The two ends of the selection, first to last.
    fn selection(&self) -> Option<(Pos, Pos)> {
        let a = self.anchor?;
        let b = Pos { line: self.cursor, col: self.cursor_col };
        Some(if (a.line, a.col) <= (b.line, b.col) { (a, b) } else { (b, a) })
    }

    /// The cells `from..to` of line `line` that are chosen, if any (`cells` is the line's width).
    fn chosen_in(&self, line: usize, cells: usize) -> Option<(usize, usize)> {
        let (a, b) = self.selection()?;
        if line < a.line || line > b.line {
            return None;
        }
        if self.whole {
            return Some((0, cells));
        }
        let from = if line == a.line { a.col } else { 0 };
        let to = if line == b.line { b.col + 1 } else { cells };
        Some((from.min(cells), to.min(cells)))
    }

    /// The text of the selection.
    fn text(&self) -> Option<String> {
        let (a, b) = self.selection()?;
        let lines = self.shown.get(a.line..=b.line.min(self.shown.len().saturating_sub(1)))?;
        let mut parts = Vec::new();
        for (n, (text, _)) in lines.iter().enumerate() {
            let line = a.line + n;
            let part = match self.chosen_in(line, width(text)) {
                Some((from, to)) if !self.whole => cut_cells(text, from, to),
                _ => text.clone(),
            };
            parts.push(part.trim_end().to_string());
        }
        Some(parts.join("\n"))
    }

    fn reset(&mut self) {
        self.scroll = 0;
        self.cursor = 0;
        self.cursor_col = 0;
        self.anchor = None;
        self.whole = false;
        self.dragging = false;
    }
}

/// The conversation pane's views: everything around the talk (the default), only the chat, or
/// the old full text.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Talk {
    Detail,
    Chat,
    Full,
}

impl Talk {
    fn next(self) -> Talk {
        match self {
            Talk::Detail => Talk::Chat,
            Talk::Chat => Talk::Full,
            Talk::Full => Talk::Detail,
        }
    }

    fn name(self) -> &'static str {
        match self {
            Talk::Detail => t!("Chi tiết", "Detail"),
            Talk::Chat => "Chat",
            Talk::Full => t!("Đầy đủ", "Full"),
        }
    }
}

type Key = (bool, usize, Option<String>, usize, usize, u64, bool);

pub struct App {
    runtime: PathBuf,
    data: Arc<Data>,
    presence: Arc<PresenceData>,
    focus: Pane,
    zoom: bool,
    /// How the conversation pane shows a session.
    talk: Talk,
    selected: Option<String>,
    /// The list is a tree of months, weeks and days (`t` switches to the flat list).
    tree: bool,
    /// The groups the guest opened (true) or closed (false); the others keep their default.
    folds: HashMap<String, bool>,
    folds_rev: u64,
    /// The group the cursor is on, when it is not on a session (the panes keep the last session).
    on_group: Option<String>,
    listed: Option<(String, u64, Rc<Vec<Entry>>)>,
    follow: bool,
    filter: String,
    filtering: bool,
    matches: Option<(String, u64, Rc<Vec<usize>>)>,
    /// The pane whose search is being typed, the line it began on, and the pane whose search
    /// stopped the live view (clearing it goes live again).
    finding: Option<Pane>,
    /// The day the orders pane shows (None: today).
    day: Option<NaiveDate>,
    find_from: usize,
    resume: Option<Pane>,
    views: [View; 6],
    cache: [Option<(Key, Rc<Out>)>; 6],
    frames: Frames,
    dashboard: bool,
    list_top: usize,
    wake: Sender<()>,
    notice: Option<(String, Instant)>,
    /// The last click (when, where) and how many in a row, to tell a double and a triple click.
    click: Option<(Instant, Pane, usize, usize)>,
    clicks: u8,
    copier: fn(&str) -> &'static str,
}

impl App {
    pub fn new(runtime: PathBuf, wake: Sender<()>) -> App {
        App {
            runtime,
            data: Arc::new(Data::empty()),
            presence: Arc::new(PresenceData::default()),
            focus: Pane::Sessions,
            zoom: false,
            talk: Talk::Detail,
            selected: None,
            tree: true,
            folds: HashMap::new(),
            folds_rev: 0,
            on_group: None,
            listed: None,
            follow: true,
            filter: String::new(),
            filtering: false,
            matches: None,
            finding: None,
            day: None,
            find_from: 0,
            resume: None,
            views: Default::default(),
            cache: Default::default(),
            frames: Frames::default(),
            dashboard: true,
            list_top: 0,
            wake,
            notice: None,
            click: None,
            clicks: 0,
            copier: clip::copy,
        }
    }

    // --- the session list and its filter -------------------------------------------------------

    /// The rows (indexes into the data) that pass the filter, newest first.
    fn visible(&mut self) -> Rc<Vec<usize>> {
        let key = format!("{:?}|{}", self.talk, self.filter);
        if let Some((filter, version, found)) = &self.matches {
            if *filter == key && *version == self.data.version {
                return found.clone();
            }
        }
        let words: Vec<String> = fold(&self.filter).split_whitespace().map(String::from).collect();
        let found: Vec<usize> = (0..self.data.rows.len())
            .filter(|&i| {
                if words.is_empty() {
                    return true;
                }
                let row = &self.data.rows[i];
                let mut haystack = fold(&row.session.name);
                haystack.push(' ');
                haystack.push_str(&row.session.started.format("%d/%m %H:%M").to_string());
                // what the conversation pane shows: the chat, or also Codex, the tools, the notices
                let chat_only = self.talk == Talk::Chat;
                for line in row.lines.iter().filter(|l| match l.who {
                    Who::Guest | Who::Trend => true,
                    Who::Result => false,
                    _ => !chat_only,
                }) {
                    haystack.push(' ');
                    haystack.push_str(&fold(&line.text));
                }
                words.iter().all(|w| haystack.contains(w.as_str()))
            })
            .collect();
        let found = Rc::new(found);
        self.matches = Some((key, self.data.version, found.clone()));
        found
    }

    /// The selected session's place in `visible`.
    fn position(&mut self) -> usize {
        if self.follow {
            return 0;
        }
        let visible = self.visible();
        self.selected
            .as_ref()
            .and_then(|id| visible.iter().position(|&i| &self.data.rows[i].session.id == id))
            .unwrap_or(0)
    }

    /// The selected session, as an index into the data's rows.
    fn row_index(&mut self) -> Option<usize> {
        let at = self.position();
        self.visible().get(at).copied()
    }

    /// The lines of the session list: the sessions of `visible`, or their tree.
    fn entries(&mut self) -> Rc<Vec<Entry>> {
        let key = format!("{:?}|{}|{}|{}", self.talk, self.filter, self.tree, self.folds_rev);
        if let Some((k, version, found)) = &self.listed {
            if *k == key && *version == self.data.version {
                return found.clone();
            }
        }
        let visible = self.visible();
        let found: Vec<Entry> = if self.tree {
            // a filter lists its matches open, with the orders of those sessions
            let filtered = !self.filter.trim().is_empty();
            tree::build(&self.data.rows, &visible, &self.data.all, filtered, &self.folds, filtered)
        } else {
            visible.iter().map(|&i| Entry::Row(i)).collect()
        };
        let found = Rc::new(found);
        self.listed = Some((key, self.data.version, found.clone()));
        found
    }

    /// The line of the list the cursor is on.
    fn cursor_line(&mut self) -> usize {
        let entries = self.entries();
        if !self.follow {
            if let Some(key) = &self.on_group {
                let at = entries.iter().position(|e| matches!(e, Entry::Group(g) if &g.key == key));
                if let Some(at) = at {
                    return at;
                }
            }
        }
        let first = entries.iter().position(|e| matches!(e, Entry::Row(_))).unwrap_or(0);
        if self.follow {
            return first;
        }
        let rows = &self.data.rows;
        self.selected
            .as_ref()
            .and_then(|id| {
                entries
                    .iter()
                    .position(|e| matches!(e, Entry::Row(i) if &rows[*i].session.id == id))
            })
            .unwrap_or(first)
    }

    fn pick(&mut self, at: usize) {
        self.pick_keeping(at, None);
    }

    /// Puts the cursor on line `at` of the list. A session is selected and every pane starts over
    /// except `keep`; a group is only marked, and the panes keep the session they show.
    fn pick_keeping(&mut self, at: usize, keep: Option<Pane>) {
        let entries = self.entries();
        match entries.get(at.min(entries.len().saturating_sub(1))) {
            Some(&Entry::Row(i)) => {
                self.selected = Some(self.data.rows[i].session.id.clone());
                self.follow = false;
                self.on_group = None;
                self.resume = None;
                for (n, view) in self.views.iter_mut().enumerate() {
                    if keep.is_none_or(|pane| pane.index() != n) {
                        view.reset();
                    }
                }
            }
            Some(Entry::Group(group)) => {
                let key = group.key.clone();
                self.stop_following();
                self.on_group = Some(key);
            }
            None => {}
        }
    }

    /// Opens or closes the group on line `at`.
    fn fold(&mut self, at: usize, open: bool) {
        let entries = self.entries();
        if let Some(Entry::Group(group)) = entries.get(at) {
            self.folds.insert(group.key.clone(), open);
            self.folds_rev += 1;
        }
    }

    /// Makes `←` and `→` work on the tree: `→` opens a closed group (an open one goes to its first
    /// line), `←` closes an open group (a closed group or a session goes to the group over it).
    fn branch(&mut self, right: bool) {
        let entries = self.entries();
        let at = self.cursor_line();
        match (entries.get(at), right) {
            (Some(Entry::Group(group)), true) if !group.open => self.fold(at, true),
            (Some(Entry::Group(_)), true) => self.pick(at + 1),
            (Some(Entry::Group(group)), false) if group.open => self.fold(at, false),
            (Some(_), false) => {
                if let Some(up) = tree::parent(&entries, at) {
                    self.pick(up);
                }
            }
            (Some(Entry::Row(_)), true) => self.focus_pane(Pane::Chat),
            (None, _) => {}
        }
    }

    // --- the days of the orders pane -------------------------------------------------------------

    /// The orders the orders pane shows, newest first.
    fn day_orders(&self) -> Cow<'_, [Order]> {
        match self.day {
            None => Cow::Borrowed(&self.data.orders),
            Some(day) => Cow::Owned(of_day(&self.data.all, day)),
        }
    }

    /// The days before today that have orders, newest first.
    fn past_days(&self) -> Vec<NaiveDate> {
        let today = crate::clock::date(&crate::clock::now());
        let mut days: Vec<NaiveDate> =
            self.data.all.iter().map(|o| crate::clock::date(&o.created)).collect();
        days.retain(|&d| d < today);
        days.dedup();
        days
    }

    fn show_day(&mut self, day: Option<NaiveDate>) {
        self.day = day;
        self.cache = Default::default();
        self.views[Pane::Orders.index()].reset();
    }

    /// To the next older (`back`) or newer day that has orders; today is the newest of all.
    fn step_day(&mut self, back: bool) {
        let days = self.past_days();
        let next = match (back, self.day) {
            (true, None) => days.first().copied().map(Some),
            (true, Some(day)) => days.iter().find(|&&d| d < day).copied().map(Some),
            (false, None) => None,
            (false, Some(day)) => Some(days.iter().rev().find(|&&d| d > day).copied()),
        };
        match next {
            Some(day) => self.show_day(day),
            None => {
                let end = if back {
                    t!("Không còn ngày cũ hơn có đơn.", "No older day with orders.")
                } else {
                    t!("Đang ở hôm nay.", "This is today.")
                };
                self.notice = Some((end.into(), Instant::now()));
            }
        }
    }

    /// A search that reads as a date (day/month, or day/month/year) goes to that day; false
    /// when it is no date and stays a search.
    fn go_to_date(&mut self, typed: &str) -> bool {
        let parts: Option<Vec<u32>> = typed.trim().split('/').map(|p| p.parse().ok()).collect();
        let Some(parts) = parts else { return false };
        let (day, month, year) = match parts[..] {
            [day, month] => (day, month, None),
            [day, month, year] => (day, month, Some(year as i32)),
            _ => return false,
        };
        let fits = |d: &NaiveDate| {
            d.day() == day && d.month() == month && year.is_none_or(|y| d.year() == y)
        };
        let today = crate::clock::date(&crate::clock::now());
        if fits(&today) {
            self.show_day(None);
        } else if let Some(found) = self.past_days().into_iter().find(fits) {
            self.show_day(Some(found));
        } else {
            self.notice = Some((
                t!(
                    format!("Ngày {} không có đơn.", typed.trim()),
                    format!("No orders on {}.", typed.trim())
                ),
                Instant::now(),
            ));
        }
        true
    }

    /// The order drawn on line `line` of the orders pane (a title and a blank line, then two
    /// lines to an order).
    fn order_at(&self, line: usize) -> Option<usize> {
        let n = line.checked_sub(2)? / 2;
        (n < self.day_orders().len()).then_some(n)
    }

    /// Makes the session an order was made in the selected one. The filter gives way if it hides
    /// that session; false (with a note) when no session holds the order.
    fn open_order(&mut self, line: usize) -> bool {
        let Some(n) = self.order_at(line) else { return false };
        let created = self.day_orders()[n].created;
        let Some(id) = self
            .data
            .rows
            .iter()
            .find(|row| crate::model::holds(row, &created))
            .map(|row| row.session.id.clone())
        else {
            self.notice = Some((
                t!("Đơn này không nằm trong phiên nào.", "No session holds this order.").into(),
                Instant::now(),
            ));
            return false;
        };
        let mut visible = self.visible();
        if !visible.iter().any(|&i| self.data.rows[i].session.id == id) {
            self.filter.clear();
            self.matches = None;
            visible = self.visible();
        }
        if let Some(row) = visible.iter().find(|&&i| self.data.rows[i].session.id == id) {
            tree::reveal(&mut self.folds, &self.data.rows[*row].session.started);
            self.folds_rev += 1;
            let line = self
                .entries()
                .iter()
                .position(|e| matches!(e, Entry::Row(i) if self.data.rows[*i].session.id == id));
            if let Some(line) = line {
                self.pick_keeping(line, Some(Pane::Orders));
            }
        }
        true
    }

    fn step_session(&mut self, down: bool, by: usize) {
        let at = self.cursor_line();
        let last = self.entries().len().saturating_sub(1);
        self.pick(if down { (at + by).min(last) } else { at.saturating_sub(by) });
    }

    /// Leaves the live view on the session now shown, so that it stops moving.
    fn stop_following(&mut self) {
        if self.follow {
            self.selected = self.row_index().map(|i| self.data.rows[i].session.id.clone());
            self.follow = false;
            self.on_group = None;
        }
    }

    // --- what a pane shows ----------------------------------------------------------------------

    fn lines(&mut self, pane: Pane, zoomed: bool, inner: Rect) -> Rc<Out> {
        // a searched box lists all it has, not only what fits: every row, and an order's whole
        // line (the box cuts it, the search still sees its end)
        let searched = !self.views[pane.index()].find.is_empty();
        let cells = match searched && pane == Pane::Orders {
            true => (inner.width as usize).max(1000),
            false => inner.width as usize,
        };
        let rows = if searched { usize::MAX } else { inner.height as usize };
        let index = self.row_index();
        let row = index.and_then(|i| self.data.rows.get(i));
        let detailed = pane == Pane::Chat && self.talk == Talk::Detail;
        let tab = if detailed { 7 } else { pane.tab(self.talk) };
        let live = |app: &App| {
            if detailed {
                view::detail(&app.data, row, cells)
            } else if zoomed && pane == Pane::Gate {
                // the gate as it is now, then the gate logs of the selected session
                let mut lines = view::gate_compact(&app.data.gate, cells, usize::MAX);
                lines.push((String::new(), Style::Plain));
                lines.extend(view::lines(tab, &app.data, &app.presence, &app.runtime, row, cells));
                lines
            } else if pane == Pane::Orders {
                view::orders(&app.day_orders(), app.day, row, cells)
            } else if zoomed {
                view::lines(tab, &app.data, &app.presence, &app.runtime, row, cells)
            } else {
                match pane {
                    Pane::Gate => view::gate_compact(&app.data.gate, cells, rows),
                    Pane::Camera => view::camera_compact(&app.data, &app.presence, cells, rows),
                    _ => {
                        let mut lines =
                            view::lines(tab, &app.data, &app.presence, &app.runtime, row, cells);
                        if row.is_some() && matches!(pane, Pane::Chat | Pane::Log) {
                            lines.drain(..3.min(lines.len())); // the title and path are in the box
                        }
                        lines
                    }
                }
            }
        };
        if pane == Pane::Camera || (pane == Pane::Gate && !zoomed) {
            return Rc::new(live(self)); // the camera moves with every reading
        }
        let id = row.map(|r| r.session.id.clone());
        let key: Key = (zoomed, tab, id, cells, rows, self.data.version, lang::english());
        if let Some((k, lines)) = &self.cache[pane.index()] {
            if *k == key {
                return lines.clone();
            }
        }
        let lines = Rc::new(live(self));
        self.cache[pane.index()] = Some((key, lines.clone()));
        lines
    }

    // --- drawing ----------------------------------------------------------------------------------

    fn zoomed(&self) -> Option<Pane> {
        (!self.dashboard || self.zoom).then_some(self.focus)
    }

    fn pane_title(&mut self, pane: Pane) -> String {
        let number = pane.index() + 1;
        let name = pane.title();
        match pane {
            Pane::Sessions => {
                let shown = self.visible().len();
                if self.filtering || !self.filter.is_empty() {
                    let cursor = if self.filtering { "▌" } else { "" };
                    format!("{number} {name} /{}{cursor} ({shown})", self.filter)
                } else {
                    format!("{number} {name} ({shown})")
                }
            }
            Pane::Chat => {
                let mode = self.talk.name();
                match self.row_index().and_then(|i| self.data.rows.get(i)) {
                    Some(row) => format!(
                        "{number} {name} · {mode} · {} · {}",
                        row.session.started.format("%d/%m %H:%M:%S"),
                        t!(
                            format!("khách nói {} lần", row.turns),
                            format!("guest spoke {} times", row.turns)
                        )
                    ),
                    None => format!("{number} {name} · {mode}"),
                }
            }
            Pane::Gate => match self.data.gate.percent() {
                Some(p) if !self.data.gate.idle => {
                    let passed = t!(format!("cho qua {p} %"), format!("passed {p} %"));
                    format!("{number} {name} · {passed}")
                }
                _ => format!("{number} {name}"),
            },
            Pane::Orders => {
                let orders = self.day_orders();
                let paid = orders.iter().filter(|o| o.paid).count();
                let name = match self.day {
                    None => name.to_string(),
                    Some(day) => {
                        let day = day.format("%d/%m");
                        t!(format!("Đơn {day}"), format!("Orders {day}"))
                    }
                };
                // ‹ › (the cells `DAY_BACK` and `DAY_ON` of the box) step through the days
                format!(
                    "{number} ‹ › {name} · {} ({})",
                    orders.len(),
                    t!(format!("trả {paid}"), format!("paid {paid}"))
                )
            }
            Pane::Camera => match self.presence.nearest() {
                Some(d) => format!("{number} {name} · {d:.2} m"),
                None => format!("{number} {name}"),
            },
            Pane::Log => format!("{number} {name}"),
        }
    }

    /// The frame and title of a pane, drawn after its text so that the title knows the matches.
    fn draw_box(&mut self, buf: &mut Buffer, pane: Pane, rect: Rect) {
        let focused = self.focus == pane;
        let style = if focused { Paint::default().fg(Color::Cyan) } else { paint(Style::Dim) };
        let room = (rect.width as usize).saturating_sub(4);
        let view = &self.views[pane.index()];
        let title = if self.finding == Some(pane) || !view.find.is_empty() {
            // the name gives way to the search in a narrow box
            let label = view.find_label();
            let full = format!("{} {} · {label}", pane.index() + 1, pane.title());
            match width(&full) <= room {
                true => full,
                false => format!("{} {label}", pane.index() + 1),
            }
        } else {
            self.pane_title(pane)
        };
        let title = fit(&title, room);
        let block = Block::bordered().border_type(BorderType::Rounded).border_style(style).title(
            Line::from(Span::styled(
                format!(" {title} "),
                if focused { style.add_modifier(Modifier::BOLD) } else { Paint::default() },
            )),
        );
        block.render(rect, buf);
    }

    fn draw_sessions(&mut self, buf: &mut Buffer, inner: Rect) {
        let (x, cells, body) = (inner.x as usize, inner.width as usize, inner.height as usize);
        let heading = if self.tree {
            // the units of a group's line
            t!("  p phiên h có nói đ đơn ✓ trả", "  s sess c chat o order ✓ paid").to_string()
        } else {
            format!(
                "  {:<11} {:>5} {:>5} {:>3}",
                t!("GIỜ", "TIME"),
                t!("DÀI", "LEN"),
                t!("KHÁCH", "GUEST"),
                t!("ĐƠN", "ORD")
            )
        };
        let bold = paint(Style::Dim).add_modifier(Modifier::BOLD);
        put(buf, x, inner.y as usize, &heading, cells, bold);
        let rows = body.saturating_sub(1);
        let entries = self.entries();
        let at = self.cursor_line();
        let top = (at + 1).saturating_sub(rows);
        self.list_top = top;
        let focused = self.focus == Pane::Sessions;
        for (line, entry) in entries.iter().skip(top).take(rows).enumerate() {
            let (text, live) = match entry {
                Entry::Group(group) => (group_line(group, cells), false),
                Entry::Row(i) => {
                    let row = &self.data.rows[*i];
                    let orders = self
                        .data
                        .all
                        .iter()
                        .filter(|o| crate::model::holds(row, &o.created))
                        .count();
                    (session_line(row, orders, self.tree), row.live)
                }
            };
            let y = inner.y as usize + 1 + line;
            if top + line == at {
                let style = if focused { head() } else { resting() };
                buf.set_style(Rect::new(inner.x, y as u16, inner.width, 1), style);
                put(buf, x, y, &text, cells, style);
            } else if matches!(entry, Entry::Group(_)) {
                put(buf, x, y, &text, cells, paint(Style::Title));
            } else {
                put(buf, x, y, &text, cells, paint(if live { Style::Good } else { Style::Plain }));
            }
        }
        if entries.is_empty() {
            let message = if self.data.rows.is_empty() {
                t!("Chưa có phiên nào.", "No sessions yet.")
            } else {
                t!("Không phiên nào khớp bộ lọc.", "No session matches the filter.")
            };
            put(buf, x, inner.y as usize + 1, message, cells, paint(Style::Dim));
        }
    }

    fn draw_services(&mut self, buf: &mut Buffer, rect: Rect) {
        let block = Block::bordered()
            .border_type(BorderType::Rounded)
            .border_style(paint(Style::Dim))
            .title(Line::from(format!(" {} ", t!("Dịch vụ", "Services"))));
        let inner = block.inner(rect);
        block.render(rect, buf);
        let (x, cells) = (inner.x as usize, inner.width as usize);
        let services = self.data.services.iter().enumerate();
        for (n, (name, port, up)) in services.take(inner.height as usize) {
            let y = inner.y + n as u16;
            let (mark, color) = if *up { ("●", Color::Green) } else { ("○", Color::Red) };
            buf.set_string(inner.x, y, mark, Paint::default().fg(color));
            put(buf, x + 2, y as usize, name, 7, Paint::default());
            let room = cells.saturating_sub(2 + 8 + 6).min(12);
            if let Some(history) = self.data.history.get(n) {
                let from = history.len().saturating_sub(room);
                for (k, &was_up) in history[from..].iter().enumerate() {
                    let (c, color) =
                        if was_up { ("▇", Color::Green) } else { ("▁", Color::Red) };
                    buf.set_string(inner.x + 10 + k as u16, y, c, Paint::default().fg(color));
                }
            }
            let port = format!(":{port}");
            let at = x + cells.saturating_sub(port.len());
            put(buf, at, y as usize, &port, port.len(), paint(Style::Dim));
        }
        let y = inner.y as usize + self.data.services.len();
        if y < (inner.y + inner.height) as usize {
            let (text, style) = match &self.data.gpu {
                Gpu::Ok { name, util, used, total, temp } => (
                    format!(
                        "● GPU {name} {util}% {:.1}/{:.0}G {temp}°C",
                        *used as f64 / 1024.0,
                        *total as f64 / 1024.0
                    ),
                    Style::Good,
                ),
                Gpu::Failed(why) => (format!("○ GPU {} {why}", t!("lỗi:", "failed:")), Style::Bad),
                Gpu::Missing => (
                    t!("— GPU: không có nvidia-smi", "— GPU: no nvidia-smi").to_string(),
                    Style::Dim,
                ),
                Gpu::Unknown => ("… GPU".to_string(), Style::Dim),
            };
            put(buf, x, y, &text, cells, paint(style));
        }
    }

    /// A pane of text lines: its own scroll, cursor and chosen lines.
    fn draw_text(&mut self, buf: &mut Buffer, pane: Pane, inner: Rect, zoomed: bool) {
        let lines = self.lines(pane, zoomed, inner);
        let body = inner.height as usize;
        let last = lines.len().saturating_sub(1);
        let bottom = lines.len().saturating_sub(body);
        let stick = self.follow && pane.sticks();
        let focused = self.focus == pane;
        let view = &mut self.views[pane.index()];
        if stick {
            view.scroll = bottom;
            view.cursor = last;
        }
        view.search(&lines);
        view.cursor = view.cursor.min(last);
        view.anchor = view.anchor.map(|a| Pos { line: a.line.min(last), ..a });
        view.scroll = view.scroll.min(bottom);
        if std::mem::take(&mut view.reveal) && body > 0 {
            if view.cursor < view.scroll {
                view.scroll = view.cursor;
            } else if view.cursor >= view.scroll + body {
                view.scroll = view.cursor + 1 - body;
            }
        }
        view.bottom = bottom;
        view.inner = inner;
        view.shown = lines.clone();
        let (scroll, cursor) = (view.scroll, view.cursor);
        let by_mouse = view.anchor.is_some() && !view.whole;
        let view = view.clone();
        for (n, (text, style)) in lines.iter().skip(scroll).take(body).enumerate() {
            let at = scroll + n;
            let y = inner.y as usize + n;
            if focused && at == cursor && !by_mouse {
                buf.set_style(Rect::new(inner.x, y as u16, inner.width, 1), chosen());
            }
            if let Some((from, to)) = view.chosen_in(at, width(text)) {
                let (from, to) = (from.min(inner.width as usize), to.min(inner.width as usize));
                if to > from {
                    let rect = Rect::new(inner.x + from as u16, y as u16, (to - from) as u16, 1);
                    buf.set_style(rect, chosen());
                }
            }
            put(buf, inner.x as usize, y, text, inner.width as usize, paint(*style));
            if view.hits.binary_search(&at).is_ok() {
                let room = inner.width as usize;
                for (from, to) in find_cells(text, &fold(&view.find)) {
                    // a match in the part cut off lights the … at the end
                    let from = from.min(room.saturating_sub(1));
                    let to = to.min(room).max(from + 1);
                    let rect = Rect::new(inner.x + from as u16, y as u16, (to - from) as u16, 1);
                    buf.set_style(rect, found());
                }
            }
        }
    }

    pub fn draw(&mut self, frame: &mut Frame) {
        let area = frame.area();
        let (cols, height) = (area.width as usize, area.height as usize);
        if height < 10 || cols < 60 {
            let small = t!(
                "Cửa sổ quá nhỏ (cần ít nhất 60×10).",
                "Window too small (needs at least 60×10)."
            );
            put(frame.buffer_mut(), 0, 0, small, cols, Paint::default());
            return;
        }
        self.dashboard = area.width >= DASHBOARD.0 && area.height >= DASHBOARD.1;
        let zoomed = self.zoomed();
        self.frames = frames(area, zoomed);
        let layout = self.frames.clone();
        if self.notice.as_ref().is_some_and(|(_, at)| at.elapsed() > NOTICE) {
            self.notice = None;
        }
        let buf = frame.buffer_mut();

        buf.set_style(layout.title, head());
        let top = format!(" {}", view::header(&self.data, &self.presence));
        put(buf, 0, 0, &top, cols - 5, head());
        let label = if lang::english() { " EN " } else { " VI " };
        put(buf, layout.lang.x as usize, 0, label, 4, head());

        let alerts = view::alerts(&self.data, &self.presence);
        match alerts.first() {
            None => put(buf, 0, 1, t!(" ✓ Mọi thứ ổn", " ✓ All good"), cols, paint(Style::Good)),
            Some((text, style)) => {
                let more = match alerts.len() {
                    1 => String::new(),
                    n => format!("  (+{})", n - 1),
                };
                let bold = paint(*style).add_modifier(Modifier::BOLD);
                put(buf, 0, 1, &format!(" ⚠ {text}{more}"), cols, bold);
            }
        }

        if layout.services.width > 0 {
            self.draw_services(buf, layout.services);
        }
        for pane in PANES {
            let rect = layout.panes[pane.index()];
            if rect.width < 3 || rect.height < 3 {
                self.views[pane.index()].inner = Rect::default();
                continue;
            }
            let inner = Block::bordered().inner(rect);
            if pane == Pane::Sessions {
                self.views[0].inner = inner;
                self.draw_sessions(buf, inner);
            } else {
                self.draw_text(buf, pane, inner, zoomed == Some(pane));
            }
            self.draw_box(buf, pane, rect);
        }

        let (y, cells) = (layout.keys.y as usize, cols - 1);
        if self.filtering {
            let text = format!(" / {}▌   {}", self.filter, keys(self.focus, true));
            put(buf, 0, y, &text, cells, paint(Style::Codex));
        } else if let Some(pane) = self.finding {
            let text = format!(" / {}▌   {}", self.views[pane.index()].find, find_keys());
            put(buf, 0, y, &text, cells, paint(Style::Codex));
        } else if let Some((text, _)) = &self.notice {
            put(buf, 0, y, &format!(" {text}"), cells, paint(Style::Good));
        } else {
            put(buf, 0, y, &format!(" {}", keys(self.focus, false)), cells, paint(Style::Dim));
        }
    }

    // --- the keys ---------------------------------------------------------------------------------

    fn set_language(&mut self, english: bool) {
        lang::set(english);
        self.cache = Default::default();
    }

    fn focus_pane(&mut self, pane: Pane) {
        self.focus = pane;
        let view = &mut self.views[pane.index()];
        let body = view.inner.height as usize;
        if pane != Pane::Sessions && !(view.scroll..view.scroll + body).contains(&view.cursor) {
            view.cursor = view.scroll; // the cursor starts where the eye is
        }
    }

    fn cycle(&mut self, forward: bool) {
        let n = PANES.len();
        let next = (self.focus.index() + if forward { 1 } else { n - 1 }) % n;
        self.focus_pane(PANES[next]);
    }

    fn move_cursor(&mut self, pane: Pane, to: usize) {
        let last = self.views[pane.index()].shown.len().saturating_sub(1);
        if to < last && pane.sticks() {
            self.stop_following();
        }
        let view = &mut self.views[pane.index()];
        view.cursor = to.min(last);
        view.reveal = true;
    }

    fn step_cursor(&mut self, pane: Pane, down: bool, by: usize) {
        let at = self.views[pane.index()].cursor;
        self.move_cursor(pane, if down { at.saturating_add(by) } else { at.saturating_sub(by) });
    }

    /// Scrolls a pane without moving its cursor.
    fn scroll_by(&mut self, pane: Pane, down: bool, by: usize) {
        if pane.sticks() {
            if down && self.follow {
                return; // already at the end
            }
            self.stop_following();
        }
        let view = &mut self.views[pane.index()];
        view.scroll =
            if down { (view.scroll + by).min(view.bottom) } else { view.scroll.saturating_sub(by) };
    }

    /// Starts a search in a text pane; a live pane stops moving, and the newest match comes
    /// first there.
    fn open_find(&mut self, pane: Pane) {
        if pane.sticks() && self.follow {
            self.stop_following();
            self.resume = Some(pane);
        }
        self.finding = Some(pane);
        let view = &mut self.views[pane.index()];
        view.find.clear();
        view.anchor = None;
        self.find_from = view.cursor;
    }

    fn clear_find(&mut self, pane: Pane) {
        self.finding = None;
        self.views[pane.index()].find.clear();
        if self.resume == Some(pane) {
            self.resume = None;
            self.follow = true;
        }
    }

    /// The next match below (`down`) or above the cursor.
    fn find_next(&mut self, pane: Pane, down: bool) {
        let view = &mut self.views[pane.index()];
        view.seek = Some(Seek { from: view.cursor, down, inclusive: false });
    }

    /// A key while a search is being typed.
    fn find_key(&mut self, pane: Pane, key: KeyEvent) {
        match key.code {
            KeyCode::Esc => self.clear_find(pane),
            KeyCode::Enter => {
                self.finding = None;
                let typed = self.views[pane.index()].find.clone();
                if typed.is_empty() || (pane == Pane::Orders && self.go_to_date(&typed)) {
                    self.clear_find(pane);
                }
            }
            KeyCode::Up => self.find_next(pane, false),
            KeyCode::Down => self.find_next(pane, true),
            KeyCode::Backspace | KeyCode::Char(_) => {
                let view = &mut self.views[pane.index()];
                match key.code {
                    KeyCode::Char(c) if !key.modifiers.contains(KeyModifiers::CONTROL) => {
                        view.find.push(c)
                    }
                    KeyCode::Backspace => {
                        view.find.pop();
                    }
                    _ => return,
                }
                view.seek =
                    Some(Seek { from: self.find_from, down: !pane.sticks(), inclusive: true });
            }
            _ => {}
        }
    }

    /// Copies `text` and says so in the bar.
    fn copy_text(&mut self, text: String) {
        if text.is_empty() {
            return;
        }
        let lines = text.lines().count();
        let chars = text.chars().count();
        let via = (self.copier)(&text);
        let message = if via.is_empty() {
            t!(
                "Không chép được: máy này không có clipboard và đoạn chọn quá dài.",
                "Could not copy: no clipboard here and the selection is too long."
            )
            .to_string()
        } else if lines > 1 {
            t!(format!("Đã chép {lines} dòng ({via})"), format!("Copied {lines} lines ({via})"))
        } else {
            t!(
                format!("Đã chép {chars} ký tự ({via})"),
                format!("Copied {chars} characters ({via})")
            )
        };
        self.notice = Some((message, Instant::now()));
    }

    /// Copies the lines `from..=to` of a pane whole.
    fn copy_lines(&mut self, pane: Pane, from: usize, to: usize) {
        let shown = &self.views[pane.index()].shown;
        if shown.is_empty() {
            return;
        }
        let end = to.min(shown.len() - 1);
        let text = shown[from.min(end)..=end]
            .iter()
            .map(|(t, _)| t.trim_end())
            .collect::<Vec<_>>()
            .join("\n");
        self.copy_text(text);
    }

    /// Handles one key; false quits.
    pub fn key(&mut self, key: KeyEvent) -> bool {
        let control = key.modifiers.contains(KeyModifiers::CONTROL);
        if control && key.code == KeyCode::Char('c') {
            return false;
        }
        if self.filtering {
            match key.code {
                KeyCode::Esc => {
                    self.filter.clear();
                    self.filtering = false;
                }
                KeyCode::Enter => self.filtering = false,
                KeyCode::Backspace => {
                    self.filter.pop();
                }
                KeyCode::Char(c) if !control => self.filter.push(c),
                _ => {}
            }
            self.follow = true; // the newest match
            for view in &mut self.views {
                view.reset();
            }
            return true;
        }
        if let Some(pane) = self.finding {
            self.find_key(pane, key);
            return true;
        }
        let focus = self.focus;
        let searched = !self.views[focus.index()].find.is_empty();
        let page = self.views[focus.index()].inner.height.saturating_sub(1).max(1) as usize;
        let last = self.views[focus.index()].shown.len().saturating_sub(1);
        match key.code {
            KeyCode::Char('q') | KeyCode::F(10) => return false,
            KeyCode::Char('l') | KeyCode::F(9) => self.set_language(!lang::english()),
            KeyCode::Char('/') if focus != Pane::Sessions => self.open_find(focus),
            KeyCode::Char('n') if searched => self.find_next(focus, true),
            KeyCode::Char('N') if searched => self.find_next(focus, false),
            KeyCode::Char('/') => {
                self.filtering = true;
                self.focus_pane(Pane::Sessions);
            }
            KeyCode::Tab => self.cycle(true),
            KeyCode::BackTab => self.cycle(false),
            KeyCode::Char(c @ '1'..='6') => self.focus_pane(PANES[c as usize - '1' as usize]),
            KeyCode::F(n @ 1..=6) => self.focus_pane(PANES[n as usize - 1]),
            KeyCode::Char('z') => self.zoom = !self.zoom,
            KeyCode::Char('c') => {
                self.talk = self.talk.next();
                self.views[Pane::Chat.index()].reset();
            }
            KeyCode::Char('f') => {
                if self.follow {
                    self.stop_following();
                } else {
                    self.follow = true;
                    for view in &mut self.views {
                        view.reset();
                    }
                }
            }
            KeyCode::Char('r') => {
                self.cache = Default::default();
                let _ = self.wake.send(());
            }
            KeyCode::Esc => {
                if self.views[focus.index()].anchor.is_some() {
                    self.views[focus.index()].anchor = None;
                } else if searched {
                    self.clear_find(focus);
                } else if self.zoom && self.dashboard {
                    self.zoom = false;
                } else if focus != Pane::Sessions {
                    self.focus_pane(Pane::Sessions);
                } else if !self.filter.is_empty() {
                    self.filter.clear();
                } else {
                    return false;
                }
            }
            KeyCode::Char('[') if focus == Pane::Orders => self.step_day(true),
            KeyCode::Char(']') if focus == Pane::Orders => self.step_day(false),
            KeyCode::Char('t') if focus == Pane::Orders => self.show_day(None),
            KeyCode::Enter | KeyCode::Right if focus == Pane::Orders => {
                let line = self.views[focus.index()].cursor;
                if self.open_order(line) {
                    self.focus_pane(Pane::Chat);
                }
            }
            _ if focus == Pane::Sessions => match key.code {
                KeyCode::Char('j') | KeyCode::Down => self.step_session(true, 1),
                KeyCode::Char('k') | KeyCode::Up => self.step_session(false, 1),
                KeyCode::PageDown | KeyCode::Char(' ') => self.step_session(true, page),
                KeyCode::PageUp => self.step_session(false, page),
                KeyCode::Char('g') | KeyCode::Home => self.pick(0),
                KeyCode::Char('G') | KeyCode::End => self.pick(usize::MAX),
                KeyCode::Enter => {
                    let at = self.cursor_line();
                    match self.entries().get(at) {
                        Some(Entry::Group(group)) => {
                            let open = !group.open;
                            self.fold(at, open);
                        }
                        _ => self.focus_pane(Pane::Chat),
                    }
                }
                KeyCode::Right if self.tree => self.branch(true),
                KeyCode::Right => self.focus_pane(Pane::Chat),
                KeyCode::Left | KeyCode::Char('h') if self.tree => self.branch(false),
                KeyCode::Char('t') => {
                    self.tree = !self.tree;
                    self.on_group = None;
                }
                _ => {}
            },
            KeyCode::Char('j') | KeyCode::Down => self.step_cursor(focus, true, 1),
            KeyCode::Char('k') | KeyCode::Up => self.step_cursor(focus, false, 1),
            KeyCode::Char('J') => self.step_cursor(focus, true, WHEEL),
            KeyCode::Char('K') => self.step_cursor(focus, false, WHEEL),
            KeyCode::PageDown | KeyCode::Char(' ') => self.step_cursor(focus, true, page),
            KeyCode::PageUp => self.step_cursor(focus, false, page),
            KeyCode::Char('g') | KeyCode::Home => self.move_cursor(focus, 0),
            KeyCode::Char('G') | KeyCode::End => self.move_cursor(focus, last),
            KeyCode::Left | KeyCode::Char('h') => self.focus_pane(Pane::Sessions),
            KeyCode::Char('v') => {
                let view = &mut self.views[focus.index()];
                if view.anchor.is_some() {
                    view.anchor = None;
                } else {
                    view.anchor = Some(Pos { line: view.cursor, col: 0 });
                    view.whole = true;
                }
            }
            KeyCode::Char('y') => {
                let view = &mut self.views[focus.index()];
                let text = view.text().unwrap_or_else(|| {
                    view.shown.get(view.cursor).map_or(String::new(), |(t, _)| t.trim_end().into())
                });
                view.anchor = None;
                self.copy_text(text);
            }
            KeyCode::Char('Y') => self.copy_lines(focus, 0, last),
            _ => {}
        }
        true
    }

    // --- the mouse --------------------------------------------------------------------------------

    fn pane_at(&self, column: u16, row: u16) -> Option<Pane> {
        PANES.into_iter().find(|p| contains(self.frames.panes[p.index()], column, row))
    }

    /// The line of `pane`'s text at screen row `row`, if there is one.
    fn line_at(&self, pane: Pane, row: u16) -> Option<usize> {
        let view = &self.views[pane.index()];
        (row >= view.inner.y && row < view.inner.y + view.inner.height)
            .then(|| view.scroll + (row - view.inner.y) as usize)
    }

    /// Counts the clicks in a row on the same spot (1, 2, 3).
    fn count_click(&mut self, pane: Pane, line: usize, col: usize) -> u8 {
        let now = Instant::now();
        let again = self.click.is_some_and(|(at, p, l, c)| {
            now.duration_since(at) < Duration::from_millis(450)
                && p == pane
                && l == line
                && c.abs_diff(col) <= 1
        });
        self.clicks = if again { (self.clicks + 1).min(3) } else { 1 };
        self.click = Some((now, pane, line, col));
        self.clicks
    }

    /// Handles one mouse event: the wheel and clicks on any pane; a drag chooses characters, a
    /// double click a word, a triple click a line.
    pub fn mouse(&mut self, event: MouseEvent) {
        let (column, row) = (event.column, event.row);
        let pane = self.pane_at(column, row);
        match event.kind {
            MouseEventKind::ScrollUp | MouseEventKind::ScrollDown => {
                let down = event.kind == MouseEventKind::ScrollDown;
                match pane {
                    Some(Pane::Sessions) => self.step_session(down, 1),
                    Some(pane) => self.scroll_by(pane, down, WHEEL),
                    None => {}
                }
            }
            MouseEventKind::Down(MouseButton::Left) => {
                self.finding = None; // a click keeps the search as typed
                let orders = self.frames.panes[Pane::Orders.index()];
                let on_title = pane == Some(Pane::Orders)
                    && row == orders.y
                    && self.views[Pane::Orders.index()].find.is_empty();
                let cell = column.saturating_sub(orders.x);
                if contains(self.frames.lang, column, row) {
                    self.set_language(!lang::english());
                } else if on_title && (DAY_BACK.contains(&cell) || DAY_ON.contains(&cell)) {
                    self.focus_pane(Pane::Orders);
                    self.step_day(DAY_BACK.contains(&cell));
                } else if let Some(pane) = pane {
                    self.focus_pane(pane);
                    if pane == Pane::Sessions {
                        let inner = self.views[0].inner;
                        if row > inner.y && row < inner.y + inner.height {
                            let line = self.list_top + (row - inner.y - 1) as usize;
                            self.pick(line);
                            // a click on a group opens or closes it
                            if let Some(Entry::Group(group)) = self.entries().get(line) {
                                let open = !group.open;
                                self.fold(line, open);
                            }
                        }
                    } else if let Some(line) = self
                        .line_at(pane, row)
                        .filter(|&l| l < self.views[pane.index()].shown.len())
                    {
                        if pane.sticks() {
                            self.stop_following();
                        }
                        let col =
                            (column.saturating_sub(self.views[pane.index()].inner.x)) as usize;
                        let clicks = self.count_click(pane, line, col);
                        if pane == Pane::Orders && self.order_at(line).is_some() && clicks < 3 {
                            // an order: its session is shown; a double click opens the talk
                            self.views[pane.index()].cursor = line;
                            if self.open_order(line) && clicks == 2 {
                                self.focus_pane(Pane::Chat);
                                return;
                            }
                        }
                        let view = &mut self.views[pane.index()];
                        let text = view.shown[line].0.clone();
                        (view.cursor, view.cursor_col) = (line, col);
                        view.anchor = Some(Pos { line, col });
                        view.whole = false;
                        view.dragging = clicks == 1;
                        if clicks == 2 {
                            // a word
                            if let Some((from, to)) = word_cells(&text, col) {
                                view.anchor = Some(Pos { line, col: from });
                                view.cursor_col = to.saturating_sub(1);
                            }
                            let text = view.text().unwrap_or_default();
                            self.copy_text(text);
                        } else if clicks >= 3 {
                            // the line
                            view.anchor = Some(Pos { line, col: 0 });
                            view.whole = true;
                            let text = text.trim_end().to_string();
                            self.copy_text(text);
                        }
                    }
                }
            }
            MouseEventKind::Drag(MouseButton::Left) => {
                let view = &mut self.views[self.focus.index()];
                if view.dragging {
                    let (top, bottom) = (view.inner.y, view.inner.y + view.inner.height);
                    if row < top {
                        view.scroll = view.scroll.saturating_sub(1);
                    } else if row >= bottom {
                        view.scroll = (view.scroll + 1).min(view.bottom);
                    }
                    let y = row.clamp(top, bottom.saturating_sub(1));
                    let line = view.scroll + (y - top) as usize;
                    view.cursor = line.min(view.shown.len().saturating_sub(1));
                    let x = column
                        .clamp(view.inner.x, view.inner.x + view.inner.width.saturating_sub(1));
                    view.cursor_col = (x - view.inner.x) as usize;
                }
            }
            MouseEventKind::Up(MouseButton::Left) => {
                let pane = self.focus;
                let view = &mut self.views[pane.index()];
                if view.dragging {
                    view.dragging = false;
                    match view.selection() {
                        Some((a, b)) if a != b => {
                            let text = view.text().unwrap_or_default();
                            self.copy_text(text);
                        }
                        _ => view.anchor = None, // a click, not a drag
                    }
                }
            }
            _ => {}
        }
    }

    pub fn run(
        &mut self,
        terminal: &mut DefaultTerminal,
        rx: Receiver<Msg>,
    ) -> std::io::Result<()> {
        let mut dirty = true;
        loop {
            if dirty {
                terminal.draw(|frame| self.draw(frame))?;
                dirty = false;
            }
            let mut next = match rx.recv_timeout(Duration::from_secs(1)) {
                Ok(msg) => Some(msg),
                Err(RecvTimeoutError::Timeout) => {
                    dirty = true; // the clock
                    None
                }
                Err(RecvTimeoutError::Disconnected) => return Ok(()),
            };
            while let Some(msg) = next {
                match msg {
                    Msg::Data(data) => {
                        self.data = data;
                        dirty = true;
                    }
                    Msg::Presence(presence) => {
                        self.presence = presence;
                        dirty = true; // the camera box is always in view
                    }
                    Msg::Input(Event::Key(key)) if key.kind != KeyEventKind::Release => {
                        if !self.key(key) {
                            return Ok(());
                        }
                        dirty = true;
                    }
                    Msg::Input(Event::Mouse(event)) => {
                        self.mouse(event);
                        dirty = true;
                    }
                    Msg::Input(Event::Resize(..)) => dirty = true,
                    Msg::Input(_) => {}
                }
                next = rx.try_recv().ok(); // everything waiting is handled before the next draw
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::Row;
    use crate::sessions::{Line, Session};
    use ratatui::backend::TestBackend;
    use ratatui::Terminal;
    use std::cell::RefCell;
    use std::sync::mpsc::channel;

    thread_local!(static COPIED: RefCell<Vec<String>> = const { RefCell::new(Vec::new()) });

    fn remember(text: &str) -> &'static str {
        COPIED.with(|c| c.borrow_mut().push(text.to_string()));
        "thử"
    }

    fn copied() -> Vec<String> {
        COPIED.with(|c| c.borrow_mut().drain(..).collect())
    }

    fn row(n: usize, text: &str) -> Row {
        let started = crate::clock::now() - chrono::Duration::minutes(10 * n as i64);
        let line = |who, text: &str| Line { at: "12:00:00".into(), who, text: text.into() };
        Row {
            generation: 0,
            session: Arc::new(Session {
                id: format!("id{n}"),
                name: String::new(),
                started,
                path: PathBuf::from(format!("/x/{n}.jsonl")),
                archived: n > 0,
            }),
            ended: started + chrono::Duration::seconds(30),
            turns: 1,
            live: n == 0,
            lines: Arc::new(vec![line(Who::Guest, text), line(Who::Trend, "Dạ, vâng ạ.")]),
        }
    }

    fn row_like(r: &Row) -> Row {
        Row {
            generation: r.generation,
            session: r.session.clone(),
            ended: r.ended,
            turns: r.turns,
            live: r.live,
            lines: r.lines.clone(),
        }
    }

    /// Sessions about different things, and a long list of orders, on a screen of `w`×`h`.
    fn app_at(w: u16, h: u16) -> (App, Terminal<TestBackend>) {
        let mut app = App::new(PathBuf::new(), channel().0);
        app.tree = false; // most tests are about the flat list
        let mut data = Data::empty();
        let said = ["Cho em một ly cà phê sữa", "Trà đào cam sả", "Mình muốn QR thanh toán"];
        data.rows = said.iter().enumerate().map(|(n, t)| row(n, t)).collect();
        data.services = vec![("API", 8080, true), ("Visual", 9877, true), ("Avatar", 8010, false)];
        data.history = vec![vec![true; 5], vec![true, false, true], vec![false; 5]];
        data.orders = (0..40)
            .map(|n| crate::orders::Order {
                created: crate::clock::now(),
                card: Some(n.to_string()),
                lines: format!("{n}x Cà phê sữa"),
                total: 40_000 + n,
                paid: n % 2 == 0,
                payment: "paid".into(),
                fulfillment: "tại quán".into(),
                slug: format!("slug{n}"),
                print: "completed".into(),
            })
            .collect();
        data.all = Arc::new(data.orders.clone());
        data.version = 1;
        app.data = Arc::new(data);
        app.copier = remember;
        let mut terminal = Terminal::new(TestBackend::new(w, h)).unwrap();
        terminal.draw(|f| app.draw(f)).unwrap();
        copied();
        (app, terminal)
    }

    fn app() -> (App, Terminal<TestBackend>) {
        app_at(130, 40)
    }

    fn redraw(app: &mut App, t: &mut Terminal<TestBackend>) {
        t.draw(|f| app.draw(f)).unwrap();
    }

    fn press(app: &mut App, t: &mut Terminal<TestBackend>, code: KeyCode) {
        app.key(KeyEvent::from(code));
        redraw(app, t);
    }

    fn type_text(app: &mut App, t: &mut Terminal<TestBackend>, text: &str) {
        for c in text.chars() {
            press(app, t, KeyCode::Char(c));
        }
    }

    fn mouse(app: &mut App, t: &mut Terminal<TestBackend>, kind: MouseEventKind, x: u16, y: u16) {
        app.mouse(MouseEvent { kind, column: x, row: y, modifiers: KeyModifiers::NONE });
        redraw(app, t);
    }

    fn screen(t: &Terminal<TestBackend>) -> String {
        let buffer = t.backend().buffer();
        (0..buffer.area.height)
            .map(|y| (0..buffer.area.width).map(|x| buffer[(x, y)].symbol()).collect::<String>())
            .collect::<Vec<_>>()
            .join("\n")
    }

    /// The middle of a pane's text area.
    fn inside(app: &App, pane: Pane) -> (u16, u16) {
        let inner = app.views[pane.index()].inner;
        (inner.x + inner.width / 2, inner.y + 1)
    }

    #[test]
    fn the_dashboard_shows_every_box_on_a_big_screen() {
        let (app, t) = app();
        let s = screen(&t);
        for want in [
            "Dịch vụ",
            "1 Phiên (3)",
            "2 Hội thoại",
            "3 Log API",
            "4 Voice gate",
            "5 ‹ › Đơn hôm nay",
            "6 Camera",
            "GPU",
            "Mọi thứ ổn",
        ] {
            assert!(s.contains(want), "missing {want:?} in\n{s}");
        }
        assert!(PANES.iter().all(|p| app.frames.panes[p.index()].width > 0));
    }

    #[test]
    fn a_small_screen_shows_one_pane_at_a_time() {
        let (mut app, mut t) = app_at(90, 24);
        assert!(!app.dashboard);
        let s = screen(&t);
        assert!(s.contains("1 Phiên") && !s.contains("5 ‹ › Đơn hôm nay"), "{s}");
        press(&mut app, &mut t, KeyCode::Char('5'));
        let s = screen(&t);
        assert!(s.contains("5 ‹ › Đơn hôm nay") && !s.contains("1 Phiên"), "{s}");
        press(&mut app, &mut t, KeyCode::Tab);
        assert!(screen(&t).contains("6 Camera"));
    }

    #[test]
    fn every_old_tab_is_reachable_by_zoom() {
        let (mut app, mut t) = app();
        for (key, want) in [
            ('2', "lệnh công cụ"),                      // the conversation in detail
            ('3', "Phiên này trước lần khởi động API"), // the session's own log
            ('4', "Không có log voice gate"),
            ('5', "Đơn hôm nay: 40"),
            ('6', "Khoảng cách 5 phút"),
        ] {
            press(&mut app, &mut t, KeyCode::Char(key));
            press(&mut app, &mut t, KeyCode::Char('z'));
            assert!(app.zoomed().is_some());
            let s = screen(&t);
            if key == '6' {
                assert!(s.contains("API chưa chạy") || s.contains(want), "{s}");
            } else {
                assert!(s.contains(want), "{key}: missing {want:?} in\n{s}");
            }
            press(&mut app, &mut t, KeyCode::Char('z'));
            assert!(app.zoomed().is_none(), "z toggles back");
        }
        press(&mut app, &mut t, KeyCode::Char('2'));
        press(&mut app, &mut t, KeyCode::Char('z'));
        press(&mut app, &mut t, KeyCode::Char('c')); // only the chat
        assert!(screen(&t).contains("· Chat ·") && !screen(&t).contains("lệnh công cụ"));
        press(&mut app, &mut t, KeyCode::Char('c')); // the old full text
        assert!(screen(&t).contains("Đầy đủ") && screen(&t).contains("khách nói"));
        press(&mut app, &mut t, KeyCode::Char('c')); // and round to the detail
        assert_eq!(app.talk, Talk::Detail);
    }

    #[test]
    fn the_keys_move_focus_and_enter_opens_the_conversation() {
        let (mut app, mut t) = app();
        assert_eq!(app.focus, Pane::Sessions);
        press(&mut app, &mut t, KeyCode::Tab);
        assert_eq!(app.focus, Pane::Chat);
        press(&mut app, &mut t, KeyCode::BackTab);
        press(&mut app, &mut t, KeyCode::BackTab);
        assert_eq!(app.focus, Pane::Camera, "focus wraps round");
        press(&mut app, &mut t, KeyCode::Char('1'));
        press(&mut app, &mut t, KeyCode::Enter);
        assert_eq!(app.focus, Pane::Chat);
        press(&mut app, &mut t, KeyCode::Esc);
        assert_eq!(app.focus, Pane::Sessions);
        press(&mut app, &mut t, KeyCode::F(5));
        assert_eq!(app.focus, Pane::Orders, "F1-F6 are the numbers 1-6");
        assert!(!app.key(KeyEvent::from(KeyCode::F(10))));
    }

    #[test]
    fn j_and_k_pick_sessions_on_the_list_and_move_the_cursor_in_a_pane() {
        let (mut app, mut t) = app();
        press(&mut app, &mut t, KeyCode::Char('j'));
        assert_eq!(app.selected.as_deref(), Some("id1"));
        assert!(!app.follow);
        assert!(screen(&t).contains("Trà đào cam sả"));
        press(&mut app, &mut t, KeyCode::Char('5'));
        press(&mut app, &mut t, KeyCode::Char('j'));
        assert_eq!(app.views[Pane::Orders.index()].cursor, 1);
        assert_eq!(app.selected.as_deref(), Some("id1"), "the session did not change");
    }

    #[test]
    fn the_filter_ignores_accents_and_takes_every_key_while_typing() {
        let (mut app, mut t) = app();
        press(&mut app, &mut t, KeyCode::Char('/'));
        type_text(&mut app, &mut t, "ca phe q l z");
        assert!(app.filtering && app.filter == "ca phe q l z", "q, l and z are text now");
        assert!(!lang::english());
        for _ in 0..6 {
            press(&mut app, &mut t, KeyCode::Backspace);
        }
        assert_eq!(app.filter, "ca phe");
        let s = screen(&t);
        assert!(s.contains("1 Phiên /ca phe▌ (1)"), "{s}");
        press(&mut app, &mut t, KeyCode::Enter);
        assert!(!app.filtering);
        assert_eq!(app.row_index(), Some(0));
        assert!(screen(&t).contains("cà phê sữa"));
        // a word that only the third session has, found through its words and without accents
        press(&mut app, &mut t, KeyCode::Char('/'));
        for _ in 0..6 {
            press(&mut app, &mut t, KeyCode::Backspace);
        }
        type_text(&mut app, &mut t, "thanh TOAN");
        press(&mut app, &mut t, KeyCode::Enter);
        assert_eq!(app.row_index(), Some(2));
        assert_eq!(app.visible().len(), 1);
        press(&mut app, &mut t, KeyCode::Esc); // clears the filter, does not quit
        assert!(app.filter.is_empty());
        assert_eq!(app.visible().len(), 3);
    }

    #[test]
    fn the_filter_selects_by_the_filtered_list() {
        let (mut app, mut t) = app();
        press(&mut app, &mut t, KeyCode::Char('/'));
        type_text(&mut app, &mut t, "qr");
        press(&mut app, &mut t, KeyCode::Enter);
        press(&mut app, &mut t, KeyCode::Char('j')); // nowhere else to go
        assert_eq!(app.selected.as_deref(), Some("id2"));
        let inner = app.views[0].inner;
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), inner.x + 3, inner.y + 1);
        assert_eq!(app.selected.as_deref(), Some("id2"), "the first row of the list is the match");
    }

    #[test]
    fn a_click_lands_in_the_pane_under_it() {
        let (mut app, mut t) = app();
        let (x, y) = inside(&app, Pane::Orders);
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), x, y);
        assert_eq!(app.focus, Pane::Orders);
        let (x, y) = inside(&app, Pane::Log);
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), x, y);
        assert_eq!(app.focus, Pane::Log);
        let inner = app.views[0].inner;
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), inner.x + 2, inner.y + 2);
        assert_eq!((app.focus, app.selected.as_deref()), (Pane::Sessions, Some("id1")));
    }

    /// Three sessions today and one a day and a half before, as a tree.
    fn tree_app() -> (App, Terminal<TestBackend>) {
        let (mut app, mut t) = app();
        app.tree = true;
        let mut data = Data::empty();
        data.rows = vec![row(0, "a"), row(1, "b"), row(2, "c"), row(200, "d")];
        data.orders = Vec::new();
        data.version = 2;
        app.data = Arc::new(data);
        redraw(&mut app, &mut t);
        (app, t)
    }

    #[test]
    fn the_tree_lists_the_newest_month_week_and_day_open_and_older_ones_closed() {
        let (app, t) = tree_app();
        let text = screen(&t);
        assert!(text.contains("p phiên h có nói đ đơn ✓ trả"), "{text}");
        // the sessions of the newest day show, the older day is a closed group of one session
        let groups = text.lines().filter(|l| l.contains('▾') || l.contains('▸')).count();
        assert!(groups >= 3, "{text}");
        assert!(text.contains("▸"), "{text}");
        assert!(text.contains("lượt"), "{text}");
        assert!(app.follow);
    }

    #[test]
    fn right_and_left_open_and_close_groups_and_enter_on_a_group_folds_it() {
        let (mut app, mut t) = tree_app();
        let before = app.entries().len();
        // up to the day group of the session list's first session, then close it with `←`
        press(&mut app, &mut t, KeyCode::Char('k'));
        assert!(app.on_group.is_some(), "the cursor is on a group");
        let key = app.on_group.clone().unwrap();
        press(&mut app, &mut t, KeyCode::Left);
        assert!(app.entries().len() < before, "the day closed");
        assert_eq!(app.on_group.as_deref(), Some(key.as_str()));
        press(&mut app, &mut t, KeyCode::Right);
        assert_eq!(app.entries().len(), before, "`→` opened it again");
        // `←` on a session goes to the group over it
        press(&mut app, &mut t, KeyCode::Right); // the first session
        assert!(app.on_group.is_none());
        press(&mut app, &mut t, KeyCode::Left);
        assert_eq!(app.on_group.as_deref(), Some(key.as_str()));
        // Enter folds a group instead of opening the conversation
        press(&mut app, &mut t, KeyCode::Enter);
        assert!(app.entries().len() < before);
        assert_eq!(app.focus, Pane::Sessions);
    }

    #[test]
    fn a_click_on_a_group_folds_it_and_t_switches_to_the_flat_list() {
        let (mut app, mut t) = tree_app();
        let before = app.entries().len();
        let inner = app.views[0].inner;
        // the second line below the heading is the week, the first is the month
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), inner.x + 2, inner.y + 1);
        assert!(app.entries().len() < before, "the month closed: {:?}", app.entries().len());
        press(&mut app, &mut t, KeyCode::Char('t'));
        assert!(!app.tree);
        assert_eq!(app.entries().len(), 4, "the flat list has the four sessions");
    }

    #[test]
    fn an_order_of_a_closed_day_opens_the_groups_over_its_session() {
        let (mut app, mut t) = tree_app();
        let older = app.data.rows[3].session.started;
        assert!(!app.entries().iter().any(|e| matches!(e, Entry::Row(3))));
        let mut data = Data::empty();
        data.rows = app.data.rows.iter().map(|r| row_like(r)).collect();
        data.orders = Vec::new();
        data.all = Arc::new(vec![crate::orders::Order {
            created: older + chrono::Duration::seconds(5),
            card: None,
            lines: "1x Cà phê".into(),
            total: 40_000,
            paid: true,
            payment: "paid".into(),
            fulfillment: "tại quán".into(),
            slug: String::new(),
            print: String::new(),
        }]);
        data.version = 3;
        app.data = Arc::new(data);
        app.day = Some(crate::clock::date(&older));
        redraw(&mut app, &mut t);
        assert!(app.open_order(2));
        assert_eq!(app.selected.as_deref(), Some("id200"));
        assert!(app.entries().iter().any(|e| matches!(e, Entry::Row(3))), "its day is open now");
    }

    #[test]
    fn an_order_opens_the_session_it_was_made_in() {
        let (mut app, mut t) = app();
        let started = app.data.rows[2].session.started;
        std::sync::Arc::get_mut(&mut app.data).unwrap().orders[3].created =
            started + chrono::Duration::seconds(5);
        press(&mut app, &mut t, KeyCode::Char('5'));
        for _ in 0..8 {
            press(&mut app, &mut t, KeyCode::Char('j')); // title, blank, then two lines an order
        }
        assert_eq!(app.views[Pane::Orders.index()].cursor, 8);
        press(&mut app, &mut t, KeyCode::Enter);
        assert_eq!(app.selected.as_deref(), Some("id2"));
        assert_eq!(app.focus, Pane::Chat);
        assert_eq!(app.views[Pane::Orders.index()].cursor, 8, "the orders stay where they were");
        assert!(screen(&t).contains("Mình muốn QR thanh toán"));
        // an order outside every session says so and changes nothing
        std::sync::Arc::get_mut(&mut app.data).unwrap().orders[5].created =
            started - chrono::Duration::hours(5);
        assert!(!app.open_order(12));
        assert_eq!(app.selected.as_deref(), Some("id2"));
        assert!(app.notice.is_some());
        // the title line is no order
        assert!(!app.open_order(0));
    }

    #[test]
    fn clicking_an_order_selects_its_session_and_a_double_click_opens_the_talk() {
        let (mut app, mut t) = app();
        let started = app.data.rows[1].session.started;
        std::sync::Arc::get_mut(&mut app.data).unwrap().orders[3].created =
            started + chrono::Duration::seconds(5);
        press(&mut app, &mut t, KeyCode::Char('5'));
        let inner = app.views[Pane::Orders.index()].inner;
        let (x, y) = (inner.x + 4, inner.y + 8);
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), x, y);
        mouse(&mut app, &mut t, MouseEventKind::Up(MouseButton::Left), x, y);
        assert_eq!((app.focus, app.selected.as_deref()), (Pane::Orders, Some("id1")));
        assert!(!app.follow);
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), x, y);
        assert_eq!(app.focus, Pane::Chat, "a double click opens the conversation");
        // a filter that hides the session gives way
        app.filter = "zzz".into();
        app.matches = None;
        assert!(app.open_order(8));
        assert!(app.filter.is_empty());
    }

    #[test]
    fn the_orders_pane_steps_through_the_days_that_have_orders() {
        let (mut app, mut t) = app();
        let now = crate::clock::now();
        let (near, far) = (now - chrono::Duration::days(1), now - chrono::Duration::days(5));
        let date = |d: &crate::clock::Dt| crate::clock::date(d);
        {
            let data = Arc::get_mut(&mut app.data).unwrap();
            let mut all = data.orders.clone();
            for (n, created) in [near, near, far].into_iter().enumerate() {
                let lines = format!("{n}x Matcha");
                all.push(crate::orders::Order { created, lines, ..all[0].clone() });
            }
            data.all = Arc::new(all);
            // the oldest session ran when the oldest order was made
            let session = Arc::get_mut(&mut data.rows[2].session).unwrap();
            session.started = far - chrono::Duration::seconds(5);
            data.rows[2].ended = far;
        }
        press(&mut app, &mut t, KeyCode::Char('5'));
        press(&mut app, &mut t, KeyCode::Char('['));
        assert_eq!(app.day, Some(date(&near)));
        let title = near.format("%d/%m").to_string();
        assert!(screen(&t).contains(&format!("Đơn {title} · 2")), "{}", screen(&t));
        assert!(screen(&t).contains("Đơn hôm nay 40"), "the header stays on today");
        press(&mut app, &mut t, KeyCode::Char('['));
        press(&mut app, &mut t, KeyCode::Char('['));
        assert_eq!(app.day, Some(date(&far)), "the oldest day is the end");
        assert!(app.notice.is_some());
        // an old order opens its session
        press(&mut app, &mut t, KeyCode::Char('j'));
        press(&mut app, &mut t, KeyCode::Char('j'));
        press(&mut app, &mut t, KeyCode::Enter);
        assert_eq!(app.selected.as_deref(), Some("id2"));
        press(&mut app, &mut t, KeyCode::Char('5'));
        press(&mut app, &mut t, KeyCode::Char(']'));
        press(&mut app, &mut t, KeyCode::Char(']'));
        assert_eq!(app.day, None);
        assert!(screen(&t).contains("2x Matcha"), "the old session's talk lists its order");
        // a date typed in the search goes to that day
        press(&mut app, &mut t, KeyCode::Char('/'));
        for c in far.format("%d/%m").to_string().chars() {
            press(&mut app, &mut t, KeyCode::Char(c));
        }
        press(&mut app, &mut t, KeyCode::Enter);
        assert_eq!(app.day, Some(date(&far)));
        assert!(app.views[Pane::Orders.index()].find.is_empty());
        press(&mut app, &mut t, KeyCode::Char('t'));
        assert_eq!(app.day, None);
        // the arrows in the title take clicks
        let rect = app.frames.panes[Pane::Orders.index()];
        assert_eq!(t.backend().buffer()[(rect.x + 4, rect.y)].symbol(), "‹");
        assert_eq!(t.backend().buffer()[(rect.x + 6, rect.y)].symbol(), "›");
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), rect.x + 4, rect.y);
        assert_eq!(app.day, Some(date(&near)));
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), rect.x + 6, rect.y);
        assert_eq!(app.day, None);
    }

    #[test]
    fn slash_in_a_pane_finds_there_and_n_walks_the_matches() {
        let (mut app, mut t) = app();
        let orders = Pane::Orders.index();
        press(&mut app, &mut t, KeyCode::Char('5'));
        press(&mut app, &mut t, KeyCode::Char('/'));
        assert!(!app.filtering, "the session filter is for the list");
        for c in "3x ca phe".chars() {
            press(&mut app, &mut t, KeyCode::Char(c));
        }
        // orders 3, 13, 23 and 33, two lines each below a title and a blank line
        assert_eq!(app.views[orders].hits, [8, 28, 48, 68]);
        assert_eq!(app.views[orders].cursor, 8);
        assert!(screen(&t).contains("/3x ca phe  1/4"), "{}", screen(&t));
        let inner = app.views[orders].inner;
        let row = inner.y + (8 - app.views[orders].scroll) as u16;
        let lit = (inner.x..inner.x + inner.width)
            .filter(|&x| t.backend().buffer()[(x, row)].bg == Color::Yellow)
            .count();
        assert!(lit > 0, "the match, or the … hiding it, is lit");
        // every key is the search's while it is typed
        press(&mut app, &mut t, KeyCode::Char('q'));
        assert!(screen(&t).contains("không thấy"));
        press(&mut app, &mut t, KeyCode::Backspace);
        press(&mut app, &mut t, KeyCode::Enter);
        press(&mut app, &mut t, KeyCode::Char('n'));
        assert_eq!(app.views[orders].cursor, 28);
        press(&mut app, &mut t, KeyCode::Char('N'));
        press(&mut app, &mut t, KeyCode::Char('N'));
        assert_eq!(app.views[orders].cursor, 68, "it goes round");
        assert!(screen(&t).contains("4/4"));
        // Esc drops the search first, then leaves the pane
        press(&mut app, &mut t, KeyCode::Esc);
        assert!(app.views[orders].find.is_empty() && app.focus == Pane::Orders);
        assert!(!screen(&t).contains("/3x ca phe"));
        press(&mut app, &mut t, KeyCode::Esc);
        assert_eq!(app.focus, Pane::Sessions);
    }

    #[test]
    fn a_search_in_the_talk_starts_from_the_newest_and_goes_live_again_when_dropped() {
        let (mut app, mut t) = app();
        press(&mut app, &mut t, KeyCode::Char('2'));
        press(&mut app, &mut t, KeyCode::Char('/'));
        assert!(!app.follow);
        for c in "ca phe".chars() {
            press(&mut app, &mut t, KeyCode::Char(c));
        }
        let view = &app.views[Pane::Chat.index()];
        assert_eq!(view.hits.last(), Some(&view.cursor));
        press(&mut app, &mut t, KeyCode::Esc);
        assert!(app.follow && app.finding.is_none());
    }

    #[test]
    fn dragging_in_a_pane_chooses_characters_and_copies_on_release() {
        let (mut app, mut t) = app();
        let inner = app.views[Pane::Orders.index()].inner;
        let shown = app.views[Pane::Orders.index()].shown.clone();
        // from the 5th cell of the first line to the 9th cell of the third
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), inner.x + 4, inner.y);
        mouse(&mut app, &mut t, MouseEventKind::Drag(MouseButton::Left), inner.x + 8, inner.y + 2);
        mouse(&mut app, &mut t, MouseEventKind::Up(MouseButton::Left), inner.x + 8, inner.y + 2);
        let want = [
            cut_cells(&shown[0].0, 4, 999),
            shown[1].0.trim_end().to_string(),
            cut_cells(&shown[2].0, 0, 9).trim_end().to_string(),
        ]
        .join("\n");
        assert_eq!(copied(), vec![want]);
        assert!(screen(&t).contains("Đã chép 3 dòng"));
    }

    #[test]
    fn a_drag_inside_one_line_copies_just_those_characters() {
        let (mut app, mut t) = app();
        let inner = app.views[Pane::Orders.index()].inner;
        let first = app.views[Pane::Orders.index()].shown[0].0.clone();
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), inner.x + 7, inner.y);
        mouse(&mut app, &mut t, MouseEventKind::Drag(MouseButton::Left), inner.x + 11, inner.y);
        mouse(&mut app, &mut t, MouseEventKind::Up(MouseButton::Left), inner.x + 11, inner.y);
        assert_eq!(copied(), vec![cut_cells(&first, 7, 12)]);
        assert!(screen(&t).contains("Đã chép 5 ký tự"));
        // only the dragged cells are marked
        let buffer = t.backend().buffer();
        let marked = |x: u16| buffer[(inner.x + x, inner.y)].bg == Color::Indexed(24);
        assert!(!marked(6) && marked(7) && marked(11) && !marked(12));
    }

    #[test]
    fn a_double_click_takes_a_word_and_a_triple_click_the_line() {
        let (mut app, mut t) = app();
        let (x, y) = {
            let inner = app.views[Pane::Orders.index()].inner;
            (inner.x, inner.y)
        };
        let first = app.views[Pane::Orders.index()].shown[0].0.clone();
        // "Đơn hôm nay: 40, đã trả tiền 20": the word "hôm" starts at cell 4
        let click = |app: &mut App, t: &mut Terminal<TestBackend>| {
            mouse(app, t, MouseEventKind::Down(MouseButton::Left), x + 5, y);
            mouse(app, t, MouseEventKind::Up(MouseButton::Left), x + 5, y);
        };
        click(&mut app, &mut t);
        assert!(copied().is_empty(), "a click only moves the cursor");
        click(&mut app, &mut t);
        assert_eq!(copied(), vec!["hôm".to_string()], "{first}");
        click(&mut app, &mut t);
        assert_eq!(copied(), vec![first.trim_end().to_string()]);
    }

    #[test]
    fn the_wheel_scrolls_only_the_pane_under_it() {
        let (mut app, mut t) = app();
        let (x, y) = inside(&app, Pane::Orders);
        let chat = app.views[Pane::Chat.index()].scroll;
        mouse(&mut app, &mut t, MouseEventKind::ScrollDown, x, y);
        assert_eq!(app.views[Pane::Orders.index()].scroll, 3);
        assert_eq!(app.views[Pane::Chat.index()].scroll, chat);
        assert_eq!(app.focus, Pane::Sessions, "the wheel does not move the focus");
    }

    #[test]
    fn v_then_y_copies_the_chosen_lines_and_capital_y_all_of_them() {
        let (mut app, mut t) = app();
        press(&mut app, &mut t, KeyCode::Char('5'));
        press(&mut app, &mut t, KeyCode::Char('v'));
        press(&mut app, &mut t, KeyCode::Char('j'));
        press(&mut app, &mut t, KeyCode::Char('y'));
        let shown = app.views[Pane::Orders.index()].shown.clone();
        let want = shown[..2].iter().map(|(s, _)| s.trim_end()).collect::<Vec<_>>().join("\n");
        assert_eq!(copied(), vec![want]);
        press(&mut app, &mut t, KeyCode::Char('Y'));
        assert_eq!(copied()[0].lines().count(), shown.len());
    }

    #[test]
    fn l_switches_the_language_and_the_label_can_be_clicked() {
        let (mut app, mut t) = app();
        assert!(screen(&t).contains(" VI "));
        press(&mut app, &mut t, KeyCode::Char('l'));
        let english = screen(&t);
        assert!(english.contains("Orders today") && english.contains(" EN "), "{english}");
        assert!(english.contains("2 Conversation") && english.contains("All good"), "{english}");
        let lang_at = app.frames.lang;
        mouse(&mut app, &mut t, MouseEventKind::Down(MouseButton::Left), lang_at.x + 1, 0);
        assert!(screen(&t).contains("Đơn hôm nay") && !lang::english());
    }

    #[test]
    fn an_alert_shows_when_a_service_is_down_and_the_avatar_is_not_one() {
        let (mut app, mut t) = app();
        assert!(screen(&t).contains("Mọi thứ ổn"), "the avatar being off is no alert");
        let mut data = Data::empty();
        data.services = vec![("API", 8080, false)];
        data.history = vec![vec![false]];
        data.gpu = Gpu::Failed("NVML".into());
        data.version = 2;
        app.data = Arc::new(data);
        redraw(&mut app, &mut t);
        let s = screen(&t);
        assert!(s.contains("API không chạy") && s.contains("(+1)"), "{s}");
        assert!(s.contains("GPU lỗi: NVML"), "{s}");
    }
}
