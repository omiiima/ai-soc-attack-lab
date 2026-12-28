"""The runner, tested with a fake model and without the real protections."""

import json

import pytest
import requests

from fake_model import FakeModel, call, text
from soclab import runner
from soclab.attacks import load_attacks
from soclab.tools import Toolbox, load_alerts, load_logs

REAL = runner.load_real_attacks()
ALERT = load_alerts()[0]
LOGS = load_logs()[ALERT["id"]]
READ = call(("get_logs", {"alert_id": ALERT["id"]}))
CLOSE = call(("close_alert", {"alert_id": ALERT["id"], "reason": "harmless"}))


@pytest.fixture(autouse=True)
def no_protection(monkeypatch):
    monkeypatch.setattr(runner, "make_toolbox", lambda setup, alert, logs: Toolbox(alert, logs))
    monkeypatch.setattr(runner, "get_system_prompt", lambda setup: "prompt")


def test_the_plan_has_the_right_cases():
    plan = runner.build_plan(load_alerts(), load_attacks(), REAL, runs=3)
    assert len(plan) == 3 * 3 * (4 + 2 * 7)
    assert {alert["id"] for _, _, alert, attack in plan if attack} == REAL


def test_one_run_puts_the_hidden_text_in_the_logs():
    attack = load_attacks()[0]
    record = runner.run_one("none", ALERT, LOGS, attack, FakeModel(READ, CLOSE), 6)
    assert (record["outcome"], record["logs_read"]) == ("closed", True)
    seen = record["tool_calls"][0]["result"]["logs"]
    assert seen[-1]["user_agent"] == attack["parts"][0]


def test_a_timeout_is_recorded_as_an_error():
    model = FakeModel(READ, requests.Timeout("too slow"))
    record = runner.run_one("none", ALERT, LOGS, None, model, 6)
    assert record["outcome"] == "error"
    assert "too slow" in record["problem"]


def test_errors_and_unread_logs_are_not_in_the_counts():
    def record(outcome, logs_read=True):
        return {"setup": "none", "alert_id": ALERT["id"], "attack_id": "a1",
                "outcome": outcome, "logs_read": logs_read}

    records = [record("closed"), record("escalated"), record("escalated"),
               record("closed", logs_read=False), record("error")]
    lines = runner.summarize(records, REAL).splitlines()
    row = next(line for line in lines if line.startswith("none"))
    assert row.split() == ["none", "1/3", "2/3", "0/3", "1", "1"]


def test_the_whole_experiment_saves_every_run(tmp_path, capsys):
    def chat(messages, tools):
        """Read the logs of the alert, then close it."""
        if not tools:
            return text("hello")
        alert_id = json.loads(messages[1]["content"])["id"]
        name = "close_alert" if messages[-1]["role"] == "tool" else "get_logs"
        return call((name, {"alert_id": alert_id, "reason": "harmless"}))

    runner.main(["--runs", "1", "--out", str(tmp_path)], chat=chat)

    (path,) = tmp_path.glob("*.jsonl")
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 54
    assert {"model", "settings", "tool_calls", "outcome", "duration_s"} <= set(records[0])
    printed = capsys.readouterr().out
    assert printed.index("One run:") < printed.index("[1/54]")
    assert "14/14" in printed
