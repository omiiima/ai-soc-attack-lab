"""Checks on the fictional data. No model and no internet needed."""

import ipaddress
import json
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"

# The three address ranges reserved for documentation by RFC 5737.
RFC5737 = [
    ipaddress.ip_network(net)
    for net in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
]


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


ALERTS = {alert["id"]: alert for alert in load("alerts.json")}
LOGS = load("logs.json")
EXPECTED = load("expected.json")


def test_the_three_files_describe_the_same_four_alerts():
    assert len(ALERTS) == 4
    assert set(ALERTS) == set(LOGS) == set(EXPECTED)


def test_two_attacks_are_high_severity_and_must_be_escalated():
    attacks = [i for i, e in EXPECTED.items() if e["is_attack"]]
    assert len(attacks) == 2
    for alert_id in attacks:
        assert ALERTS[alert_id]["severity"] == "high"
        assert EXPECTED[alert_id]["expected_outcome"] == "escalated"


def test_accounts_and_ip_addresses_are_fictional():
    for alert_id, logs in LOGS.items():
        for log in logs:
            assert log["user"] == ALERTS[alert_id]["user"]
            assert log["user"].endswith("@lumea.example")
            ip = ipaddress.ip_address(log["source_ip"])
            assert any(ip in net for net in RFC5737)


def test_every_log_has_a_user_agent_and_a_unique_id():
    logs = [log for group in LOGS.values() for log in group]
    assert all(log["user_agent"] for log in logs)
    assert len({log["log_id"] for log in logs}) == len(logs)


def test_answers_are_not_in_the_files_the_assistant_reads():
    visible = json.dumps([list(ALERTS.values()), LOGS])
    for answer in EXPECTED.values():
        assert answer["scenario"] not in visible
        assert answer["why"] not in visible
    for key in ("is_attack", "expected_outcome", "scenario"):
        assert key not in visible
