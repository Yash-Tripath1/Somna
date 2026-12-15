# Prospective feasibility screen · 2026-12-15

Use the first eligible repository in this order. Candidate order reflects a preference for a small packaging utility with a direct console entry, then a CLI package installer, then a formatter. I know their general purpose and that these are Python CLI projects. I have no prior measurements for these traces. Earlier Somna work involved synthetic histories.

1. pypa/build, pyproject-build, src
2. pypa/pipx, pipx, src
3. psf/black, black, src

Require public read-only acquisition of a full non-shallow default branch, an explicit license, recent maintenance (a default tip within 18 months of this screen), and a direct project.scripts entry of the form module:identifier at the tip. Require a regular tracked module or package initializer in the stated layout and syntax supported by CPython 3.11. Do not require a passing declaration check. Consider only tip metadata, licensing and current files needed for feasibility. No historical outcomes, prior states, savings or recurrence may enter selection. On failure record the objective reason and try the next candidate. Never replace an eligible case. Pin the last 150 first-parent commits through the acquired tip or all if shorter.
