# Optional local failure triage

Somna decides whether a check passed before asking for advice. On failure, a rule handles common exceptions and single clues. When several recognized clues compete, an optional local model can pick **one observed clue** to inspect first. The inspection text comes from Somna. The model cannot return a command, edit files, start a check, certify a pass or change scheduling.

## Try it

Use a local [llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) that supports structured chat completions. For example, start an offline CPU server in a separate terminal, using an existing trusted GGUF model. Replace MODEL.gguf with the model path.

```sh
llama-server --model MODEL.gguf --alias somna-local --host 127.0.0.1 --port 8080 --offline --no-webui
```

From a **trusted** project with a configured test runner:

```sh
somna agent --apply --model somna-local
somna agent --apply --watch --model somna-local --max-model-calls 4 --json
somna dashboard --allow-run --ui ABSOLUTE_UI_PATH --model somna-local
```

The dashboard still asks before executing checks. The agent with `--apply` does not. The model is never used for a preview. Model selection comes from your command line. A repository cannot specify the server. Use `--model-port` for a different port. Stop both processes separately with Ctrl+C when finished.

## When is the model called?

- No `--model` means zero requests. Simple hints still work offline.
- A failure must have been observed by this invocation. A reused pass, skipped task, timeout, incomplete result or unstable check cannot trigger inference.
- Somna looks for recognized labels in the runner's last 4 KiB. It handles common failures such as missing imports directly and removes a generic assertion label when more specific evidence exists.
- A matching suggestion for the same task, fingerprint, live flag and labels can be reused in the current process. No model suggestion is saved to task evidence.
- Somna asks twice with the same labels in opposite orders. It shows a model hint only if both replies select the same label. Disagreement gives `order_sensitive` and a generic runner hint. Agreement does not establish correctness. See the [order experiment](../trials/triage/README.md).
- The default limit is two requests per session, including an entire watch session. Set `--max-model-calls` from 0 to 16. A comparison needs two available requests. Errors consume the allowance and stop that comparison. There is no automatic retry. Model requests are synchronous and can delay the next check.
- If the server is unreachable, a reply is malformed or the limit is exhausted, Somna falls back to a runner hint. Advice may be wrong. Inspect the actual failure.

## What crosses the loopback connection?

The HTTP client uses a fixed address, `127.0.0.1`, and path, `/v1/chat/completions`. It does not follow redirects or use environment proxies. Requests contain the selected alias, fixed instructions, the allowed label list, a runner name and two flags for live inputs and input changes. For example:

```json
{"runner":"pytest","signals":["fixture","key_error"],"live_service":false,"inputs_changed":true}
```

Raw output, task names, source text, file paths and environment values are excluded. Test output can still be visible in your terminal and local JSON reports. A local server may log or forward requests. Use a trusted offline server. Somna does not start servers, pull models or connect to a remote fallback.

The client requests at most 32 generated tokens, limits replies to 16 KiB and uses a 20-second socket timeout. The timeout limits stalled I/O, not total wall time. A response must be complete and contain just one supported `focus` from the observed labels. Only the selected label determines the displayed inspection.

Agent result events contain `triage`. Its source can be `rules`, `model` or `session`. Model attempts report `model_calls` and `model_seconds` and successful ones include token counts if the server supplies them. An unavailable model never changes the exit code of verification.
