# On-demand local inference

Run the demo from the Somna checkout with Python 3.11+ and uv.

```sh
uv run python trials/local_llm/demo.py --compare
```

For a portable build, run `uv run python tools/build_bot.py`, then
`python -I -S dist/somna-llm-demo.pyz`. Add `--rules` to run the control alone or
`--compare` to run rules, Qwen and Qwen with reversed option order. Each arm
creates a disposable virtual environment without pip and a separate SQLite file.
Only the demonstration executes generated fixture code. It does not install dependencies.

## Runtime

The offline adapter expects a trusted local installation under
`~/.somna/qwen-cpu/`. This directory is outside Git. Put the llama.cpp
`llama-completion` executable (`.exe` on Windows), its matching CPU libraries
and the Qwen2.5-Coder-0.5B-Instruct GGUF named `qwen.gguf` there. Use the
[llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases)
and [Qwen weights](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF)
if you do not have compatible files. The tested Windows installation reused
build 13792 and an existing quantized 491,400,064-byte GGUF. Nothing is fetched
at runtime. No server, API key or background process is needed.
If the runtime is unavailable the probe uses the deterministic order.

## A real checkout

Run `somna bot --log failure.log --local` in a project with a conventional
`.venv`. Supply a current relative UTF-8 log under 1 MiB. Omit `--local` for rules
alone. Do not combine it with the separate `--model` server option. Git hooks
never request model inference. The dependency scan determines the exit code.

The new probe handles Python's `AttributeError: module 'widget' has no attribute 'render'`
form for top-level modules. It looks for .py files or package initializers
in the checkout, src and site-packages. A missing dependency or a single
candidate needs no inference. With two competing files and new evidence,
Qwen may choose which to read first. An unchanged repeat uses recorded order
and checks the current file again. Only fixed caller, history and change
categories enter the prompt. No identifiers, raw log lines or source text
are sent. Inference runs once with three CPU threads, a 512-token context,
six output tokens maximum, a two-choice grammar and a 15-second timeout.

The selected file is parsed without being executed. A visible definition
undercuts the suggestion. Dynamic exports or complex statements can leave
the problem unresolved. At most two files of up to 64 KiB each are checked.
Verify the actual imported path before acting. The probe cannot prove which
module Python loaded or identify every compiled extension or runtime patch.
The live database `~/.somna/api.sqlite3` stores a hashed project and API key,
file size and modification time hints, the suspect category and time. These
hints can go stale. This is separate from the historical replay.

## What the demonstration measures

The driver generates actual Python exceptions with known module search order.
The answer key stays outside the selector. Six cases have a known suspect,
one has a missing dependency and one has dynamic exports that warrant abstention.
The timer covers dependency inspection and investigation, excluding environment
creation and fixture execution. Token counts use llama.cpp performance counters.
Only API source inspections count toward the file totals.

In the Windows development run, each arm found all six static leads and left
the dynamic case unresolved. Qwen chose workspace on all ten calls across
both orderings. It saved one file read per arm, a result reproducible with a
fixed workspace preference on changed inputs. The results do not establish a
reasoning advantage, a speedup or accuracy on independent failures.
