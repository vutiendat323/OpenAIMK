//! The right pane: lines of text with a style, for each tab.

use crate::clock;
use crate::gate::{gate_files, gate_summary, truthy, GateNow};
use crate::gpu::Gpu;
use crate::model::{Data, PresenceData, Row};
use crate::orders::{show, Order};
use crate::sessions::Who;
use crate::text::{collapse, fit, fmt_g, money, round_even, wrap};
use chrono::{Duration, NaiveDate};
use serde_json::Value;
use std::path::Path;

pub const PRESENCE_S: f64 = 0.5; // the chart's seconds per column
const CHART_TOP_M: f64 = 2.0;
/// The width of the label in front of a strip of the voice gate box.
const LABEL: usize = 8;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Style {
    Plain,
    Dim,
    Title,
    Guest,
    Trend,
    Codex,
    Tool,
    Good,
    Bad,
}

pub type Out = Vec<(String, Style)>;

fn plain(text: impl Into<String>, style: Style) -> (String, Style) {
    (text.into(), style)
}

fn blank() -> (String, Style) {
    plain("", Style::Plain)
}

/// The chosen tab's lines for `row`, wrapped or cut to `cells` columns.
pub fn lines(
    tab: usize,
    data: &Data,
    presence: &PresenceData,
    runtime: &Path,
    row: Option<&Row>,
    cells: usize,
) -> Out {
    match tab {
        4 => return orders(&data.orders, None, row, cells),
        5 => return distance(data, presence, cells),
        _ => {}
    }
    let Some(row) = row else {
        return vec![plain(t!("Chưa có phiên nào.", "No sessions yet."), Style::Dim)];
    };
    let first = row.session.started - Duration::seconds(5);
    let last = row.ended + Duration::seconds(60);
    let name = if row.session.name.is_empty() {
        t!("(không tên)", "(unnamed)")
    } else {
        &row.session.name
    };
    let mut out = vec![
        plain(
            t!(
                format!(
                    "Phiên {} – {}  ·  khách nói {} lần  ·  {name}",
                    row.session.started.format("%d/%m %H:%M:%S"),
                    clock::hms(&row.ended),
                    row.turns
                ),
                format!(
                    "Session {} – {}  ·  guest spoke {} times  ·  {name}",
                    row.session.started.format("%d/%m %H:%M:%S"),
                    clock::hms(&row.ended),
                    row.turns
                )
            ),
            Style::Title,
        ),
        plain(row.session.path.display().to_string(), Style::Dim),
        blank(),
    ];
    match tab {
        0 | 1 => out.extend(timeline(row, tab == 0, cells)),
        2 => {
            if data.log_start.is_none_or(|start| row.ended < start) {
                out.push(plain(
                    t!(
                        "Phiên này trước lần khởi động API hiện tại: log API không có ngày,",
                        "This session is from before the current API start: the API log has no dates,"
                    ),
                    Style::Dim,
                ));
                out.push(plain(
                    t!("nên không lọc được dòng của nó.", "so its lines cannot be filtered."),
                    Style::Dim,
                ));
                return out;
            }
            let found = data.log_between(first, last);
            if found.is_empty() {
                out.push(plain(
                    t!(
                        "Không có dòng log nào trong khoảng giờ của phiên.",
                        "No log lines within the session's time span."
                    ),
                    Style::Dim,
                ));
                return out;
            }
            for (text, repeats) in collapse(found) {
                let mut style = if text.contains("ERROR") || text.contains("rejected") {
                    Style::Bad
                } else {
                    Style::Plain
                };
                if text.contains("Kiosk guest") {
                    style = Style::Guest;
                } else if text.contains("Merchant checkout") {
                    style = Style::Codex;
                }
                let text = if repeats > 1 {
                    t!(
                        format!("{text}   (lặp lại ×{repeats})"),
                        format!("{text}   (repeated ×{repeats})")
                    )
                } else {
                    text
                };
                out.extend(wrap(&text, cells).into_iter().map(|part| (part, style)));
            }
        }
        _ => {
            let files = gate_files(&runtime.join("voice-gate"), first, last);
            if files.is_empty() {
                out.push(plain(
                    t!(
                        "Không có log voice gate cho phiên này (chỉ giữ 30 file mới nhất).",
                        "No voice gate log for this session (only the newest 30 files are kept)."
                    ),
                    Style::Dim,
                ));
                return out;
            }
            out.push(plain(
                t!(
                    "+ cho qua   - chặn   (mỗi dòng: một chuỗi gói cùng quyết định)",
                    "+ passed   - blocked   (each line: a run of packets with the same decision)"
                ),
                Style::Dim,
            ));
            out.push(blank());
            for path in files {
                for text in gate_summary(&path) {
                    let style = if text.contains(" + ") {
                        Style::Good
                    } else if text.contains(" - ") {
                        Style::Bad
                    } else {
                        Style::Title
                    };
                    let style = if text.starts_with("  ") { style } else { Style::Title };
                    out.push((fit(&text, cells), style));
                }
                out.push(blank());
            }
        }
    }
    out
}

fn timeline(row: &Row, chat: bool, cells: usize) -> Out {
    let mut out = Vec::new();
    for line in row.lines.iter() {
        if chat && !matches!(line.who, Who::Guest | Who::Trend) {
            continue;
        }
        let mut text = line.text.as_str();
        let cut;
        if line.who == Who::Result && text.chars().count() > 300 {
            cut = format!("{} …", text.chars().take(300).collect::<String>());
            text = &cut;
        }
        let prefix = format!("{}  {:8} ", line.at, line.who.label());
        let pad = prefix.chars().count();
        let parts = wrap(text, cells.saturating_sub(pad));
        let style = match line.who {
            Who::Guest => Style::Guest,
            Who::Trend => Style::Trend,
            Who::Codex => Style::Codex,
            Who::Tool => Style::Tool,
            Who::Kiosk | Who::Result => Style::Dim,
        };
        out.push((format!("{prefix}{}", parts[0]), style));
        out.extend(parts[1..].iter().map(|part| (format!("{}{part}", " ".repeat(pad)), style)));
    }
    if out.is_empty() {
        out.push(plain(
            t!("Phiên này chưa có lời nào.", "Nothing was said in this session yet."),
            Style::Dim,
        ));
    }
    out
}

/// The orders of `day` (None: today): a title, a blank line, then two lines to an order.
pub fn orders(orders: &[Order], day: Option<NaiveDate>, row: Option<&Row>, cells: usize) -> Out {
    let (count, paid) = (orders.len(), orders.iter().filter(|o| o.paid).count());
    let title = match day.map(|d| d.format("%d/%m/%Y")) {
        None => t!(
            format!("Đơn hôm nay: {count}, đã trả tiền {paid}"),
            format!("Orders today: {count}, paid {paid}")
        ),
        Some(day) => t!(
            format!("Đơn ngày {day}: {count}, đã trả tiền {paid}"),
            format!("Orders of {day}: {count}, paid {paid}")
        ),
    };
    let mut out = vec![plain(title, Style::Title), blank()];
    for order in orders {
        let mine = row.is_some_and(|r| crate::model::holds(r, &order.created));
        let style = if order.paid {
            Style::Good
        } else if order.print.starts_with("abandon") {
            Style::Bad
        } else {
            Style::Plain
        };
        let card = order.card.as_deref().filter(|c| !matches!(*c, "" | "0")).unwrap_or("-");
        let fulfillment = match order.fulfillment.as_str() {
            "mang đi" => t!("mang đi", "takeaway"),
            "tại quán" => t!("tại quán", "dine-in"),
            other => other,
        };
        let text = format!(
            "{}  {} {card:>2}  {:>9}đ  {:<9} {:<8} {}",
            clock::hms(&order.created),
            t!("thẻ", "card"),
            money(order.total),
            order.payment,
            fulfillment,
            order.lines
        );
        out.push((
            fit(
                &format!(
                    "{text}{}",
                    if mine { t!("  ◀ phiên này", "  ◀ this session") } else { "" }
                ),
                cells,
            ),
            style,
        ));
        let slug = if order.slug.is_empty() { "-" } else { &order.slug };
        let print = if order.print.is_empty() { "-" } else { &order.print };
        out.push((
            fit(
                &t!(
                    format!("          bên quán {slug}   in: {print}"),
                    format!("          merchant {slug}   print: {print}")
                ),
                cells,
            ),
            Style::Dim,
        ));
    }
    if orders.is_empty() {
        let none = match day {
            None => t!("Chưa có đơn nào hôm nay.", "No orders today."),
            Some(_) => t!("Ngày này không có đơn.", "No orders on this day."),
        };
        out.push(plain(none, Style::Dim));
    }
    out
}

/// A 0..top metre bar: the nearest person (●), the start distance (│) and the stay distance (┆).
pub fn gauge(distance: Option<f64>, start: f64, stay: f64, cells: usize, top: f64) -> [String; 2] {
    let cells = cells.max(20);
    let column = |metres: f64| {
        round_even(metres / top * (cells - 1) as f64).clamp(0, cells as i64 - 1) as usize
    };
    let mut bar = vec!['─'; cells];
    bar[column(start)] = '│';
    bar[column(stay)] = '┆';
    if let Some(d) = distance.filter(|d| *d != 0.0) {
        for mark in bar.iter_mut().take(column(d)) {
            if *mark == '─' {
                *mark = '━';
            }
        }
        bar[column(d)] = '●';
    }
    let mut scale = vec![' '; cells];
    for i in 0..=((top * 2.0) as i64) {
        let metres = i as f64 / 2.0;
        let label: Vec<char> = format!("{}m", fmt_g(metres)).chars().collect();
        let x = column(metres).min(cells - label.len());
        scale[x..x + label.len()].copy_from_slice(&label);
    }
    [bar.into_iter().collect(), scale.into_iter().collect()]
}

/// The last distances as a chart, newest on the right; ─ is the start distance, ┄ the stay
/// distance, a blank column a reading with nobody in front of the camera. A row is labelled with
/// its lower bound and holds the distances from it up to the next row's.
pub fn distance_chart(
    samples: &[Option<f64>],
    start: f64,
    stay: f64,
    cells: usize,
    rows: usize,
    top: f64,
) -> Vec<String> {
    let columns = cells.saturating_sub(22).max(10);
    let tail = &samples[samples.len().saturating_sub(columns)..];
    let mut shown = vec![None; columns - tail.len()];
    shown.extend_from_slice(tail);
    let step = top / rows as f64;
    let mut out = Vec::new();
    for r in 0..rows {
        let low = top - (r + 1) as f64 * step;
        let high = low + step;
        let mut line = String::new();
        for value in &shown {
            line.push(match value {
                Some(v) if *v != 0.0 && low <= v.min(top - 1e-9) && v.min(top - 1e-9) < high => '●',
                _ if low <= start && start < high => '─',
                _ if low <= stay && stay < high => '┄',
                _ => ' ',
            });
        }
        let mark = if low <= start && start < high {
            t!(" ◀ mở phiên", " ◀ opens session")
        } else if low <= stay && stay < high {
            t!(" ◀ giữ phiên", " ◀ keeps session")
        } else {
            ""
        };
        out.push(format!("{low:4.1}m │{line}{mark}"));
    }
    out.push(format!("      └{}", "─".repeat(columns)));
    out
}

fn num(v: Option<&Value>) -> Option<f64> {
    v.and_then(Value::as_f64).filter(|x| *x != 0.0)
}

fn py(v: Option<&Value>) -> String {
    show(v).unwrap_or_else(|| "None".into())
}

fn distance(data: &Data, presence: &PresenceData, cells: usize) -> Out {
    let Some(p) = &presence.presence else {
        return vec![plain(
            t!(
                "Không đọc được /api/kiosk/status: API chưa chạy?",
                "Cannot read /api/kiosk/status: is the API running?"
            ),
            Style::Bad,
        )];
    };
    let timing = &data.timing;
    let start =
        num(p.get("threshold_m")).or_else(|| num(timing.get("presence_distance_m"))).unwrap_or(0.6);
    let stay = num(p.get("stay_m")).or_else(|| num(timing.get("presence_stay_m"))).unwrap_or(1.0);
    let enter = timing.get("enter_seconds").or_else(|| p.get("enter_seconds"));
    let leave = timing.get("leave_seconds");
    let null = Value::Null;
    let last = p.get("last").filter(|l| truthy(Some(l))).unwrap_or(&null);
    let distance = presence.nearest();
    let top = CHART_TOP_M.max(stay + 0.5);
    let (place, style) = match distance {
        None => (t!("không có ai trước camera", "nobody in front of the camera"), Style::Dim),
        Some(d) if d < start => {
            (t!("trong vùng MỞ PHIÊN", "inside the OPEN-SESSION zone"), Style::Good)
        }
        Some(d) if d < stay => (
            t!(
                "vùng GIỮ PHIÊN (chỉ giữ phiên đang mở, không mở phiên mới)",
                "KEEP-SESSION zone (only keeps an open session, never opens one)"
            ),
            Style::Codex,
        ),
        Some(_) => (
            t!(
                "NGOÀI vùng (khách trong phiên ở đây quá lâu là rời đi)",
                "OUTSIDE the zones (a guest in a session here for too long counts as gone)"
            ),
            Style::Bad,
        ),
    };
    let session = if truthy(p.get("active")) || truthy(p.get("session_active")) {
        t!(
            format!("đang mở, khách track {}", py(p.get("track_id"))),
            format!("open, guest track {}", py(p.get("track_id")))
        )
    } else {
        t!("không có phiên", "no session").to_string()
    };
    let nearest = distance.map_or("—".to_string(), |d| format!("{d:.2} m"));
    let mut out = vec![
        plain(
            t!(
                "Camera (Visual): người gần nhất so với hai mốc khoảng cách",
                "Camera (Visual): the nearest person against the two distance marks"
            ),
            Style::Title,
        ),
        blank(),
        plain(
            t!(
                format!("Gần nhất: {nearest}   →  {place}"),
                format!("Nearest: {nearest}   →  {place}")
            ),
            style,
        ),
        plain(
            {
                let event = show(last.get("event")).unwrap_or_else(|| {
                    if last.get("event").is_some() {
                        "None".into()
                    } else {
                        "?".into()
                    }
                });
                let (track, age) = (py(last.get("track")), py(last.get("age_s")));
                t!(
                    format!("Phiên: {session}   ·   lần đo cuối: {event}, track {track}, trễ {age} s"),
                    format!("Session: {session}   ·   last reading: {event}, track {track}, age {age} s")
                )
            },
            Style::Plain,
        ),
        blank(),
    ];
    out.extend(
        gauge(distance, start, stay, cells.saturating_sub(2), top)
            .into_iter()
            .map(|l| plain(l, Style::Trend)),
    );
    out.extend([
        blank(),
        plain(
            t!(
                format!("│ Khoảng cách (mở phiên) {start:.2} m: đứng gần hơn mức này {} s thì mở phiên", py(enter)),
                format!("│ Distance (open session) {start:.2} m: standing closer than this for {} s opens a session", py(enter))
            ),
            Style::Good,
        ),
        plain(
            t!(
                format!("┆ Khoảng cách giữ phiên {stay:.2} m: khách trong phiên lùi xa hơn mức này {} s thì tính là rời đi", py(leave)),
                format!("┆ Distance (keep session) {stay:.2} m: a guest in a session farther than this for {} s counts as gone", py(leave))
            ),
            Style::Codex,
        ),
        blank(),
        plain(
            t!(
                format!("Khoảng cách 5 phút gần nhất (mỗi cột {} s, mới nhất bên phải)", fmt_g(PRESENCE_S)),
                format!("Distance, last 5 minutes (each column {} s, newest on the right)", fmt_g(PRESENCE_S))
            ),
            Style::Title,
        ),
    ]);
    let samples: Vec<Option<f64>> = presence.distances.iter().copied().collect();
    out.extend(
        distance_chart(&samples, start, stay, cells, 10, top)
            .into_iter()
            .map(|l| plain(l, Style::Trend)),
    );
    let mut reasons: Vec<(&String, &Value)> =
        p.get("reasons").and_then(Value::as_object).map(|o| o.iter().collect()).unwrap_or_default();
    reasons.sort_by(|a, b| {
        b.1.as_f64().partial_cmp(&a.1.as_f64()).unwrap_or(std::cmp::Ordering::Equal)
    });
    let reasons: Vec<String> =
        reasons.iter().map(|(k, v)| format!("{k} {}", py(Some(v)))).collect();
    out.extend([
        blank(),
        plain(
            t!(
                format!("Lý do của các lần đo từ khi API chạy: {}", reasons.join(", ")),
                format!("Reasons of the readings since the API started: {}", reasons.join(", "))
            ),
            Style::Dim,
        ),
        plain(
            t!(
                "Đổi hai mốc: Cài đặt trên màn hình kiosk (mục Bắt đầu phiên / Kết thúc phiên).",
                "Change the two marks: Settings on the kiosk screen (Start session / End session)."
            ),
            Style::Dim,
        ),
    ]);
    out.into_iter().map(|(text, style)| (fit(&text, cells), style)).collect()
}

/// The top line.
pub fn header(data: &Data, presence: &PresenceData) -> String {
    let mut parts = vec![format!("Trend Kiosk  {}", clock::hms(&clock::now()))];
    parts.extend(
        data.services.iter().map(|(name, _, up)| format!("{name} {}", if *up { '●' } else { '○' })),
    );
    let paid = data.orders.iter().filter(|o| o.paid).count();
    parts.push(t!(
        format!("Đơn hôm nay {} (trả {paid})", data.orders.len()),
        format!("Orders today {} (paid {paid})", data.orders.len())
    ));
    if let Some(newest) = data.orders.first() {
        let (time, card) =
            (newest.created.format("%H:%M"), newest.card.as_deref().unwrap_or("None"));
        parts.push(t!(
            format!("Mới nhất {time} thẻ {card} {}", newest.payment),
            format!("Latest {time} card {card} {}", newest.payment)
        ));
    }
    if let Some(d) = presence.nearest() {
        parts.push(t!(format!("Gần nhất {d:.2} m"), format!("Nearest {d:.2} m")));
    }
    if data.rows.iter().any(|r| r.live) {
        parts.push(t!("● khách đang ở kiosk", "● guest at the kiosk").to_string());
    }
    parts.join("  │  ")
}

/// The kiosk tools named in a tool call: `tools.kiosk_menu({...})`, or the name of a plain call.
fn tool_names(text: &str) -> Vec<String> {
    let mut names: Vec<String> = Vec::new();
    let mut rest = text;
    while let Some(at) = rest.find("tools.") {
        rest = &rest[at + 6..];
        let name: String = rest.chars().take_while(|c| c.is_alphanumeric() || *c == '_').collect();
        if !name.is_empty() && !names.contains(&name) {
            names.push(name);
        }
    }
    if names.is_empty() {
        names.extend(text.split_whitespace().next().map(String::from));
    }
    names
}

/// Seconds since midnight of "HH:MM:SS".
fn clock_secs(at: &str) -> Option<i64> {
    let mut parts = at.split(':').map(|p| p.parse::<i64>().ok());
    Some(parts.next()?? * 3600 + parts.next()?? * 60 + parts.next()??)
}

/// A tool's answer in one phrase: how long it took, then what it returned.
fn result_summary(text: &str) -> String {
    let wall = text.split_once("Wall time ").and_then(|(_, r)| r.split_whitespace().next());
    let output = text.split_once("Output:").map_or(text, |(_, o)| o.trim());
    match wall {
        Some(wall) => format!("{wall} s · {output}"),
        None => output.to_string(),
    }
}

/// `text` wrapped under a prefix (later lines are indented to match), at most `limit` lines.
fn push_wrapped(out: &mut Out, prefix: &str, text: &str, cells: usize, style: Style, limit: usize) {
    let pad = prefix.chars().count();
    let parts = wrap(text, cells.saturating_sub(pad));
    let cut = parts.len() > limit;
    for (n, part) in parts.iter().take(limit).enumerate() {
        let lead = if n == 0 { prefix.to_string() } else { " ".repeat(pad) };
        let tail = if cut && n + 1 == limit { " …" } else { "" };
        out.push((fit(&format!("{lead}{part}{tail}"), cells), style));
    }
}

/// The conversation with everything around it, for the dashboard: who said what, which tools
/// Codex called and what they answered, the kiosk's notices, how long each step took after the
/// guest spoke, and the session's order.
pub fn detail(data: &Data, row: Option<&Row>, cells: usize) -> Out {
    let Some(row) = row else {
        return vec![plain(t!("Chưa có phiên nào.", "No sessions yet."), Style::Dim)];
    };
    let count = |who: Who| row.lines.iter().filter(|l| l.who == who).count();
    let mut out = vec![plain(
        t!(
            format!(
                "Khách {} · Trend {} · Codex {} · lệnh công cụ {}",
                count(Who::Guest),
                count(Who::Trend),
                count(Who::Codex),
                count(Who::Tool)
            ),
            format!(
                "Guest {} · Trend {} · Codex {} · tool calls {}",
                count(Who::Guest),
                count(Who::Trend),
                count(Who::Codex),
                count(Who::Tool)
            )
        ),
        Style::Title,
    )];
    let mine: Vec<_> = data
        .all
        .iter()
        .filter(|o| {
            row.session.started <= o.created && o.created <= row.ended + Duration::seconds(30)
        })
        .collect();
    for order in mine.iter().take(3) {
        let card = order.card.as_deref().filter(|c| !matches!(*c, "" | "0")).unwrap_or("-");
        let how = match order.fulfillment.as_str() {
            "mang đi" => t!("mang đi", "takeaway"),
            "tại quán" => t!("tại quán", "dine-in"),
            other => other,
        };
        let text = t!(
            format!(
                "Đơn {}: thẻ {card} · {}đ · {} · {how} · {}",
                clock::hms(&order.created),
                money(order.total),
                order.payment,
                order.lines
            ),
            format!(
                "Order {}: card {card} · {}đ · {} · {how} · {}",
                clock::hms(&order.created),
                money(order.total),
                order.payment,
                order.lines
            )
        );
        let style = if order.paid { Style::Good } else { Style::Plain };
        push_wrapped(&mut out, "", &text, cells, style, 2);
    }
    if mine.len() > 3 {
        let more = mine.len() - 3;
        out.push(plain(
            t!(format!("… và {more} đơn nữa"), format!("… and {more} more orders")),
            Style::Dim,
        ));
    }
    out.push(blank());

    let mut guest_at: Option<i64> = None;
    let mut answered: Vec<Who> = Vec::new(); // who already answered the guest's last turn
    for line in row.lines.iter() {
        let now = clock_secs(&line.at);
        if line.who == Who::Guest {
            guest_at = now;
            answered.clear();
        }
        let gap = match (guest_at, now) {
            // a notice from the kiosk is not an answer; a reply long after the turn is not either
            (Some(g), Some(n))
                if !matches!(line.who, Who::Guest | Who::Kiosk)
                    && !answered.contains(&line.who) =>
            {
                answered.push(line.who);
                match (n - g).rem_euclid(86_400) {
                    secs if secs <= 120 => format!("+{secs}s"),
                    _ => String::new(),
                }
            }
            _ => String::new(),
        };
        let prefix = format!("{} {gap:>5} {:7} ", line.at, line.who.label());
        let pad = " ".repeat(prefix.chars().count());
        match line.who {
            Who::Guest | Who::Trend | Who::Codex => {
                let style = match line.who {
                    Who::Guest => Style::Guest,
                    Who::Trend => Style::Trend,
                    _ => Style::Codex,
                };
                push_wrapped(&mut out, &prefix, &line.text, cells, style, usize::MAX);
            }
            Who::Tool => {
                let names = tool_names(&line.text).join(", ");
                push_wrapped(&mut out, &prefix, &format!("⚙ {names}"), cells, Style::Tool, 1);
                push_wrapped(&mut out, &pad, &line.text, cells, Style::Dim, 2);
            }
            Who::Result => {
                let text = format!("↳ {}", result_summary(&line.text));
                push_wrapped(&mut out, &prefix, &text, cells, Style::Dim, 2);
            }
            Who::Kiosk => {
                push_wrapped(&mut out, &prefix, &format!("▸ {}", line.text), cells, Style::Dim, 3);
            }
        }
    }
    if row.lines.is_empty() {
        out.push(plain(
            t!("Phiên này chưa có lời nào.", "Nothing was said in this session yet."),
            Style::Dim,
        ));
    }
    out
}

/// The distance marks (open, stay) and the chart's top, from the camera status and the timing.
fn marks(data: &Data, p: &Value) -> (f64, f64, f64) {
    let timing = &data.timing;
    let start =
        num(p.get("threshold_m")).or_else(|| num(timing.get("presence_distance_m"))).unwrap_or(0.6);
    let stay = num(p.get("stay_m")).or_else(|| num(timing.get("presence_stay_m"))).unwrap_or(1.0);
    (start, stay, CHART_TOP_M.max(stay + 0.5))
}

/// The camera in a small box: the nearest person, where that is, a strip of the last readings.
pub fn camera_compact(data: &Data, presence: &PresenceData, cells: usize, rows: usize) -> Out {
    let Some(p) = &presence.presence else {
        return vec![plain(t!("API chưa chạy.", "The API is not running."), Style::Bad)];
    };
    let (start, stay, top) = marks(data, p);
    let distance = presence.nearest();
    let (zone, style) = match distance {
        None => (t!("không có ai", "nobody"), Style::Dim),
        Some(d) if d < start => (t!("vùng MỞ PHIÊN", "OPEN-SESSION zone"), Style::Good),
        Some(d) if d < stay => (t!("vùng GIỮ PHIÊN", "KEEP-SESSION zone"), Style::Codex),
        Some(_) => (t!("NGOÀI vùng", "OUTSIDE the zones"), Style::Bad),
    };
    let near = distance.map_or("—".to_string(), |d| format!("{d:.2} m"));
    let samples: Vec<Option<f64>> = presence.distances.iter().copied().collect();
    let shown = &samples[samples.len().saturating_sub(cells)..];
    let strip: String = shown
        .iter()
        .map(|v| match v {
            Some(v) if *v > 0.0 => {
                let level = (v / top * 8.0).floor().clamp(0.0, 7.0) as usize;
                ['▁', '▂', '▃', '▄', '▅', '▆', '▇', '█'][level]
            }
            _ => ' ',
        })
        .collect();
    let active = truthy(p.get("active")) || truthy(p.get("session_active"));
    let mut out = vec![
        plain(format!("{near}  ▸ {zone}"), style),
        plain(format!("{:>w$}", strip, w = cells.min(shown.len().max(1))), Style::Trend),
        plain(
            t!(
                format!("mở {start:.1} m · giữ {stay:.1} m"),
                format!("open {start:.1} m · keep {stay:.1} m")
            ),
            Style::Dim,
        ),
        plain(
            if active {
                t!("phiên đang mở", "session open")
            } else {
                t!("không có phiên", "no session")
            },
            if active { Style::Good } else { Style::Dim },
        ),
    ];
    out.truncate(rows.max(1));
    out.into_iter().map(|(text, style)| (fit(&text, cells), style)).collect()
}

/// A strip of `values` between `low` and `high`, one block each, the newest on the right; a
/// value that is not known is a blank.
fn levels(values: &[Option<f64>], low: f64, high: f64, cells: usize) -> String {
    const BLOCKS: [char; 8] = ['▁', '▂', '▃', '▄', '▅', '▆', '▇', '█'];
    values[values.len().saturating_sub(cells)..]
        .iter()
        .map(|v| match v {
            Some(v) => BLOCKS[((v - low) / (high - low) * 8.0).floor().clamp(0.0, 7.0) as usize],
            None => ' ',
        })
        .collect()
}

/// A strip with a block for each `true` (or each `false` when `on` is false).
fn bits(values: &[bool], on: bool, cells: usize) -> String {
    values[values.len().saturating_sub(cells)..]
        .iter()
        .map(|&v| if v == on { '█' } else { ' ' })
        .collect()
}

/// The voice gate: the pass rate, the newest packets, what the gate sees in the last one (voice
/// activity, the guest's lips, the guest and others in view, Trend's own voice), how late the
/// packets come, why they were passed or held back and the newest stretches of the same decision.
/// The most useful lines come first, so a small box shows those.
pub fn gate_compact(gate: &GateNow, cells: usize, rows: usize) -> Out {
    let (Some(percent), Some(last)) = (gate.percent(), &gate.last) else {
        return vec![plain(t!("Chưa có log voice gate.", "No voice gate log yet."), Style::Dim)];
    };
    let live = |style: Style| if gate.idle { Style::Dim } else { style };
    let tick = |on: bool| if on { "✓" } else { "✗" };
    let num =
        |v: Option<f64>, digits: usize| v.map_or("—".to_string(), |v| format!("{v:.digits$}"));
    let head = if gate.idle {
        t!(
            format!("chờ khách · lần gần nhất: cho qua {percent} % ({} gói)", gate.packets),
            format!("waiting for a guest · last: passed {percent} % ({} packets)", gate.packets)
        )
    } else {
        t!(
            format!("cho qua {percent} %  ({} gói 80 ms)", gate.packets),
            format!("passed {percent} %  ({} packets of 80 ms)", gate.packets)
        )
    };
    let head_style = match (gate.idle, percent) {
        (true, _) => Style::Dim,
        (_, p) if p >= 70 => Style::Good,
        (_, p) if p >= 30 => Style::Plain,
        _ => Style::Bad,
    };
    let ok = if last.accepted { Style::Good } else { Style::Bad };
    let width = cells.saturating_sub(LABEL);
    let strip = |label: &str, body: String| format!("{label:<LABEL$}{body:>width$}");
    let some = |values: &[f64]| values.iter().map(|&v| Some(v)).collect::<Vec<_>>();
    let mut out = vec![
        plain(head, head_style),
        // Each packet is a cell, the newest on the right: the ones passed rise, the ones held back fall.
        plain(strip(t!("qua", "pass"), bits(&gate.recent, true, width)), live(Style::Good)),
        plain(strip(t!("chặn", "block"), bits(&gate.recent, false, width)), live(Style::Bad)),
        plain(strip("VAD", levels(&some(&gate.vad), 0.0, 1.0, width)), live(Style::Guest)),
        plain(strip("dBFS", levels(&some(&gate.dbfs), -90.0, -10.0, width)), live(Style::Plain)),
        plain(format!("{} {}", if last.accepted { "+" } else { "-" }, last.reason), live(ok)),
    ];
    // What the gate sees, as short facts packed into as few lines as the width allows.
    let facts = [
        format!("VAD {:.2}", last.vad),
        format!("ASD {}", num(last.asd, 2)),
        t!(
            format!("giọng Trend {}", num(last.trend_voice, 2)),
            format!("Trend's voice {}", num(last.trend_voice, 2))
        ),
        format!("sync {}", num(last.sync, 1)),
        t!(
            format!("thấy khách {}", tick(last.guest_visible)),
            format!("guest in view {}", tick(last.guest_visible))
        ),
        t!(
            format!("người khác nói {}", tick(last.others_talking)),
            format!("others talking {}", tick(last.others_talking))
        ),
        t!(
            format!("Trend đang nói {}", tick(last.playing)),
            format!("Trend speaking {}", tick(last.playing))
        ),
        format!("{:.0} dBFS", last.dbfs),
        t!(
            format!("dấu giọng {}", tick(last.voiceprint_ready)),
            format!("voiceprint {}", tick(last.voiceprint_ready))
        ),
        format!("TSE {}", tick(last.tse_ready)),
        t!(
            format!("trễ TB {:.0} ms", gate.delay_avg),
            format!("delay avg {:.0} ms", gate.delay_avg)
        ),
        t!(format!("tối đa {:.0} ms", gate.delay_max), format!("max {:.0} ms", gate.delay_max)),
        t!(format!("muộn {}", gate.late), format!("late {}", gate.late)),
        t!(format!("rớt {}", gate.dropped), format!("dropped {}", gate.dropped)),
    ];
    let mut line = String::new();
    for fact in facts {
        if !line.is_empty() && line.chars().count() + 3 + fact.chars().count() > cells {
            out.push(plain(std::mem::take(&mut line), live(Style::Plain)));
        }
        if !line.is_empty() {
            line.push_str(" · ");
        }
        line.push_str(&fact);
    }
    out.push(plain(line, live(Style::Plain)));
    out.extend([
        plain(strip("ASD", levels(&gate.asd, 0.0, 1.0, width)), live(Style::Good)),
        plain(
            strip(t!("giọngT", "Tvoice"), levels(&gate.trend, 0.0, 0.5, width)),
            live(Style::Codex),
        ),
        plain(strip(t!("T nói", "T talks"), bits(&gate.playing, true, width)), live(Style::Codex)),
        plain(strip(t!("ng.khác", "others"), bits(&gate.others, true, width)), live(Style::Bad)),
        plain(strip(t!("thấy", "in view"), bits(&gate.visible, true, width)), live(Style::Trend)),
    ]);
    let most = gate.reasons.first().map_or(1, |r| r.1).max(1);
    for (reason, count, passes) in &gate.reasons {
        let bar = "▇".repeat((count * 8).div_ceil(most).min(8));
        out.push(plain(
            format!(
                "{} {reason:<22} {count:>5} {:>3} %  {bar}",
                if *passes { '+' } else { '-' },
                100 * count / gate.packets
            ),
            live(if *passes { Style::Good } else { Style::Bad }),
        ));
    }
    if !gate.runs.is_empty() {
        out.push(blank());
        out.push(plain(t!("Các đoạn gần nhất:", "Newest stretches:"), Style::Dim));
        for run in &gate.runs {
            out.push(plain(
                format!(
                    "{} {} {} ×{}",
                    run.clock,
                    if run.accepted { '+' } else { '-' },
                    run.reason,
                    run.count
                ),
                live(if run.accepted { Style::Good } else { Style::Bad }),
            ));
        }
    }
    out.push(blank());
    out.push(plain(gate.name.clone(), Style::Dim));
    out.truncate(rows.max(1));
    out.into_iter().map(|(text, style)| (fit(&text, cells), style)).collect()
}

/// What needs a look now, worst first (empty when all is well).
pub fn alerts(data: &Data, presence: &PresenceData) -> Out {
    let mut out = Vec::new();
    for (name, port, up) in &data.services {
        if !up && *name != "Avatar" {
            // the avatar is optional: it is shown, not raised
            out.push(plain(
                t!(
                    format!("{name} không chạy (cổng {port})"),
                    format!("{name} is down (port {port})")
                ),
                Style::Bad,
            ));
        }
    }
    if let Gpu::Failed(why) = &data.gpu {
        out.push(plain(
            t!(
                format!("GPU lỗi ({why}): model chạy bằng CPU, voice gate có thể chặn khách"),
                format!(
                    "GPU failed ({why}): models run on the CPU, the voice gate may block guests"
                )
            ),
            Style::Bad,
        ));
    }
    let since = clock::now() - Duration::minutes(10);
    let errors =
        data.log.iter().filter(|(at, text)| *at >= since && text.contains("ERROR")).count();
    if errors > 0 {
        out.push(plain(
            t!(
                format!("Log API: {errors} dòng ERROR trong 10 phút qua"),
                format!("API log: {errors} ERROR lines in the last 10 minutes")
            ),
            Style::Codex,
        ));
    }
    if !data.gate.idle && data.gate.packets >= 50 && data.gate.percent().is_some_and(|p| p < 30) {
        out.push(plain(
            t!(
                format!(
                    "Voice gate chặn nhiều: chỉ cho qua {} %",
                    data.gate.percent().unwrap_or(0)
                ),
                format!(
                    "The voice gate blocks a lot: only {} % passed",
                    data.gate.percent().unwrap_or(0)
                )
            ),
            Style::Codex,
        ));
    }
    if let (Some(p), Some(d)) = (&presence.presence, presence.nearest()) {
        let (_, stay, _) = marks(data, p);
        if (truthy(p.get("active")) || truthy(p.get("session_active"))) && d >= stay {
            out.push(plain(
                t!(
                    "Khách trong phiên đang đứng ngoài vùng giữ phiên",
                    "The guest in the session is outside the keep-session zone"
                ),
                Style::Codex,
            ));
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::tests_row;

    #[test]
    fn the_distance_gauge_marks_the_guest_and_both_distances() {
        let [bar, scale] = gauge(Some(0.8), 0.6, 1.0, 41, 2.0);
        let chars: Vec<char> = bar.chars().collect();
        let at = |c: char| chars.iter().position(|x| *x == c).unwrap();
        assert_eq!((at('│'), at('┆')), (12, 20)); // 0.6 m and 1.0 m of 2.0 m
        assert_eq!(at('●'), 16);
        assert!(chars[..16].iter().all(|c| matches!(c, '━' | '│')));
        assert!(scale.starts_with("0m") && scale.trim_end().ends_with("2m"));
        assert!(!gauge(None, 0.6, 1.0, 41, 2.0)[0].contains('●'));
    }

    #[test]
    fn the_distance_chart_puts_each_reading_in_its_row_and_draws_both_distances() {
        let chart = distance_chart(&[None, Some(0.5), Some(0.8), Some(1.1)], 0.6, 1.0, 40, 10, 2.0);
        let rows: std::collections::HashMap<String, String> = chart[..chart.len() - 1]
            .iter()
            .map(|l| {
                let (k, v) = l.split_once('│').unwrap();
                (k.trim().to_string(), v.to_string())
            })
            .collect();
        assert_eq!(rows["0.4m"].matches('●').count(), 1); // 0.5 m
        assert!(rows["0.6m"].ends_with("◀ mở phiên"));
        assert!(rows["0.6m"].chars().take(18).all(|c| c == '─'));
        assert!(rows["1.0m"].ends_with("◀ giữ phiên") && rows["1.0m"].contains('●')); // 1.1 m
        assert_eq!(rows["0.8m"].matches('●').count(), 1);
        assert!(rows["1.8m"].trim().is_empty());
    }

    fn talk(at: &str, who: Who, text: &str) -> crate::sessions::Line {
        crate::sessions::Line { at: at.into(), who, text: text.into() }
    }

    #[test]
    fn the_detail_names_tools_times_the_answers_and_shows_the_notices() {
        let mut data = Data::empty();
        let mut row = tests_row();
        row.lines = std::sync::Arc::new(vec![
            talk("12:21:23", Who::Guest, "Cho em một chai cà phê"),
            talk(
                "12:21:25",
                Who::Tool,
                "const r=await tools.kiosk_menu({queries:[\"cà phê\"]}); text(r)",
            ),
            talk("12:21:25", Who::Trend, "Dạ, em xem giúp ngay ạ."),
            talk(
                "12:21:25",
                Who::Result,
                "Script completed Wall time 0.3 seconds Output: {\"items\": []}",
            ),
            talk("12:21:27", Who::Codex, "Dạ, quán có Cà Phê Sữa."),
            talk("12:21:28", Who::Kiosk, "Kiosk notice: the turn is still open."),
            talk("12:21:40", Who::Guest, "Ứng"),
        ]);
        data.version = 1;
        let out = detail(&data, Some(&row), 80);
        let text: Vec<&str> = out.iter().map(|(t, _)| t.as_str()).collect();
        assert!(text[0].starts_with("Khách 2 · Trend 1 · Codex 1 · lệnh công cụ 1"), "{text:?}");
        let find = |needle: &str| {
            text.iter()
                .position(|l| l.contains(needle))
                .unwrap_or_else(|| panic!("{needle} in {text:?}"))
        };
        assert!(text[find("⚙ kiosk_menu")].contains("+2s"), "the tool came 2 s after the guest");
        assert!(text[find("Dạ, em xem")].contains("+2s"));
        assert!(text[find("Dạ, quán có")].contains("+4s"), "Codex answered 4 s after");
        assert!(text[find("↳ 0.3 s")].contains("{\"items\": []}"));
        assert!(text[find("▸ Kiosk notice")].contains("Kiosk"));
        assert!(!text[find("Ứng")].contains('+'), "a new guest turn starts the count again");
        assert_eq!(out[find("⚙ kiosk_menu")].1, Style::Tool);
        assert_eq!(out[find("Dạ, quán có")].1, Style::Codex);
    }

    #[test]
    fn tool_names_come_from_code_or_from_a_plain_call() {
        assert_eq!(
            tool_names("const a=await Promise.all([tools.kiosk_menu({}),tools.kiosk_tables({})]); tools.kiosk_menu(1)"),
            ["kiosk_menu", "kiosk_tables"]
        );
        assert_eq!(tool_names("kiosk_order {\"id\":1}"), ["kiosk_order"]);
    }

    #[test]
    fn a_long_notice_is_cut_to_its_limit() {
        let mut out = Vec::new();
        push_wrapped(&mut out, "> ", &"word ".repeat(100), 40, Style::Dim, 3);
        assert_eq!(out.len(), 3);
        assert!(out[2].0.ends_with('…') && out[1].0.starts_with("  "), "{out:?}");
    }

    #[test]
    fn the_gate_box_shows_the_latest_packet_the_reasons_and_the_runs() {
        let gate = GateNow {
            idle: false,
            name: "gate-1-2.jsonl".into(),
            packets: 4,
            accepted: 3,
            recent: vec![true, false, true, true],
            reason: "kept_confirmed".into(),
            last: Some(crate::gate::Packet {
                accepted: true,
                reason: "kept_confirmed".into(),
                vad: 0.98,
                asd: Some(0.5),
                guest_visible: true,
                delay_ms: 12.0,
                dbfs: -30.0,
                ..Default::default()
            }),
            reasons: vec![("kept_confirmed".into(), 3, true), ("silenced_echo".into(), 1, false)],
            runs: vec![
                crate::gate::Run {
                    clock: "12:00:01".into(),
                    accepted: true,
                    reason: "kept_confirmed".into(),
                    count: 1,
                },
                crate::gate::Run {
                    clock: "12:00:02".into(),
                    accepted: false,
                    reason: "silenced_echo".into(),
                    count: 1,
                },
            ],
            vad: vec![0.1, 0.9],
            dbfs: vec![-60.0, -20.0],
            asd: vec![Some(0.5), None],
            trend: vec![Some(0.1), Some(0.3)],
            playing: vec![false, true],
            others: vec![false, false],
            visible: vec![true, true],
            delay_avg: 10.0,
            delay_max: 40.0,
            late: 1,
            dropped: 2,
        };
        let out = gate_compact(&gate, 60, usize::MAX);
        let text: Vec<&str> = out.iter().map(|(t, _)| t.as_str()).collect();
        let at = |needle: &str| {
            text.iter()
                .position(|l| l.contains(needle))
                .unwrap_or_else(|| panic!("{needle} in {text:?}"))
        };
        assert!(text[0].contains("cho qua 75 %"));
        assert!(text[1].starts_with("qua") && text[1].ends_with("█ ██"), "{text:?}");
        assert!(text[2].starts_with("chặn") && text[2].ends_with(" █  "), "{text:?}");
        assert_eq!(out[1].1, Style::Good);
        assert_eq!(out[2].1, Style::Bad);
        assert!(
            text[at("VAD 0.98")].contains("ASD 0.50") && text[at("VAD 0.98")].contains("sync —")
        );
        assert!(
            text[at("thấy khách ✓")].contains("dấu giọng ✗")
                || text.iter().any(|l| l.contains("dấu giọng ✗"))
        );
        assert!(text.iter().any(|l| l.contains("trễ TB 10 ms") && l.contains("rớt 2")), "{text:?}");
        assert_eq!(out[at("- silenced_echo")].1, Style::Bad);
        assert!(
            text.iter().any(|l| l.starts_with("+ kept_confirmed") && l.contains("75 %")),
            "{text:?}"
        );
        assert_eq!(out[at("12:00:02")].1, Style::Bad);
        assert!(text.iter().all(|l| l.chars().count() <= 60), "{text:?}");
        // a small box keeps the head, the strip and the reason of the last packet
        let small = gate_compact(&gate, 60, 3);
        assert_eq!(small.len(), 3);
        // waiting for a guest: everything is dimmed
        let idle = gate_compact(&GateNow { idle: true, ..gate }, 60, 4);
        assert!(idle.iter().all(|(_, s)| *s == Style::Dim), "{idle:?}");
    }
}
