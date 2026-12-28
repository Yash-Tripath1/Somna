use super::*;
fn board() -> Board {
    let mut b = Board::default();
    b.receive("reset\twork\t12abc\tpython\t99\t1\t98\t12:30:11\t");
    for i in 0..24 {
        b.receive(&format!("task\tunit{i}\tpassed\tpytest\t3.4\tReady"));
    }
    b
}
#[test]
fn help_explains_status_and_cannot_start_work() {
    let mut b = board();
    b.event("?", "", true);
    for (w, h) in [(46, 14), (80, 24)] {
        let frame = b.render(w, h, "", true, false);
        assert_eq!(frame.split('\x1e').count(), h);
        assert!(frame.contains("Inputs changed") && frame.contains("Confirm with y"));
        assert!(!frame.contains('…'));
    }
    assert!(b.render(80, 24, "", false, false).contains("--allow-run"));
    b.event("a", "", true);
    assert_eq!(b.event("y", "", true), "");
    b.event("?", "", true);
    assert!(b.render(80, 24, "", true, false).contains("unit0"));
    b.event("r", "", true);
    b.event("?", "", true);
    assert!(!b.help && b.confirm.is_empty());
}

#[test]
fn bounded_screen() {
    let mut b = board();
    for (w, h) in [(46, 14), (78, 20), (100, 32), (200, 60)] {
        for _ in 0..28 {
            b.event("j", "", false);
        }
        let s = b.render(w, h, "", false, false);
        assert_eq!(s.split('\x1e').count(), h);
        assert!(s.split('\x1e').all(|l| l.chars().count() <= w));
        assert!(s.contains("unit23"));
    }
}
#[test]
fn next_pending_wraps_and_skips_passes() {
    let mut b = board();
    b.lists[0][5].status = "stale".into();
    b.cursor[0] = 17;
    b.event("n", "", false);
    assert_eq!(b.cursor[0], 5);
    b.lists[0].clear();
    b.event("n", "", false);
    assert_eq!(b.message, "No pending checks");
}
#[test]
fn confirmation_requires_permission_and_idle() {
    let mut b = board();
    for (busy, allow) in [("running", true), ("", false)] {
        b.event("r", busy, allow);
        assert_eq!(b.event("y", busy, allow), "");
    }
    b.event("a", "", true);
    b.event("n", "", true);
    assert_eq!(b.event("y", "", true), "");
    b.event("j", "", true);
    b.event("r", "", true);
    assert_eq!(b.event("y", "", true), "run unit1");
    assert_eq!(b.tab, 2);
}
#[test]
fn sanitize_and_scroll() {
    let mut b = board();
    b.receive(&format!(
        "issue\tREADME.md:10\tmissing-link\t\t\t{}\x1b[2JEND",
        "x".repeat(1200)
    ));
    b.event("tab", "", false);
    for _ in 0..40 {
        b.event("]", "", false);
    }
    let frame = b.render(60, 16, "", false, false);
    assert!(frame.contains("END") && !frame.contains('\x1b'));
}
#[test]
fn reset_cancels_pending_run() {
    let mut b = board();
    b.event("a", "", true);
    b.receive("reset\twork\t12abc\tpython\t99\t1\t98\t12:30:11\tinvalid config");
    assert_eq!(b.event("y", "", true), "");
    assert!(b.render(80, 24, "", true, false).contains("invalid config"));
}
