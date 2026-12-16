//! Prototype only. Read a list of Git-relative files from a trusted, quiet checkout.
//! Input is NUL-delimited UTF-8. Output is a mode byte, length and bytes per path.
use std::fs::{self, File, Metadata};
use std::io::{self, BufWriter, Read, Write};
use std::path::PathBuf;

const LIMIT: u64 = 64 << 20;

#[cfg(windows)]
fn special(meta: &Metadata) -> bool {
    use std::os::windows::fs::MetadataExt;
    meta.file_attributes() & 0x400 != 0 // FILE_ATTRIBUTE_REPARSE_POINT
}

#[cfg(not(windows))]
fn special(meta: &Metadata) -> bool {
    meta.is_symlink()
}

#[cfg(unix)]
fn executable(meta: &Metadata) -> u8 {
    use std::os::unix::fs::PermissionsExt;
    u8::from(meta.mode() & 0o100 != 0)
}

#[cfg(not(unix))]
fn executable(_: &Metadata) -> u8 { 0 }

fn inspect(name: &str) -> io::Result<(PathBuf, Metadata)> {
    let mut path = PathBuf::new();
    for part in name.split('/') {
        if matches!(part, "" | "." | "..") || part.contains([':', '\\']) {
            return Err(io::Error::other("expected a relative Git path"));
        }
        path.push(part);
        if special(&fs::symlink_metadata(&path)?) {
            return Err(io::Error::other("links are outside the pilot"));
        }
    }
    let meta = fs::symlink_metadata(&path)?;
    if !meta.is_file() || special(&meta) {
        return Err(io::Error::other("expected a regular file"));
    }
    Ok((path, meta))
}

fn main() -> io::Result<()> {
    let mut names = String::new();
    io::stdin().read_to_string(&mut names)?;
    let mut out = BufWriter::new(io::stdout().lock());
    let mut left = LIMIT;
    for name in names.split_terminator('\0') {
        let (path, before) = inspect(name)?;
        let len = before.len();
        left = left.checked_sub(len).ok_or_else(|| io::Error::other("over 64 MiB"))?;
        let file = File::open(path)?;
        out.write_all(&[executable(&before)])?;
        out.write_all(&len.to_le_bytes())?;
        let copied = io::copy(&mut (&file).take(len), &mut out)?;
        let after = file.metadata()?;
        if copied != len || after.len() != len || before.modified()? != after.modified()? {
            return Err(io::Error::other("file changed during read"));
        }
    }
    out.flush()
}
