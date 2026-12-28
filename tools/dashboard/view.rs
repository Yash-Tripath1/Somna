use super::Board;

const BASE: u8 = 234;
const PANEL: u8 = 235;
const SELECT: u8 = 24;
const WHITE: u8 = 255;
const MUTED: u8 = 248;
const MINT: u8 = 121;
const SKY: u8 = 117;
const LILAC: u8 = 147;
const AMBER: u8 = 222;
const RED: u8 = 210;

fn tone(state: &str) -> u8 {
    match state {
        "passed" | "reused" => MINT,
        "new" | "stale" | "blocked" => AMBER,
        "running" => SKY,
        _ => RED,
    }
}
fn fit(text: &str, n: usize) -> String {
    let mut out: String = text.chars().take(n).collect();
    if n > 0 && text.chars().nth(n).is_some() {
        out.pop();
        out.push('…');
    }
    format!("{out:<n$}")
}
struct Canvas {
    width: usize,
    color: bool,
    lines: Vec<String>,
}
impl Canvas {
    fn line(&mut self, bg: u8, parts: &[(&str, u8)]) {
        let mut line = String::new();
        let mut left = self.width;
        if self.color {
            line.push_str(&format!("\x1b[48;5;{bg}m"))
        }
        for (s, fg) in parts {
            if left == 0 {
                break;
            }
            if self.color {
                line.push_str(&format!("\x1b[38;5;{fg}m"))
            }
            let n = s.chars().count().min(left);
            line.push_str(&fit(s, n));
            left -= n;
        }
        if self.color {
            line.push_str(&" ".repeat(left));
            line.push_str("\x1b[0m")
        }
        self.lines.push(line);
    }
    fn pair(&mut self, bg: u8, left: &str, fg: u8, right: &str, tint: u8) {
        let n = self.width.saturating_sub(right.chars().count() + 1);
        self.line(bg, &[(&fit(left, n), fg), (right, tint)])
    }
}

impl Canvas {
    fn guide(mut self, height: usize, enabled: bool) -> String {
        self.pair(PANEL, "  ◐ SOMNA   /   Quick guide", WHITE, "? back", SKY);
        self.line(BASE, &[("  Which checks need another run?", LILAC)]);
        for (state, meaning) in [
            ("passed", "Earlier pass still applies"),
            ("new", "No result to reuse yet"),
            ("stale", "Inputs changed. Check again."),
            ("blocked", "Needs a check, file or tool"),
            ("failed", "Last run found a problem"),
        ] {
            self.line(
                BASE,
                &[
                    ("  ", WHITE),
                    (&format!("{:<10}", state.to_uppercase()), tone(state)),
                    (meaning, WHITE),
                ],
            );
        }
        self.line(PANEL, &[("  Reusable time is an estimate.", SKY)]);
        self.line(BASE, &[("  1  Checks     Why a check needs work", WHITE)]);
        self.line(BASE, &[("  2  Findings   Syntax and link issues", WHITE)]);
        self.line(
            BASE,
            &[("  3  Run log    Results from this session", WHITE)],
        );
        if enabled {
            self.line(BASE, &[("  r  Recheck one     a  Run pending", MINT)]);
            self.line(BASE, &[("  Review the prompt. Confirm with y.", MUTED)]);
        } else {
            self.line(BASE, &[("  Monitor only. For a trusted project,", SKY)]);
            self.line(
                BASE,
                &[("  restart with --allow-run to run checks.", MUTED)],
            );
        }
        while self.lines.len() < height - 1 {
            self.line(BASE, &[])
        }
        self.line(PANEL, &[("  ? back to dashboard    q quit", WHITE)]);
        self.lines.join("\x1e")
    }
}

impl Board {
    pub(super) fn render(
        &mut self,
        w: usize,
        h: usize,
        busy: &str,
        enabled: bool,
        color: bool,
    ) -> String {
        if w < 46 || h < 14 {
            return fit("Resize to 47 x 14   q quit", w);
        }
        let mut c = Canvas {
            width: w,
            color,
            lines: vec![],
        };
        if self.help {
            return c.guide(h, enabled);
        }
        let wide = w >= 78;
        let meta = |n: usize| self.meta.get(n).map_or("-", String::as_str);
        let mode = if !busy.is_empty() {
            busy
        } else if !self.error().is_empty() {
            "! ERROR"
        } else if enabled {
            "● LIVE  + RUN"
        } else {
            "● MONITOR"
        };
        let accent = if !busy.is_empty() {
            SKY
        } else if !self.error().is_empty() {
            RED
        } else {
            MINT
        };
        let title = format!("  ◐ SOMNA   /   {}", meta(0));
        c.pair(
            PANEL,
            &title,
            WHITE,
            &fit(mode, mode.len().min(w / 2)).trim_end(),
            accent,
        );
        let source = if wide {
            format!(
                "  {}  ·  {}  ·  {} files   {} parsed / {} reused",
                meta(1),
                meta(2),
                meta(3),
                meta(4),
                meta(5)
            )
        } else {
            format!("  {}   ·   {} files", meta(1), meta(3))
        };
        c.pair(BASE, &source, MUTED, &format!("Scan {}", meta(6)), MUTED);

        let tasks = &self.lists[0];
        let count = tasks.len();
        let pass = tasks.iter().filter(|r| r.status == "passed").count();
        let failed = tasks
            .iter()
            .filter(|r| matches!(r.status.as_str(), "failed" | "timeout"))
            .count();
        let pending = count - pass - failed;
        let total: f64 = tasks
            .iter()
            .filter(|r| r.status == "passed")
            .filter_map(|r| r.estimate.parse::<f64>().ok())
            .sum();
        let n = if wide { 16 } else { 8 };
        let bars = if count == 0 { 0 } else { pass * n / count };
        let savings = if wide && total > 0.0 {
            format!("   ~{total:.1}s reusable")
        } else {
            String::new()
        };
        c.line(
            BASE,
            &[
                ("  ", WHITE),
                (&"━".repeat(bars), MINT),
                (&"─".repeat(n - bars), MUTED),
                (&format!("  {pass}/{count} passed"), MINT),
                (&format!("  {pending} pending"), AMBER),
                (
                    &format!("  {failed} failed"),
                    if failed > 0 { RED } else { MUTED },
                ),
                (&savings, SKY),
            ],
        );
        let mut tabs = vec![];
        for (i, name) in ["Checks", "Findings", "Run log"].iter().enumerate() {
            let marker = if self.tab == i { "▸" } else { " " };
            let title = format!(" {marker} {name} {} ", self.lists[i].len());
            let tint = if i == self.tab {
                SKY
            } else if i == 1 && !self.lists[1].is_empty() {
                RED
            } else {
                MUTED
            };
            tabs.push((title, tint));
        }
        c.line(
            PANEL,
            &tabs
                .iter()
                .map(|(s, t)| (s.as_str(), *t))
                .collect::<Vec<_>>(),
        );
        let rows = self.rows();
        let pos = self.cursor[self.tab];
        let page = ((h - 9) / 2).min(rows.len()).max(1);
        let start = (pos + 1).saturating_sub(page);
        let counter = if rows.is_empty() {
            String::new()
        } else {
            format!("{} / {}", pos + 1, rows.len())
        };
        let (label, right) = match self.tab {
            0 => ("CHECK", "RUNNER       EST."),
            1 => ("LOCATION", ""),
            _ => ("TASK", "TIME      ELAPSED"),
        };
        let header = if wide {
            format!(
                "   {:<13}{}{right}",
                "STATE",
                fit(&format!("{label}   {counter}"), w - 18 - right.len())
            )
        } else {
            format!("   {:<13}{label}   {counter}", "STATE")
        };
        c.line(BASE, &[(&header, MUTED)]);
        for (i, row) in rows.iter().enumerate().skip(start).take(page) {
            let active = i == pos;
            let marker = if active { " ▸ " } else { "   " };
            let bg = if active { SELECT } else { BASE };
            let measure = if row.estimate.parse::<f64>().is_ok() {
                format!("{}s", row.estimate)
            } else {
                "-".into()
            };
            let right = if wide && self.tab != 1 {
                format!("{:<9} {:>7}  ", row.runner, measure)
            } else {
                String::new()
            };
            let available = w - 16 - right.len().min(w - 16);
            let name_width = if wide && self.tab == 0 {
                (available / 2).min(21)
            } else {
                available
            };
            let reason = if name_width < available {
                format!(
                    "{}  ",
                    fit(
                        row.detail.first().map_or("", String::as_str),
                        available - name_width - 2,
                    )
                )
            } else {
                String::new()
            };
            c.line(
                bg,
                &[
                    (marker, SKY),
                    (&fit(&row.status.to_uppercase(), 13), tone(&row.status)),
                    (&fit(&row.name, name_width), WHITE),
                    (&reason, if active { WHITE } else { MUTED }),
                    (&right, if active { WHITE } else { MUTED }),
                ],
            );
        }
        if rows.is_empty() {
            let tip = match self.tab {
                0 if !self.error().is_empty() => "  Could not load checks",
                0 => "  No checks configured in somna.toml",
                1 if meta(1) == "-" => "  No scan available",
                1 => "  No scanner findings",
                _ => "  No runs in this session",
            };
            c.line(BASE, &[(tip, MUTED)])
        }

        let mut detail = vec![];
        let title = match self.tab {
            0 => "INSPECT",
            1 => "FINDING",
            _ => "OUTPUT",
        };
        if self.tab == 0 && !self.error().is_empty() {
            detail.push(self.error().to_string())
        } else if let Some(item) = self.selected() {
            detail.push(item.name.clone());
            detail.extend(item.detail.clone());
        } else {
            detail.push(
                match self.tab {
                    0 => "Add checks in somna.toml. Press 2 for scanner findings.",
                    1 => "Scanning Python syntax, TOML and local Markdown links.",
                    _ => "Results from checks started here appear in this session.",
                }
                .into(),
            )
        }
        // The wire format uses printable ASCII, so byte offsets are also columns.
        let mut lines = Vec::new();
        for text in &detail {
            let mut rest = text.as_str();
            while rest.len() > w - 5 {
                let n = rest[..w - 5]
                    .rfind(' ')
                    .filter(|i| *i > w / 3)
                    .unwrap_or(w - 5);
                lines.push(&rest[..n]);
                rest = rest[n..].trim_start();
            }
            lines.push(rest);
        }
        let space = h - c.lines.len() - 3;
        let offset = self.scroll.min(lines.len().saturating_sub(space));
        let more = if lines.len() > space {
            format!(
                "{}-{} / {}    [ ] scroll",
                offset + 1,
                offset + space,
                lines.len()
            )
        } else {
            String::new()
        };
        c.pair(PANEL, &format!("  {title}"), LILAC, &more, MUTED);
        for (i, s) in lines.iter().enumerate().skip(offset).take(space) {
            c.line(
                BASE,
                &[
                    ("  │ ", LILAC),
                    (
                        s,
                        if i == 0 {
                            WHITE
                        } else if i == 1 {
                            SKY
                        } else {
                            MUTED
                        },
                    ),
                ],
            );
        }
        while c.lines.len() < h - 2 {
            c.line(BASE, &[])
        }
        if !self.confirm.is_empty() {
            let what = if self.confirm == "*" {
                "all pending checks"
            } else {
                &self.confirm
            };
            c.line(PANEL, &[(&format!("  Run {what} + prerequisites?"), AMBER)]);
            c.line(PANEL, &[("  y confirm    any other key cancels", WHITE)]);
        } else {
            let note = if !self.message.is_empty() {
                self.message.as_str()
            } else if !busy.is_empty() {
                busy
            } else if !self.error().is_empty() {
                "Scan or plan error   See Checks"
            } else if self.tab == 0 && !self.lists[1].is_empty() {
                "2 review scanner findings"
            } else if self.tab == 0 && count > 0 && pass == count {
                if enabled {
                    "All checks current    r recheck selected"
                } else {
                    "All checks current    Monitoring edits"
                }
            } else if self.tab == 0 && count == 0 {
                "2 view findings    ? help"
            } else if enabled && self.tab != 0 {
                "1 checks    a run pending"
            } else if enabled {
                "a run pending    r recheck selected"
            } else {
                "Monitor only   --allow-run enables checks"
            };
            c.line(
                BASE,
                &[
                    ("  ", WHITE),
                    (
                        note,
                        if !self.message.is_empty() || !self.error().is_empty() {
                            AMBER
                        } else {
                            SKY
                        },
                    ),
                ],
            );
            let help = if wide {
                "  ↑↓ move  Tab switch  n pending  [ ] scroll  g refresh  ? help  q quit"
            } else {
                "  j/k move   Tab next   ? help   q quit"
            };
            c.line(PANEL, &[(help, WHITE)]);
        }
        self.scroll = offset;
        c.lines.join("\x1e")
    }
}
