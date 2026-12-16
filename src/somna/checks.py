"""Pure file parsers. Never load target packages or execute their code."""

import posixpath
import re
import tomllib
import warnings
from urllib.parse import unquote

KINDS = {".py": "Python", ".toml": "TOML", ".md": "Markdown"}
INLINE = re.compile(
    r"(?<!!)\[[^\[\]\n]*\]\(\s*(<[^>\n]+>|[^\s()<>]+)(?:\s+[\"'][^\"']*[\"'])?\s*\)"
)
FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})")
SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def links(path, text, labels):
    """Simple inline links only. Ignore anchors, sites, images and code examples."""
    fence = ""
    for n, line in enumerate(text.splitlines(), 1):
        mark = FENCE.match(line)
        if fence:
            if mark and mark[1].startswith(fence) and not line[mark.end() :].strip():
                fence = ""
            continue
        if mark:
            fence = mark[1]
            continue
        if line.startswith(("    ", "\t")):
            continue
        label = re.fullmatch(r" {0,3}\(([a-zA-Z0-9_/.-]+)\)=\s*", line)
        if label:
            labels.append(label[1])
            continue
        line = re.sub(r"\x60[^\x60]*\x60", "", line)
        for match in INLINE.finditer(line):
            target = re.split(r"[?#]", match[1].strip("<>"), maxsplit=1)[0]
            if not target or target.startswith("/") or SCHEME.match(target):
                continue
            target = unquote(target)
            if "\\" in target or target.startswith("/") or "\0" in target:
                continue
            yield [n, posixpath.normpath(posixpath.join(posixpath.dirname(path), target)), target]


def parse(path, kind, raw):
    result = {"links": [], "issues": [], "labels": []}
    if raw is None:
        result["issues"].append(["unsupported", 0, "not a regular file or exceeds 1 MiB"])
        return result
    try:
        if kind == "Python":
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                compile(raw, path, "exec", dont_inherit=True, optimize=0)
        elif kind == "TOML":
            tomllib.loads(raw.decode("utf8"))
        else:
            result["links"] = list(links(path, raw.decode("utf8"), result["labels"]))
    except SyntaxError as exc:
        result["issues"].append(["syntax", exc.lineno or 0, "Python compilation failed"])
    except tomllib.TOMLDecodeError as exc:
        line = re.search(r"at line (\d+)", str(exc))
        result["issues"].append(["toml", int(line[1]) if line else 0, "invalid TOML"])
    except (ValueError, LookupError, OverflowError, RecursionError, UnicodeError):
        result["issues"].append(["unsupported", 0, "parser or encoding limit"])
    return result
