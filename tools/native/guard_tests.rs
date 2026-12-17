use super::*;
use std::fs;
use std::time::{Duration, UNIX_EPOCH};

struct Fixture(String);

impl Fixture {
    fn create(case: &str) -> Self {
        let dir = format!("somna-{}-{case}", std::process::id());
        fs::create_dir(&dir).unwrap();
        for (name, bytes) in [("a", b"aaa"), ("b", b"bbb")] {
            let mut file = File::create(format!("{dir}/{name}")).unwrap();
            std::io::Write::write_all(&mut file, bytes).unwrap();
            file.set_modified(UNIX_EPOCH + Duration::from_secs(1600000000)).unwrap();
        }
        Self(dir)
    }
    fn path(&self, file: &str) -> String { format!("{}/{file}", self.0) }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        fs::remove_file(self.path("a")).unwrap();
        fs::remove_file(self.path("b")).unwrap();
        fs::remove_dir(&self.0).unwrap();
    }
}

#[test]
fn different_file_same_size_and_time_is_rejected() {
    let dir = Fixture::create("identity");
    let a = dir.path("a");
    let b = dir.path("b");
    let Lookup::Regular(pin) = inspect(&a).unwrap() else { panic!() };
    let other = File::open(&b).unwrap();
    let meta = other.metadata().unwrap();
    assert_eq!(meta.len(), pin.stamp.len);
    assert_eq!(meta.modified().unwrap(), pin.stamp.modified);
    assert!(pin.verify(&a, &other).is_err());
    assert!(pin.verify(&b, &File::open(&a).unwrap()).is_err());
    assert_eq!(pin.read(&a).unwrap(), b"aaa");
}

#[test]
fn change_is_blocked_or_detected() {
    let dir = Fixture::create("replacement");
    let a = dir.path("a");
    let b = dir.path("b");
    let Lookup::Regular(pin) = inspect(&a).unwrap() else { panic!() };
    let file = File::open(&a).unwrap();
    #[cfg(windows)]
    {
        assert!(OpenOptions::new().write(true).open(&a).is_err());
        assert!(fs::rename(&a, dir.path("moved")).is_err());
        assert!(pin.verify(&a, &file).is_ok());
        drop(pin);
        drop(file);
        assert!(OpenOptions::new().write(true).open(&a).is_ok());
        fs::rename(&a, dir.path("moved")).unwrap();
        fs::rename(dir.path("moved"), &a).unwrap();
        assert!(Path::new(&b).exists());
    }
    #[cfg(unix)]
    {
        fs::rename(&a, dir.path("moved")).unwrap();
        fs::rename(&b, &a).unwrap();
        assert!(pin.verify(&a, &file).is_err());
        assert!(pin.read(&a).is_err());
        fs::rename(dir.path("moved"), &b).unwrap();
    }
}

#[test]
fn budget_and_absence() {
    let dir = Fixture::create("limits");
    let a = dir.path("a");
    let mut left = 3;
    assert!(matches!(collect(&a, 2, &mut left), Ok(Entry::Unsupported)));
    assert!(matches!(collect(&a, 0, &mut left), Ok(Entry::Present)));
    assert!(matches!(collect(&dir.path("gone"), 3, &mut left), Ok(Entry::Missing)));
    assert!(matches!(collect(&dir.0, 3, &mut left), Ok(Entry::Unsupported)));
    assert!(matches!(collect(&a, 3, &mut left), Ok(Entry::Data(_, _))));
    assert!(collect(&a, 3, &mut left).is_err());
}

#[cfg(windows)]
#[test]
fn reject_device_and_stream_names() {
    for name in ["C:/work", "a:stream", "a\\b", "NUL", "con.txt", "a/lpt1", "foo."] {
        assert!(inspect(name).is_err());
    }
}

#[cfg(unix)]
#[test]
fn links_are_unsupported() {
    let dir = Fixture::create("links");
    let link = dir.path("link");
    std::os::unix::fs::symlink(".", &link).unwrap();
    assert!(matches!(inspect(&link), Ok(Lookup::Unsupported)));
    assert!(matches!(inspect(&format!("{link}/a")), Ok(Lookup::Unsupported)));
    fs::remove_file(link).unwrap();
}
