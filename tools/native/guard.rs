//! Resolve one component at a time and pin directories until the read is verified.
use std::fs::{File, Metadata, OpenOptions};
use std::io::{self, Read};
use std::path::{Path, PathBuf};

#[cfg(test)]
#[path = "guard_tests.rs"]
mod tests;

#[cfg(not(any(windows, all(target_os = "linux", target_arch = "x86_64"))))]
compile_error!("native reader supports Windows and Linux x86_64; use Python elsewhere");

#[cfg(windows)]
mod platform {
    use super::*;
    use std::ffi::c_void;
    use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
    use std::os::windows::io::AsRawHandle;

    #[repr(C)]
    #[derive(Default, PartialEq)]
    pub struct Identity {
        volume: u64,
        id: [u8; 16],
    }

    #[link(name = "kernel32")]
    extern "system" {
        fn GetFileInformationByHandleEx(
            handle: *mut c_void, class: i32, info: *mut Identity, length: u32,
        ) -> i32;
    }

    pub fn identity(file: &File, _: &Metadata) -> io::Result<Identity> {
        const FILE_ID_INFO: i32 = 18;
        let mut id = Identity::default();
        // SAFETY: a live borrowed handle and writable FILE_ID_INFO of exactly the stated size.
        let ok = unsafe {
            GetFileInformationByHandleEx(
                file.as_raw_handle(), FILE_ID_INFO, &mut id, size_of::<Identity>() as u32,
            )
        };
        if ok == 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(id)
    }

    pub fn open(path: &Path, _: bool) -> io::Result<File> {
        const SHARE_READ: u32 = 1;
        const BACKUP_SEMANTICS: u32 = 0x02000000;
        const OPEN_REPARSE_POINT: u32 = 0x00200000;
        // Attribute-only opens do not enforce sharing. Pin with read access instead.
        OpenOptions::new().read(true).share_mode(SHARE_READ)
            .custom_flags(BACKUP_SEMANTICS | OPEN_REPARSE_POINT).open(path)
    }

    pub fn special(meta: &Metadata) -> bool {
        meta.file_attributes() & 0x400 != 0
    }

    pub fn child(path: &Path, _: &File) -> PathBuf { path.to_owned() }
    pub fn executable(_: &Metadata) -> u8 { 0 }

    pub fn valid(part: &str) -> bool {
        let stem = part.split('.').next().unwrap().trim_end().to_ascii_uppercase();
        !part.contains([':', '\\']) && !part.ends_with(['.', ' '])
            && !matches!(stem.as_str(), "CON" | "NUL" | "PRN" | "AUX" | "CONIN$" | "CONOUT$")
            && !["COM", "LPT"].iter().any(|prefix| {
                stem.strip_prefix(prefix).is_some_and(|n|
                    n.chars().count() == 1 && "0123456789¹²³".contains(n))
            })
    }
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod platform {
    use super::*;
    use std::os::fd::AsRawFd;
    use std::os::unix::fs::{MetadataExt, OpenOptionsExt};

    pub type Identity = (u64, u64, i64, i64);

    pub fn identity(_: &File, meta: &Metadata) -> io::Result<Identity> {
        Ok((meta.dev(), meta.ino(), meta.ctime(), meta.ctime_nsec()))
    }

    pub fn open(path: &Path, data: bool) -> io::Result<File> {
        // Linux x86_64 flags. Inspect without opening FIFOs/devices for reading.
        const O_PATH: i32 = 0x200000;
        const O_NOFOLLOW: i32 = 0x20000;
        const O_NONBLOCK: i32 = 0x800;
        OpenOptions::new().read(true)
            .custom_flags(O_NOFOLLOW | if data { O_NONBLOCK } else { O_PATH }).open(path)
    }

    pub fn child(_: &Path, file: &File) -> PathBuf {
        PathBuf::from(format!("/proc/self/fd/{}", file.as_raw_fd()))
    }

    pub fn special(meta: &Metadata) -> bool { meta.is_symlink() }
    pub fn executable(meta: &Metadata) -> u8 { u8::from(meta.mode() & 0o100 != 0) }
    pub fn valid(_: &str) -> bool { true }
}

#[derive(PartialEq)]
struct Stamp {
    id: platform::Identity,
    len: u64,
    modified: std::time::SystemTime,
    mode: u8,
}

fn stamp(file: &File) -> io::Result<Stamp> {
    let meta = file.metadata()?;
    if !meta.is_file() || platform::special(&meta) {
        return Err(changed());
    }
    Ok(Stamp {
        id: platform::identity(file, &meta)?,
        len: meta.len(),
        modified: meta.modified()?,
        mode: platform::executable(&meta),
    })
}

fn changed() -> io::Error {
    io::Error::other("working file changed during scan, retry")
}

struct Pin {
    _handles: Vec<File>,
    path: PathBuf,
    stamp: Stamp,
}

enum Lookup {
    Missing,
    Unsupported,
    Regular(Pin),
}

fn inspect(name: &str) -> io::Result<Lookup> {
    if name.split('/').any(|s| matches!(s, "" | "." | "..")
        || s.eq_ignore_ascii_case(".git") || !platform::valid(s)) {
        return Err(io::Error::other("unsafe Git path"));
    }
    let mut handles = Vec::new();
    let mut path = PathBuf::new();
    let mut parts = name.split('/').peekable();
    while let Some(part) = parts.next() {
        path.push(part);
        let file = match platform::open(&path, false) {
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(Lookup::Missing),
            other => other?,
        };
        let meta = file.metadata()?;
        if platform::special(&meta) {
            return Ok(Lookup::Unsupported);
        }
        if parts.peek().is_none() {
            if !meta.is_file() {
                return Ok(Lookup::Unsupported);
            }
            let stamp = stamp(&file)?;
            handles.push(file);
            return Ok(Lookup::Regular(Pin { _handles: handles, path, stamp }));
        }
        if !meta.is_dir() {
            return Ok(Lookup::Unsupported);
        }
        path = platform::child(&path, &file);
        handles.push(file);
    }
    Err(io::Error::other("empty path"))
}

impl Pin {
    fn verify(&self, name: &str, file: &File) -> io::Result<()> {
        if stamp(file)? != self.stamp {
            return Err(changed());
        }
        // Resolve again from the root, not through a possibly detached parent.
        match inspect(name)? {
            Lookup::Regular(current) if current.stamp == self.stamp => Ok(()),
            _ => Err(changed()),
        }
    }

    fn read(&self, name: &str) -> io::Result<Vec<u8>> {
        let file = platform::open(&self.path, true)?;
        if stamp(&file)? != self.stamp {
            return Err(changed());
        }
        let mut bytes = Vec::with_capacity(self.stamp.len as usize);
        (&file).take(self.stamp.len).read_to_end(&mut bytes)?;
        if bytes.len() as u64 != self.stamp.len {
            return Err(changed());
        }
        self.verify(name, &file)?;
        Ok(bytes)
    }
}

pub enum Entry {
    Data(u8, Vec<u8>),
    Missing,
    Unsupported,
    Present,
}

pub fn collect(name: &str, limit: u64, left: &mut u64) -> io::Result<Entry> {
    match inspect(name)? {
        Lookup::Missing => Ok(Entry::Missing),
        _ if limit == 0 => Ok(Entry::Present),
        Lookup::Unsupported => Ok(Entry::Unsupported),
        Lookup::Regular(pin) => {
            if pin.stamp.len > limit {
                return Ok(Entry::Unsupported);
            }
            *left = left.checked_sub(pin.stamp.len)
                .ok_or_else(|| io::Error::other("working inputs exceed 64 MiB"))?;
            Ok(Entry::Data(pin.stamp.mode, pin.read(name)?))
        }
    }
}
