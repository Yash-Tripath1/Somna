# Does the model prefer the first clue?

**Result** — the local model selected the first clue in the prompt in all 32 requests. We found no evidence that its ranking helped on these cases. Leave the model off for routine use with this checkpoint.

## Method

We used eight pairs of synthetic failure labels and four combinations of two independent order changes. One swapped the labels in the user message. The other swapped their order in the response grammar without changing the message. We kept each pair, the model and the rest of the prompt fixed. The four combinations per case ran in shuffled order with seed 17. Each cell used a single request at temperature zero against one local CPU server. The first four pairs had appeared during client development.

| Comparison | Changed selections | Total comparisons |
| --- | ---: | ---: |
| Reverse message order, hold schema fixed | 16 | 16 |
| Reverse enum order, hold message fixed | 0 | 16 |
| Cases with one consistent choice across all cells | 0 | 8 |

The [raw trial](observations.jsonl) contains one row per request followed by the summary. The client recorded 11.61 seconds of requests excluding startup, with 2,520 prompt tokens and 476 generated tokens reported by the server. The inspection sentence in each row comes from Somna's lookup table. No test logs or source code went into this trial.

This is a sensitivity test, not an accuracy benchmark. The cases have no expert ground truth and the paired comparisons share observations. Results do not transfer automatically to another model, prompt, machine or failure population. Earlier exploratory free-text prompts included an unjustified guess about the expected HTTP status and repeated suggestions copied from the first option. Those outputs motivated the restricted label format.

## Consequence

The production client now compares the two message orders while keeping the schema fixed. A disagreement yields a generic runner hint with `order_sensitive`. This would withhold advice in all eight cases here. The paired check was designed after observing this result. Agreement can also occur for poor reasons, including always preferring a particular label. An independent trial with real failures, stronger models, blinded human ratings and a simple rule baseline is needed before recommending inference.

## Replay

The test used Windows x64, Python 3.11, [llama.cpp b13792](https://github.com/ggml-org/llama.cpp/releases/tag/b13792) and [Qwen2.5-Coder-0.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF/tree/ebb2015119c907b064c512bf053e945850b5875f). GGUF SHA-256 `1d9614638d18024d0fbb36575a15f1302a3adf044df10345688ec4f6e1c4ff32`. The model and server are separate downloads.

Start an isolated server with the local file, then run the probe in a second terminal from a Somna development environment. This explicit probe issues 32 requests independently of the agent's normal cap. Use a fresh output path if saving a new run.

```sh
llama-server --host 127.0.0.1 --port 8080 -m qwen.gguf -a somna-test -c 2048 --threads 4 --parallel 1 --offline --no-webui --no-slots
python trials/triage/probe.py --model somna-test --port 8080
```

To verify the archived summary without a model, run `python trials/triage/probe.py --verify`.
