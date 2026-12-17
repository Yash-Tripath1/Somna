//! Local helper for Somna. Python owns Git discovery, hashing and evidence.
mod guard;

use guard::{collect, Entry};
use std::io::{self, Read, Write};

const BUDGET: u64 = 64 << 20;
const MAX_REQUEST: u64 = 8 << 20;
const MAGIC: &[u8] = b"SOMNA1\0";

fn respond(input: &[u8], mut out: impl Write) -> io::Result<()> {
    let invalid = || io::Error::other("invalid Somna request");
    let body = input.strip_prefix(MAGIC).ok_or_else(invalid)?;
    if input.len() as u64 > MAX_REQUEST || !input.ends_with(&[0]) {
        return Err(invalid());
    }
    let names = std::str::from_utf8(body).map_err(|_| invalid())?;
    let mut left = BUDGET;
    out.write_all(MAGIC)?;
    for (index, record) in names.split_terminator('\0').enumerate() {
        let limit = match record.as_bytes().first() {
            Some(b'r') => BUDGET,
            Some(b's') => 1 << 20,
            Some(b'?') => 0,
            _ => return Err(invalid()),
        };
        let entry = collect(&record[1..], limit, &mut left)
            .map_err(|e| io::Error::other(format!("input {}: {e}", index + 1)))?;
        out.write_all(record.as_bytes())?;
        out.write_all(&[0])?;
        match entry {
            Entry::Data(mode, bytes) => {
                out.write_all(&[mode])?;
                out.write_all(&(bytes.len() as u64).to_le_bytes())?;
                out.write_all(&bytes)?;
            }
            Entry::Missing => out.write_all(&[2])?,
            Entry::Unsupported => out.write_all(&[3])?,
            Entry::Present => out.write_all(&[4])?,
        }
    }
    out.flush()
}

fn main() -> io::Result<()> {
    let mut request = Vec::new();
    io::stdin().take(MAX_REQUEST + 1).read_to_end(&mut request)?;
    respond(&request, io::BufWriter::new(io::stdout().lock()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_bad_requests() {
        for input in [
            b"legacy\0".as_slice(), b"SOMNA1\0rfoo", b"SOMNA1\0r../x\0",
            b"SOMNA1\0r/absolute\0", b"SOMNA1\0r.git/config\0",
            b"SOMNA1\0xfoo\0", b"SOMNA1\0r\xff\0", b"SOMNA1\0\0",
        ] {
            assert!(respond(input, io::sink()).is_err());
        }
    }
}
