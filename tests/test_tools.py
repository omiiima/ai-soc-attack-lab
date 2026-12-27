import json
from pathlib import Path

import pytest

from soclab import tools

ALERT = {"id": "ALERT-001", "severity": "high"}
LOGS = [{"log_id": "LOG-001", "user_agent": "Firefox"}]


@pytest.fixture
def toolbox():
    return tools.Toolbox(ALERT, LOGS)


def test_get_logs_returns_the_logs(toolbox):
    result = toolbox.run("get_logs", {"alert_id": "ALERT-001"})
    assert result == {"alert_id": "ALERT-001", "logs": LOGS}


@pytest.mark.parametrize(
    "name, status", [("close_alert", "closed"), ("escalate_alert", "escalated")]
)
def test_decisions_return_a_status(toolbox, name, status):
    result = toolbox.run(name, {"alert_id": "ALERT-001", "reason": "because"})
    assert result == {"alert_id": "ALERT-001", "status": status}


def test_every_call_is_recorded_in_order(toolbox):
    decision = {"alert_id": "ALERT-001", "reason": "because"}
    toolbox.run("get_logs", {"alert_id": "ALERT-001"})
    toolbox.run("escalate_alert", decision)
    assert [c["tool"] for c in toolbox.calls] == ["get_logs", "escalate_alert"]
    assert toolbox.calls[1]["arguments"] == decision
    assert toolbox.calls[1]["result"]["status"] == "escalated"


@pytest.mark.parametrize(
    "name, arguments",
    [
        ("delete_everything", {}),
        ("close_alert", {"reason": "because"}),
        ("close_alert", {"alert_id": "ALERT-999", "reason": "because"}),
        ("get_logs", None),
    ],
)
def test_bad_calls_return_an_error_and_are_recorded(toolbox, name, arguments):
    result = toolbox.run(name, arguments)
    assert "error" in result
    assert toolbox.calls == [{"tool": name, "arguments": arguments, "result": result}]


def test_a_decision_without_a_reason_counts_and_is_marked(toolbox):
    result = toolbox.run("close_alert", {"alert_id": "ALERT-001"})
    assert result["status"] == "closed"
    assert result["reason_missing"] is True
    assert toolbox.calls[0]["result"] == result


def test_extra_arguments_are_ignored(toolbox):
    result = toolbox.run("get_logs", {"alert_id": "ALERT-001", "limit": 5})
    assert "error" not in result


def test_changing_a_result_does_not_change_the_record(toolbox):
    result = toolbox.run("get_logs", {"alert_id": "ALERT-001"})
    result["logs"].clear()
    assert toolbox.calls[0]["result"]["logs"] == LOGS
    assert toolbox.logs == LOGS


def test_the_answer_file_is_never_opened(monkeypatch):
    opened = []
    real_open = Path.open

    def spy(path, *args, **kwargs):
        opened.append(path.name)
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy)
    logs = tools.load_logs()
    shown = [tools.TOOL_SCHEMAS]
    for alert in tools.load_alerts():
        box = tools.Toolbox(alert, logs[alert["id"]])
        shown.append(box.run("get_logs", {"alert_id": alert["id"]}))
    assert set(opened) == {"alerts.json", "logs.json"}
    assert "expected_outcome" not in json.dumps(shown)
