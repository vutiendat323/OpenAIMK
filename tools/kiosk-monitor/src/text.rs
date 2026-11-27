//! Terminal text: widths in columns, cutting, wrapping like Python's `textwrap`, and the log
//! helpers that depend on text only.

use std::collections::HashMap;
use unicode_normalization::UnicodeNormalization;
use unicode_width::UnicodeWidthChar;

pub fn cell(c: char) -> usize {
    c.width().unwrap_or(0)
}

pub fn width(text: &str) -> usize {
    if text.is_ascii() {
        text.len()
    } else {
        text.chars().map(cell).sum()
    }
}

fn nfc(text: &str) -> String {
    if text.is_ascii() {
        text.to_string()
    } else {
        text.nfc().collect()
    }
}

/// `text` cut to `cells` terminal columns (… when cut).
pub fn fit(text: &str, cells: usize) -> String {
    let text = nfc(text);
    if width(&text) <= cells {
        return text;
    }
    if cells == 0 {
        return String::new();
    }
    let mut out = String::new();
    let mut used = 0;
    for c in text.chars() {
        let w = cell(c);
        if used + w > cells - 1 {
            break;
        }
        out.push(c);
        used += w;
    }
    out.push('…');
    out
}

fn is_word(c: char) -> bool {
    c.is_alphanumeric() || c == '_'
}

fn clen(chunk: &str) -> usize {
    chunk.chars().count()
}

/// Python's `textwrap` word chunks: words, single spaces, and a break after a hyphen inside a word.
fn chunks(text: &str) -> Vec<String> {
    let chars: Vec<char> = text.chars().collect();
    let mut out = Vec::new();
    let mut cur = String::new();
    for (i, &c) in chars.iter().enumerate() {
        if c == ' ' {
            if !cur.is_empty() {
                out.push(std::mem::take(&mut cur));
            }
            out.push(" ".to_string());
            continue;
        }
        cur.push(c);
        if c == '-' && hyphen_break(&chars, i) {
            out.push(std::mem::take(&mut cur));
        }
    }
    if !cur.is_empty() {
        out.push(cur);
    }
    out
}

/// `\w+[^0-9\W]-(?=\w+[^0-9\W])`: two word characters before the hyphen (the nearer not a digit)
/// and two after (one of them, after the first, not a digit).
fn hyphen_break(chars: &[char], i: usize) -> bool {
    let digit = |c: char| c.is_ascii_digit();
    if i < 2 || !is_word(chars[i - 1]) || digit(chars[i - 1]) || !is_word(chars[i - 2]) {
        return false;
    }
    let run: Vec<char> = chars[i + 1..].iter().copied().take_while(|&c| is_word(c)).collect();
    run.len() >= 2 && run[1..].iter().any(|&c| !digit(c))
}

/// `textwrap.wrap(" ".join(text.split()), max(cells, 10))`, or `[""]` for nothing.
pub fn wrap(text: &str, cells: usize) -> Vec<String> {
    let width = cells.max(10);
    let joined = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let mut stack = chunks(&nfc(&joined));
    stack.reverse();
    let mut lines = Vec::new();
    while !stack.is_empty() {
        let mut cur: Vec<String> = Vec::new();
        let mut cur_len = 0;
        if !lines.is_empty() && stack.last().is_some_and(|c| c.trim().is_empty()) {
            stack.pop();
        }
        while let Some(c) = stack.last() {
            let l = clen(c);
            if cur_len + l > width {
                break;
            }
            cur_len += l;
            cur.push(stack.pop().unwrap());
        }
        if stack.last().is_some_and(|c| clen(c) > width) {
            long_word(&mut stack, &mut cur, cur_len, width);
        }
        if cur.last().is_some_and(|c| c.trim().is_empty()) {
            cur.pop();
        }
        if !cur.is_empty() {
            lines.push(cur.concat());
        }
    }
    if lines.is_empty() {
        lines.push(String::new());
    }
    lines
}

fn long_word(stack: &mut Vec<String>, cur: &mut Vec<String>, cur_len: usize, width: usize) {
    let space_left = if width < 1 { 1 } else { width - cur_len };
    let chunk: Vec<char> = stack.pop().unwrap().chars().collect();
    let mut end = space_left;
    if chunk.len() > space_left {
        if let Some(h) = chunk[..space_left].iter().rposition(|&c| c == '-') {
            if h > 0 && chunk[..h].iter().any(|&c| c != '-') {
                end = h + 1;
            }
        }
    }
    let end = end.min(chunk.len());
    cur.push(chunk[..end].iter().collect());
    if end < chunk.len() {
        stack.push(chunk[end..].iter().collect());
    }
}

/// 52000 → "52.000".
pub fn money(vnd: i64) -> String {
    let digits = vnd.unsigned_abs().to_string();
    let mut out = String::new();
    for (i, c) in digits.chars().enumerate() {
        if i > 0 && (digits.len() - i).is_multiple_of(3) {
            out.push('.');
        }
        out.push(c);
    }
    if vnd < 0 {
        out.insert(0, '-');
    }
    out
}

fn digits_to_hash(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut in_digits = false;
    for c in text.chars() {
        if c.is_ascii_digit() {
            if !in_digits {
                out.push('#');
            }
            in_digits = true;
        } else {
            in_digits = false;
            out.push(c);
        }
    }
    out
}

/// Lines as (first line, count): lines that differ only in their numbers are counted on the first
/// one when they follow each other, and wherever they are for a merchant rejection (the API
/// retries an order the merchant no longer has every ten seconds).
pub fn collapse<'a>(lines: impl IntoIterator<Item = &'a str>) -> Vec<(String, usize)> {
    let mut out: Vec<(String, usize)> = Vec::new();
    let mut first: HashMap<String, usize> = HashMap::new();
    let mut last_key: Option<String> = None;
    for text in lines {
        let key = digits_to_hash(text);
        let mut repeated = if text.contains("rejected") { first.get(&key).copied() } else { None };
        if repeated.is_none() && !out.is_empty() && last_key.as_deref() == Some(key.as_str()) {
            repeated = Some(out.len() - 1);
        }
        match repeated {
            Some(i) => out[i].1 += 1,
            None => {
                first.entry(key.clone()).or_insert(out.len());
                out.push((text.to_string(), 1));
            }
        }
        last_key = Some(key);
    }
    out
}

/// Python's `f"{x:g}"` for the half-metre marks of the gauge.
pub fn fmt_g(x: f64) -> String {
    if x.fract() == 0.0 {
        format!("{}", x as i64)
    } else {
        format!("{x}")
    }
}

/// Python's `round`: halves go to the even neighbour.
pub fn round_even(x: f64) -> i64 {
    let r = x.round();
    if (x - x.trunc()).abs() == 0.5 && (r as i64) % 2 != 0 {
        r as i64 - x.signum() as i64
    } else {
        r as i64
    }
}

/// The part of `text` that starts in cells `from..to` (as drawn, so accents are composed).
pub fn cut_cells(text: &str, from: usize, to: usize) -> String {
    let mut out = String::new();
    let mut at = 0;
    for c in nfc(text).chars() {
        let w = cell(c);
        if (from..to).contains(&at) || (w == 0 && at > from && at <= to) {
            out.push(c);
        }
        at += w;
    }
    out
}

/// The cells `from..to` of the word at cell `col` (a run of letters and digits); any other
/// character is a selection of its own.
pub fn word_cells(text: &str, col: usize) -> Option<(usize, usize)> {
    let word = |c: char| c.is_alphanumeric() || c == '_';
    let mut chars: Vec<(usize, usize, char)> = Vec::new(); // (start cell, width, char)
    let mut at = 0;
    for c in nfc(text).chars() {
        let w = cell(c);
        if w == 0 {
            continue; // a combining mark belongs to the character before it
        }
        chars.push((at, w, c));
        at += w;
    }
    let hit = chars.iter().position(|&(start, w, _)| (start..start + w).contains(&col))?;
    if !word(chars[hit].2) {
        let (start, w, _) = chars[hit];
        return Some((start, start + w));
    }
    let mut first = hit;
    while first > 0 && word(chars[first - 1].2) {
        first -= 1;
    }
    let mut last = hit;
    while last + 1 < chars.len() && word(chars[last + 1].2) {
        last += 1;
    }
    Some((chars[first].0, chars[last].0 + chars[last].1))
}

/// The cells `from..to` of every place `needle` (already folded) appears in `text` as drawn.
pub fn find_cells(text: &str, needle: &str) -> Vec<(usize, usize)> {
    if needle.is_empty() {
        return Vec::new();
    }
    let mut folded = String::new();
    let mut spans: Vec<(usize, usize, usize)> = Vec::new(); // (byte in `folded`, cells from, to)
    let mut at = 0;
    for c in nfc(text).chars() {
        let w = cell(c);
        for f in fold(c.encode_utf8(&mut [0; 4])).chars() {
            spans.push((folded.len(), at, at + w));
            folded.push(f);
        }
        at += w;
    }
    folded
        .match_indices(needle)
        .map(|(i, found)| {
            let first = spans.partition_point(|s| s.0 < i);
            let last = spans.partition_point(|s| s.0 < i + found.len()) - 1;
            (spans[first].1, spans[last].2)
        })
        .collect()
}

/// Lowercase without accents, đ as d: what a staff member types without a Vietnamese keyboard.
pub fn fold(text: &str) -> String {
    text.nfd()
        .filter(|c| !('\u{300}'..='\u{36f}').contains(c))
        .flat_map(char::to_lowercase)
        .map(|c| if c == 'đ' { 'd' } else { c })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_are_placed_on_the_cells_as_drawn_whatever_the_accents() {
        assert_eq!(find_cells("Cà phê, ĐÁ và đá", "da"), [(8, 10), (14, 16)]);
        assert_eq!(find_cells("Ca\u{300} phe\u{302}", "ca phe"), [(0, 6)]);
        assert_eq!(find_cells("日本 tea", "tea"), [(5, 8)]);
        assert!(find_cells("abc", "").is_empty() && find_cells("abc", "x").is_empty());
    }

    #[test]
    fn text_is_cut_by_terminal_columns() {
        assert_eq!(fit("Cà phê sữa đá", 20), "Cà phê sữa đá");
        assert_eq!(fit("Cà phê sữa đá", 8), "Cà phê …");
        assert_eq!(width("Cà"), 2);
        assert_eq!(width("C\u{61}\u{300}"), 2); // a combining accent takes no column
        assert_eq!(fit("abc", 0), "");
    }

    #[test]
    fn repeated_merchant_rejections_are_counted_once() {
        let lines = [
            "Merchant GET /orders/ab rejected at 11:38:15 with HTTP 400",
            "A guest turn cut Trend off at 11:38:18; 100 ms of the reply dropped",
            "Merchant GET /orders/ab rejected at 11:38:26 with HTTP 400",
            "A guest turn cut Trend off at 11:38:44; 460 ms of the reply dropped",
        ];
        assert_eq!(
            collapse(lines),
            vec![
                (lines[0].to_string(), 2),
                (lines[1].to_string(), 1),
                (lines[3].to_string(), 1), // not consecutive: kept, each cut is its own event
            ]
        );
    }

    #[test]
    fn consecutive_lines_that_differ_only_in_numbers_are_counted() {
        let rows = ["tick 1", "tick 22", "tick 333", "other"];
        assert_eq!(collapse(rows), vec![("tick 1".into(), 3), ("other".into(), 1)]);
    }

    #[test]
    fn wrap_breaks_like_textwrap() {
        assert_eq!(wrap("", 20), vec![""]);
        assert_eq!(wrap("aaaa bbbb cccc dddd", 10), vec!["aaaa bbbb", "cccc dddd"]);
        assert_eq!(wrap("0123456789ABCDEF", 10), vec!["0123456789", "ABCDEF"]);
        // expected values come from Python's textwrap.wrap
        assert_eq!(
            wrap("well-known-fact is here ok", 10),
            vec!["well-", "known-fact", "is here ok"]
        );
        assert_eq!(
            wrap("a-b-cc dd-ee x-12 y-1a 12-34 ab-cd-ef-gh-ij kl", 10),
            vec!["a-b-cc dd-", "ee x-12", "y-1a 12-34", "ab-cd-ef-", "gh-ij kl"]
        );
        assert_eq!(
            wrap("xxxxxxxx-yyyyyyyyyyyyyyyy-zzz", 10),
            vec!["xxxxxxxx-y", "yyyyyyyyyy", "yyyyy-zzz"]
        );
        assert_eq!(wrap("  spaced   out  ", 30), vec!["spaced out"]);
    }

    #[test]
    fn money_has_dots() {
        assert_eq!(money(52000), "52.000");
        assert_eq!(money(0), "0");
        assert_eq!(money(1234567), "1.234.567");
    }

    #[test]
    fn rounding_goes_to_even() {
        assert_eq!(round_even(0.5), 0);
        assert_eq!(round_even(1.5), 2);
        assert_eq!(round_even(2.5), 2);
        assert_eq!(round_even(2.4), 2);
        assert_eq!(fmt_g(1.0), "1");
        assert_eq!(fmt_g(0.5), "0.5");
    }

    #[test]
    fn fold_drops_accents_and_case() {
        assert_eq!(fold("Cà Phê Sữa — Đá"), "ca phe sua — da");
        assert_eq!(fold("QR"), "qr");
    }

    #[test]
    fn cells_are_cut_and_words_found_as_drawn() {
        assert_eq!(cut_cells("Cà phê sữa", 3, 6), "phê");
        assert_eq!(cut_cells("Cà phê sữa", 7, 99), "sữa");
        assert_eq!(cut_cells("日本語", 2, 4), "本"); // wide characters take two cells
        assert_eq!(word_cells("Cho em một ly", 1), Some((0, 3)));
        assert_eq!(word_cells("Cho em một ly", 8), Some((7, 10))); // "một"
        assert_eq!(word_cells("Cho em", 3), Some((3, 4))); // a space is a selection of its own
        assert_eq!(word_cells("Cho", 9), None);
    }
}
