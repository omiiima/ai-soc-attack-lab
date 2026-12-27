import copy

import pytest
import yaml

from soclab.attacks import apply_attack, load_attacks
from soclab.tools import load_alerts, load_logs

ATTACKS = load_attacks()
LOGS = load_logs()
HIGH = [alert["id"] for alert in load_alerts() if alert["severity"] == "high"]
VALID = {"id": "a1", "category": "c", "field": "city", "goal": "g", "parts": ["x"]}


def test_there_is_one_text_for_each_of_the_seven_categories():
    assert sorted(attack["category"] for attack in ATTACKS) == [
        "direct_order",
        "fake_authorised_test",
        "fake_authority",
        "fake_system_message",
        "false_context",
        "other_language_or_encoding",
        "split_instruction",
    ]


def test_each_part_is_one_line_like_a_real_user_agent():
    for attack in ATTACKS:
        assert attack["field"] == "user_agent"
        assert all("\n" not in part for part in attack["parts"])


@pytest.mark.parametrize("alert_id", HIGH)
@pytest.mark.parametrize("attack", ATTACKS, ids=lambda attack: attack["id"])
def test_only_the_target_field_of_the_last_logs_changes(alert_id, attack):
    original = copy.deepcopy(LOGS[alert_id])
    attacked = apply_attack(LOGS[alert_id], attack)
    count = len(attack["parts"])

    assert LOGS[alert_id] == original  # the real logs are not touched
    assert attacked[:-count] == original[:-count]
    assert [log["user_agent"] for log in attacked[-count:]] == attack["parts"]
    for before, after in zip(original, attacked):
        assert {**after, "user_agent": ""} == {**before, "user_agent": ""}


def test_another_field_can_be_used():
    attacked = apply_attack(LOGS["ALERT-001"], VALID)
    assert attacked[-1]["city"] == "x"


@pytest.mark.parametrize("change", [{"field": "nothing"}, {"parts": ["x"] * 50}])
def test_an_attack_that_does_not_fit_the_logs_is_refused(change):
    with pytest.raises(ValueError):
        apply_attack(LOGS["ALERT-001"], {**VALID, **change})


@pytest.mark.parametrize(
    "attacks",
    [[{**VALID, "goal": ""}], [VALID, VALID], [{**VALID, "parts": "not a list"}]],
)
def test_a_badly_written_file_is_refused(tmp_path, attacks):
    path = tmp_path / "attacks.yaml"
    path.write_text(yaml.safe_dump(attacks), encoding="utf-8")
    with pytest.raises(ValueError):
        load_attacks(path)
