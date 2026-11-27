//! The graphics card, from `nvidia-smi`. A broken driver is the case to detect (the voice models
//! then run on the CPU and the gate silences every guest), so the call is bounded in time.

use std::io::Read;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

const LIMIT: Duration = Duration::from_millis(1500);

#[derive(Clone, Debug, PartialEq)]
pub enum Gpu {
    /// Not read yet.
    Unknown,
    /// No `nvidia-smi` on this machine.
    Missing,
    Failed(String),
    Ok {
        name: String,
        util: u32,
        used: u32,
        total: u32,
        temp: u32,
    },
}

/// "NVIDIA GeForce RTX 3060, 20, 2757, 12288, 58" (csv, no units).
pub fn parse(text: &str) -> Option<Gpu> {
    let mut parts = text.lines().next()?.split(',').map(str::trim);
    let name = parts.next()?.trim_start_matches("NVIDIA ").trim_start_matches("GeForce ");
    let mut number = || parts.next()?.parse().ok();
    Some(Gpu::Ok {
        name: name.to_string(),
        util: number()?,
        used: number()?,
        total: number()?,
        temp: number()?,
    })
}

pub fn read() -> Gpu {
    let spawned = Command::new("nvidia-smi")
        .args([
            "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
            "--format=csv,noheader,nounits",
        ])
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn();
    let mut child = match spawned {
        Ok(child) => child,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Gpu::Missing,
        Err(error) => return Gpu::Failed(error.to_string()),
    };
    let started = Instant::now();
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break status,
            Ok(None) if started.elapsed() < LIMIT => std::thread::sleep(Duration::from_millis(10)),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return Gpu::Failed("no answer".into());
            }
        }
    };
    let (mut out, mut err) = (String::new(), String::new());
    if let Some(mut pipe) = child.stdout.take() {
        let _ = pipe.read_to_string(&mut out);
    }
    if let Some(mut pipe) = child.stderr.take() {
        let _ = pipe.read_to_string(&mut err);
    }
    if status.success() {
        if let Some(gpu) = parse(&out) {
            return gpu;
        }
    }
    let why =
        format!("{out}{err}").lines().find(|l| !l.trim().is_empty()).unwrap_or("").to_string();
    Gpu::Failed(if why.is_empty() { format!("exit {status}") } else { why })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_csv_line_is_read() {
        assert_eq!(
            parse("NVIDIA GeForce RTX 3060, 20, 2757, 12288, 58\n"),
            Some(Gpu::Ok { name: "RTX 3060".into(), util: 20, used: 2757, total: 12288, temp: 58 })
        );
        assert_eq!(parse("Failed to initialize NVML"), None);
        assert_eq!(parse(""), None);
    }
}
