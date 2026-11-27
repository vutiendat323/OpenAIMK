//! The local API and service ports, read-only, with no HTTP library: one GET over a socket.

use serde_json::Value;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream, ToSocketAddrs};
use std::time::Duration;

const TIMEOUT: Duration = Duration::from_millis(500);

/// A GET on the local API (HTTP/1.0, so the body is not chunked), or None.
pub fn api_json(addr: &str, path: &str) -> Option<Value> {
    let sock: SocketAddr = addr.to_socket_addrs().ok()?.next()?;
    let mut stream = TcpStream::connect_timeout(&sock, TIMEOUT).ok()?;
    stream.set_read_timeout(Some(TIMEOUT)).ok()?;
    stream.set_write_timeout(Some(TIMEOUT)).ok()?;
    let request = format!("GET {path} HTTP/1.0\r\nHost: {addr}\r\nAccept: application/json\r\nConnection: close\r\n\r\n");
    stream.write_all(request.as_bytes()).ok()?;
    let mut response = Vec::new();
    stream.read_to_end(&mut response).ok()?;
    parse(&response)
}

fn parse(response: &[u8]) -> Option<Value> {
    let split = memchr::memmem::find(response, b"\r\n\r\n")?;
    let head = std::str::from_utf8(&response[..split]).ok()?;
    let status: u16 = head.lines().next()?.split_whitespace().nth(1)?.parse().ok()?;
    if !(200..300).contains(&status) {
        return None;
    }
    serde_json::from_slice(&response[split + 4..]).ok()
}

pub fn listening(port: u16) -> bool {
    let sock = SocketAddr::from(([127, 0, 0, 1], port));
    TcpStream::connect_timeout(&sock, Duration::from_millis(200)).is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    #[test]
    fn a_json_body_is_read_and_an_error_status_is_none() {
        assert_eq!(
            parse(b"HTTP/1.0 200 OK\r\ncontent-type: application/json\r\n\r\n{\"a\": 1}"),
            Some(serde_json::json!({"a": 1}))
        );
        assert_eq!(parse(b"HTTP/1.0 503 Service Unavailable\r\n\r\n{\"a\": 1}"), None);
        assert_eq!(parse(b"garbage"), None);
    }

    #[test]
    fn it_talks_to_a_local_server_and_sees_a_closed_port() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        let server = std::thread::spawn(move || {
            let (mut conn, _) = listener.accept().unwrap();
            let mut buf = [0u8; 512];
            let n = conn.read(&mut buf).unwrap();
            assert!(std::str::from_utf8(&buf[..n]).unwrap().starts_with("GET /x HTTP/1.0"));
            conn.write_all(b"HTTP/1.0 200 OK\r\n\r\n{\"ok\": true}").unwrap();
        });
        assert_eq!(api_json(&addr.to_string(), "/x"), Some(serde_json::json!({"ok": true})));
        server.join().unwrap();
        assert!(!listening(addr.port())); // the listener is gone
        assert_eq!(api_json(&addr.to_string(), "/x"), None);
    }
}
