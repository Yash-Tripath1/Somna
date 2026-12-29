"""Small, optional llama.cpp client for advisory failure triage.

One non-streaming request to a numeric loopback address. No proxy, discovery,
redirects, model downloads, tool calls, source code or raw runner output.
"""

import http.client
import json
import re
from dataclasses import dataclass

MAX_REPLY = 16 * 1024
TIMEOUT = 20

# Only these labels can enter the prompt, even if the test prints instructions.
SIGNALS = {
    "assertion": r"\bAssertionError\b|(?:^|\n)\s*E\s+assert\b",
    "key_error": r"\bKeyError\b",
    "type_error": r"\bTypeError\b",
    "value_error": r"\bValueError\b",
    "attribute_error": r"\bAttributeError\b",
    "index_error": r"\bIndexError\b",
    "unexpected_exception": r"did not raise|unexpected exception",
    "ordering": r"first differing element|sequence[s]? (?:differ|are not equal)",
    "length_mismatch": r"lengths? differ|more elements|assert len\(",
    "empty_or_null": r"\bNoneType\b|is not None|unexpectedly None",
    "json_decode": r"\bJSONDecodeError\b|invalid JSON",
    "http": r"\bHTTP(?:Error|Status|Response|/\d\.\d)\b|\bstatus_code\b",
    "fixture": r"\bfixture\b|error at setup|error at teardown",
    "mock": r"\b(?:MagicMock|AsyncMock|mock)\b|expected call not found",
    "numeric_difference": r"not almost equal|tolerance|approx\(",
}
ACTIONS = {
    "assertion": "Inspect both operands and their types at the failing assertion.",
    "key_error": "Compare the actual keys and nesting with the data the test expects.",
    "type_error": "Check the argument count and runtime types at the failing call.",
    "value_error": "Compare the input format and range with the called function's contract.",
    "attribute_error": "Check the actual object type and where that instance was created.",
    "index_error": "Compare the requested index to the collection length at that point.",
    "unexpected_exception": "Compare the expected exception with the first exception in the traceback.",
    "ordering": "Inspect the first position where the sequences differ and how they were sorted.",
    "length_mismatch": "Compare counts before and after filtering or grouping.",
    "empty_or_null": "Trace where the missing value should have been initialized or returned.",
    "json_decode": "Inspect the data format and whether the JSON input was empty or truncated.",
    "http": "Compare the response status and content type with the service contract.",
    "fixture": "Check setup data and cleanup by running the failing test in isolation.",
    "mock": "Compare the recorded call arguments and count with the mock expectations.",
    "numeric_difference": "Check units, rounding and the comparison tolerance.",
}


def signals(output):
    return [label for label, pattern in SIGNALS.items() if re.search(pattern, output[-4096:], re.I)]


def validate(model, port):
    if not isinstance(model, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,95}", model):
        raise ValueError("use a local model alias, not a URL or file path")
    if "cloud" in model.lower():
        raise ValueError("use a locally hosted model")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("model port must be between 1 and 65535")


@dataclass(frozen=True)
class Evidence:
    runner: str
    labels: tuple[str, ...]
    live: bool
    edited: bool

    def facts(self):
        if (
            self.runner not in ("pytest", "unittest")
            or not self.labels
            or not set(self.labels) <= SIGNALS.keys()
            or type(self.live) is not bool
            or type(self.edited) is not bool
        ):
            raise ValueError("unexpected failure evidence")
        return {
            "runner": self.runner,
            "signals": sorted(set(self.labels)),
            "live_service": self.live,
            "inputs_changed": self.edited,
        }


def payload(model, evidence, *, reverse=False):
    facts = evidence.facts()
    prompt = (
        "Select the most informative signal to investigate first in a failed Python test. "
        "Prefer a specific symptom over a generic exception. "
        "Select exactly one label from signals. Reply with JSON containing only focus."
    )
    schema = {
        "type": "object",
        "properties": {"focus": {"type": "string", "enum": facts["signals"]}},
        "required": ["focus"],
        "additionalProperties": False,
    }
    if reverse:
        # Keep the response grammar fixed to isolate ordering in the prompt.
        facts["signals"] = facts["signals"][::-1]
    return {
        "model": model,
        "temperature": 0,
        "max_tokens": 32,
        "stream": False,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(facts, sort_keys=True)},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "inspection", "strict": True, "schema": schema},
        },
    }


def decode(raw, allowed):
    if len(raw) > MAX_REPLY:
        raise ValueError("oversize model response")
    data = json.loads(raw)
    choice = data["choices"][0]
    if choice.get("finish_reason") != "stop":
        raise ValueError("incomplete response")
    message = choice["message"]
    if message.get("tool_calls") or message.get("function_call"):
        raise ValueError("unexpected tool request")
    content = json.loads(message["content"])
    if (
        not isinstance(content, dict)
        or set(content) != {"focus"}
        or content["focus"] not in allowed
    ):
        raise ValueError("unexpected response")
    focus = content["focus"]
    result = dict(focus=focus, next_check=ACTIONS[focus])
    usage = data.get("usage")
    if isinstance(usage, dict):
        for key in ("prompt_tokens", "completion_tokens"):
            if type(usage.get(key)) is int and 0 <= usage[key] <= 1_000_000:
                result[key] = usage[key]
    return result


def suggest(model, port, evidence, *, reverse=False):
    validate(model, port)
    body = json.dumps(payload(model, evidence, reverse=reverse)).encode()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=TIMEOUT)
    try:
        conn.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
        with conn.getresponse() as response:
            if response.status != 200:
                return {"error": "http_error"}
            return decode(response.read(MAX_REPLY + 1), evidence.labels)
    except (OSError, http.client.HTTPException):
        return {"error": "unavailable"}
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, RecursionError):
        return {"error": "invalid_response"}
    finally:
        conn.close()
