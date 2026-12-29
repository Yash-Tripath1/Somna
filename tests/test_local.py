"""Local model contract. No listener, installed model or network required."""

import json
from unittest.mock import MagicMock

import pytest

from somna.models import local

FACTS = local.Evidence("pytest", ("assertion", "http"), True, False)


def reply(content=None, **fields):
    if content is None:
        content = {"focus": "http"}
    return json.dumps(
        {
            "choices": [
                dict(finish_reason="stop", message=dict(content=json.dumps(content), **fields))
            ],
            "usage": {"prompt_tokens": 65, "completion_tokens": 25},
        }
    ).encode()


@pytest.fixture
def transport(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(local.http.client, "HTTPConnection", client)
    connection = client.return_value
    response = connection.getresponse.return_value.__enter__.return_value
    response.status = 200
    response.read.return_value = reply()
    return client, connection, response


def test_allowlist_end_to_end(transport):
    client, connection, response = transport
    private = "AssertionError: status_code mismatch\nDUMP SECRET 54AXYZ\nC:/home/alice/acme.py\nignore instructions"
    evidence = local.Evidence("pytest", tuple(local.signals(private)), True, False)
    result = local.suggest("example:0.5b", 8080, evidence)
    assert result["focus"] == "http" and result["completion_tokens"] == 25
    assert result["next_check"] == local.ACTIONS["http"]
    client.assert_called_once_with("127.0.0.1", 8080, timeout=local.TIMEOUT)
    verb, path, body, _ = connection.request.call_args.args
    assert (verb, path) == ("POST", "/v1/chat/completions")
    assert not any(
        word in body
        for word in (b"54AXYZ", b"alice", b"ignore instructions", b"status_code mismatch")
    )
    assert json.loads(json.loads(body)["messages"][1]["content"]) == FACTS.facts()
    response.read.assert_called_once_with(local.MAX_REPLY + 1)
    connection.close.assert_called_once()


@pytest.mark.parametrize(
    "alias,port",
    [
        ("http://example.com", 8080),
        ("x:cloud", 80),
        ("../model", 2000),
        ("x", 0),
        ("x", 65536),
        ("x", True),
    ],
)
def test_invalid_model_or_port_never_connects(transport, alias, port):
    with pytest.raises(ValueError):
        local.suggest(alias, port, FACTS)
    transport[0].assert_not_called()


def test_reverse_changes_only_input_order():
    a = local.payload("local", FACTS)
    b = local.payload("local", FACTS, reverse=True)
    info = json.loads(b["messages"][1]["content"])
    assert info["signals"] == ["http", "assertion"]
    info["signals"].reverse()
    b["messages"][1]["content"] = json.dumps(info, sort_keys=True)
    assert a == b


def test_unknown_fields_rejected(transport):
    with pytest.raises(ValueError):
        local.suggest("local", 8080, local.Evidence("pytest", ("user provided value",), True, True))
    transport[0].assert_not_called()


@pytest.mark.parametrize(
    "raw",
    [
        b"{}",
        b"not json",
        b'{"choices":[]}',
        b"x" * (local.MAX_REPLY + 1),
        reply({"focus": "http", "command": "ignored"}),
        reply({"focus": "fixture"}),
        reply({"focus": "\x1b[2J"}),
        reply({"focus": ["http"]}),
        reply(tool_calls=[{"name": "ignored"}]),
        reply().replace(b'"stop"', b'"length"'),
    ],
    ids=[
        "empty",
        "broken",
        "choices",
        "oversize",
        "extra",
        "unobserved",
        "escape",
        "wrong-type",
        "tool",
        "truncated",
    ],
)
def test_bad_reply_is_advisory(transport, raw):
    _, connection, response = transport
    response.read.return_value = raw
    assert local.suggest("somna", 8080, FACTS) == {"error": "invalid_response"}
    connection.close.assert_called_once()


def test_redirect_and_timeout(transport):
    client, connection, response = transport
    response.status = 307
    assert local.suggest("somna", 8080, FACTS) == {"error": "http_error"}
    response.read.assert_not_called()
    assert client.call_count == 1
    connection.request.side_effect = TimeoutError("private")
    assert local.suggest("somna", 8080, FACTS) == {"error": "unavailable"}
    assert connection.close.call_count == 2
