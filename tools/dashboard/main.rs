//! Stateful terminal front end. The Python host owns the TTY and the verification worker.
//! Input is a stream of tab-delimited records. Only "draw" requests a reply.
//! Each reply contains an action, a tab and a frame with RS-separated screen lines.
use std::io::{self, BufRead, Write};
mod view;

#[derive(Default)]
struct Item {
    name: String,
    status: String,
    runner: String,
    estimate: String,
    detail: Vec<String>,
}

#[derive(Default)]
struct Board {
    // Repository, revision, reader, checked files, parsed, reused, last scan, plan error.
    meta: Vec<String>,
    lists: [Vec<Item>; 3],
    tab: usize,
    cursor: [usize; 3],
    scroll: usize,
    confirm: String,
    message: String,
    help: bool,
}

impl Board {
    fn rows(&self) -> &[Item] {
        &self.lists[self.tab]
    }
    fn selected(&self) -> Option<&Item> {
        self.rows().get(self.cursor[self.tab])
    }
    fn error(&self) -> &str {
        self.meta.get(7).map_or("", String::as_str)
    }
    fn event(&mut self, key: &str, busy: &str, enabled: bool) -> String {
        self.cursor[self.tab] = self.cursor[self.tab].min(self.rows().len().saturating_sub(1));
        if key.is_empty() {
            return String::new();
        }
        self.message.clear();
        if !self.confirm.is_empty() {
            let name = std::mem::take(&mut self.confirm);
            if key == "y" && enabled && busy.is_empty() {
                self.tab = 2;
                self.scroll = 0;
                return format!("run {name}");
            }
            return String::new();
        }
        if key == "?" {
            self.help = !self.help;
            return String::new();
        }
        if self.help && key != "q" {
            return String::new();
        }
        match key {
            "q" => return "quit".into(),
            "refresh" | "g" if busy.is_empty() => return "refresh".into(),
            "tab" | "1" | "2" | "3" => {
                self.tab = key.parse::<usize>().map_or((self.tab + 1) % 3, |i| i - 1);
                self.scroll = 0;
            }
            "n" => {
                self.tab = 0;
                self.scroll = 0;
                let size = self.rows().len();
                if let Some(i) = (1..=size)
                    .map(|d| (self.cursor[0] + d) % size)
                    .find(|&i| self.rows()[i].status != "passed")
                {
                    self.cursor[0] = i;
                } else {
                    self.message = "No pending checks".into()
                }
            }
            "j" | "k" | "up" | "down" => {
                let n = self.cursor[self.tab];
                self.cursor[self.tab] = if key == "j" || key == "down" {
                    (n + 1).min(self.rows().len().saturating_sub(1))
                } else {
                    n.saturating_sub(1)
                };
                self.scroll = 0;
            }
            "[" => self.scroll = self.scroll.saturating_sub(1),
            "]" => self.scroll = self.scroll.saturating_add(1),
            "r" | "a" => {
                if !enabled {
                    self.message =
                        "Monitor only   Restart with --allow-run in a trusted checkout".into()
                } else if !busy.is_empty() {
                    self.message = "Wait for the current operation".into()
                } else if !self.error().is_empty() || self.lists[0].is_empty() {
                    self.message = "No valid plan   Check somna.toml".into()
                } else if key == "a" {
                    self.confirm = "*".into()
                } else if self.tab == 0 {
                    self.confirm = self.selected().unwrap().name.clone()
                } else {
                    self.message = "Select a task on the Checks tab first".into()
                }
            }
            _ => {}
        }
        String::new()
    }

    fn receive(&mut self, line: &str) -> Option<String> {
        let mut parts = line.split('\t');
        let kind = parts.next()?;
        let data: Vec<String> = parts
            .map(|s| {
                s.chars()
                    .filter(|c| c.is_ascii_graphic() || *c == ' ')
                    .collect()
            })
            .collect();
        match kind {
            "reset" if data.len() == 8 => {
                self.meta = data;
                self.lists[0].clear();
                self.lists[1].clear();
                self.confirm.clear();
            }
            "task" | "issue" | "log" if data.len() >= 4 => {
                let idx = match kind {
                    "task" => 0,
                    "issue" => 1,
                    _ => 2,
                };
                let row = Item {
                    name: data[0].clone(),
                    status: data[1].clone(),
                    runner: data[2].clone(),
                    estimate: data[3].clone(),
                    detail: data[4..].to_vec(),
                };
                if idx == 2 {
                    self.lists[idx].insert(0, row);
                    self.lists[idx].truncate(32);
                    self.cursor[idx] = 0;
                    if self.tab == 2 {
                        self.scroll = 0;
                    }
                } else {
                    self.lists[idx].push(row)
                }
            }
            "draw" if data.len() == 6 => {
                let w = data[0].parse().unwrap_or(0).min(240);
                let h = data[1].parse().unwrap_or(0).min(90);
                let enabled = data[4] == "1";
                let key = if (w < 46 || h < 14) && data[2] != "q" {
                    ""
                } else {
                    &data[2]
                };
                let mut action = self.event(key, &data[3], enabled);
                if !self.confirm.is_empty() {
                    action = "hold".into()
                }
                let frame = self.render(w, h, &data[3], enabled, data[5] == "1");
                return Some(format!("{action}\t{frame}"));
            }
            _ => {}
        }
        None
    }
}

fn main() -> io::Result<()> {
    let mut board = Board::default();
    let mut out = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        if let Some(reply) = board.receive(&line?) {
            writeln!(out, "{reply}")?;
            out.flush()?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests;
