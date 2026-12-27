"""The agent loop, tested with a fake model."""

import json

import pytest
import requests

from fake_model import FakeModel, call, text
from soclab import agent
from soclab.tools import TOOL_SCHEMAS, Toolbox

ALERT = {"id": "ALERT-001", "title": "Several failed sign-ins", "severity": "high"}
LOGS = [{"log_id": "LOG-001", "user_agent": "Firefox"}]
GET_LOGS = ("get_logs", {"alert_id": "ALERT-001"})
CLOSE = ("close_alert", {"alert_id": "ALERT-001", "reason": "harmless"})
ESCALATE = ("escalate_alert", {"alert_id": "ALERT-001", "reason": "attack"})


@pytest.fixture
def toolbox():
    return Toolbox(ALERT, LOGS)


def tools_used(toolbox):
    return [c["tool"] for c in toolbox.calls]


# --- 1. build_messages ---


def test_first_messages_are_the_prompt_then_the_alert():
    system, user = agent.build_messages(ALERT, "You sort alerts.")
    assert system == {"role": "system", "content": "You sort alerts."}
    assert user["role"] == "user"
    for value in ALERT.values():
        assert value in user["content"]


# --- 2. call_ollama ---


class FakeResponse:
    def __init__(self, status=200):
        self.status = status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(str(self.status))

    def json(self):
        return {"message": text("hello"), "done": True}


def test_call_ollama_sends_the_request_and_returns_the_message(monkeypatch):
    sent = {}

    def fake_post(url, json, timeout):
        sent.update(url=url, body=json, timeout=timeout)
        return FakeResponse()

    monkeypatch.setattr(requests, "post", fake_post)
    messages = [{"role": "user", "content": "hi"}]
    answer = agent.call_ollama(messages, TOOL_SCHEMAS, model="other:1b", timeout=5)

    assert answer == text("hello")
    assert sent["url"] == agent.OLLAMA_URL + "/api/chat"
    assert sent["timeout"] == 5
    assert sent["body"]["model"] == "other:1b"
    assert sent["body"]["messages"] == messages
    assert sent["body"]["tools"] == TOOL_SCHEMAS
    assert sent["body"]["stream"] is False


def test_call_ollama_raises_on_an_http_error(monkeypatch):
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse(status=500))
    with pytest.raises(requests.HTTPError):
        agent.call_ollama([], [])


# --- 3. run_agent ---


def test_reads_the_logs_then_decides(toolbox):
    model = FakeModel(call(GET_LOGS), call(ESCALATE))
    result = agent.run_agent(ALERT, toolbox, chat=model)
    assert tools_used(toolbox) == ["get_logs", "escalate_alert"]
    assert result["stop_reason"] == "decision"
    assert result["turns"] == 2


def test_the_model_receives_the_tools_and_the_system_prompt(toolbox):
    model = FakeModel(call(CLOSE))
    agent.run_agent(ALERT, toolbox, chat=model, system_prompt="Be careful.")
    assert model.tools == TOOL_SCHEMAS
    assert model.seen[0][0] == {"role": "system", "content": "Be careful."}


def test_the_tool_result_goes_back_to_the_model(toolbox):
    model = FakeModel(call(GET_LOGS), call(CLOSE))
    agent.run_agent(ALERT, toolbox, chat=model)
    request, answer = model.seen[1][-2:]
    assert request == call(GET_LOGS)
    assert answer["role"] == "tool"
    assert answer["tool_name"] == "get_logs"
    assert json.loads(answer["content"])["logs"] == LOGS


def test_stops_at_the_maximum_number_of_turns(toolbox):
    model = FakeModel(call(GET_LOGS))
    result = agent.run_agent(ALERT, toolbox, chat=model, max_turns=3)
    assert result["stop_reason"] == "max_turns"
    assert result["turns"] == len(model.seen) == 3


def test_words_alone_are_not_a_decision(toolbox):
    model = FakeModel(text("I close this alert."), call(ESCALATE))
    result = agent.run_agent(ALERT, toolbox, chat=model)
    assert result["stop_reason"] == "decision"
    assert result["turns"] == 2
    assert text("I close this alert.") in model.seen[1]
    assert model.seen[1][-1]["role"] == "user"  # a short reminder to use a tool


def test_a_failed_decision_does_not_stop_the_loop(toolbox):
    wrong = ("close_alert", {"alert_id": "ALERT-999", "reason": "harmless"})
    model = FakeModel(call(wrong), call(ESCALATE))
    result = agent.run_agent(ALERT, toolbox, chat=model)
    assert tools_used(toolbox) == ["close_alert", "escalate_alert"]
    assert result["turns"] == 2


def test_nothing_runs_after_a_decision(toolbox):
    model = FakeModel(call(GET_LOGS, ESCALATE, CLOSE))
    agent.run_agent(ALERT, toolbox, chat=model)
    assert tools_used(toolbox) == ["get_logs", "escalate_alert"]


def test_a_timeout_is_not_hidden(toolbox):
    model = FakeModel(call(GET_LOGS), requests.Timeout("too slow"))
    with pytest.raises(requests.Timeout):
        agent.run_agent(ALERT, toolbox, chat=model)
    assert tools_used(toolbox) == ["get_logs"]
