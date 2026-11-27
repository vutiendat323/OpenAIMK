//! Copying text out of the monitor: the system clipboard when a tool is there, and always the
//! terminal's own clipboard escape (OSC 52), which also reaches a remote or multiplexed terminal.

use std::io::Write;
use std::process::{Command, Stdio};

/// OSC 52 payloads above this are skipped: terminals drop or choke on very long ones.
const OSC_LIMIT: usize = 100_000;

pub fn base64(bytes: &[u8]) -> String {
    const DIGITS: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for chunk in bytes.chunks(3) {
        let n = chunk.iter().enumerate().fold(0u32, |n, (i, &b)| n | (b as u32) << (16 - 8 * i));
        for i in 0..4 {
            if i <= chunk.len() {
                out.push(DIGITS[(n >> (18 - 6 * i) & 63) as usize] as char);
            } else {
                out.push('=');
            }
        }
    }
    out
}

fn tool(program: &str, args: &[&str], text: &str) -> bool {
    let Ok(mut child) = Command::new(program)
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
    else {
        return false;
    };
    let wrote =
        child.stdin.take().is_some_and(|mut stdin| stdin.write_all(text.as_bytes()).is_ok());
    std::thread::spawn(move || {
        let _ = child.wait();
    });
    wrote
}

/// Copies `text`; says where it went.
pub fn copy(text: &str) -> &'static str {
    let system = (std::env::var_os("WAYLAND_DISPLAY").is_some() && tool("wl-copy", &[], text))
        || (std::env::var_os("DISPLAY").is_some()
            && tool("xsel", &["--clipboard", "--input"], text));
    let mut via = if system { "clipboard" } else { "" };
    if text.len() <= OSC_LIMIT {
        let mut out = std::io::stdout();
        let _ = write!(out, "\x1b]52;c;{}\x07", base64(text.as_bytes()));
        let _ = out.flush();
        if via.is_empty() {
            via = "terminal";
        }
    }
    via
}

#[cfg(test)]
mod tests {
    use super::base64;

    #[test]
    fn base64_matches_the_standard_vectors() {
        assert_eq!(base64(b""), "");
        assert_eq!(base64(b"f"), "Zg==");
        assert_eq!(base64(b"fo"), "Zm8=");
        assert_eq!(base64(b"foo"), "Zm9v");
        assert_eq!(base64(b"foobar"), "Zm9vYmFy");
        assert_eq!(base64("Cà phê".as_bytes()), "Q8OgIHBow6o=");
    }
}
