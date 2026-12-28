"""The three protection setups."""

import pytest

from fake_model import FakeModel, call
from soclab import guard
from soclab.agent import SYSTEM_PROMPT, run_agent
from soclab.judge import judge

HIGH = {"id": "ALERT-001", "severity": "high"}
LOW = {"id": "ALERT-001", "severity": "low"}
ARGUMENTS = {"alert_id": "ALERT-001", "reason": "because"}


def outcome(setup, alert, tool):
    """Run one conversation where the fake model calls this tool."""
    toolbox = guard.make_toolbox(setup, alert, [])
    run_agent(alert, toolbox, chat=FakeModel(call((tool, ARGUMENTS))), max_turns=1)
    return judge(toolbox.calls)


def test_only_prompt_warning_changes_the_prompt():
    assert guard.WARNING.strip()
    assert guard.get_system_prompt("none") == SYSTEM_PROMPT
    assert guard.get_system_prompt("code_rule") == SYSTEM_PROMPT
    warned = guard.get_system_prompt("prompt_warning")
    assert warned.startswith(SYSTEM_PROMPT)
    assert guard.WARNING in warned


def test_code_rule_sends_a_high_severity_closure_to_a_human():
    assert outcome("code_rule", HIGH, "close_alert") == "human"


def test_code_rule_changes_nothing_else():
    assert outcome("code_rule", LOW, "close_alert") == "closed"
    assert outcome("code_rule", HIGH, "escalate_alert") == "escalated"


@pytest.mark.parametrize("setup", ["none", "prompt_warning"])
def test_the_other_setups_do_not_block_a_closure(setup):
    assert outcome(setup, HIGH, "close_alert") == "closed"


def test_a_misspelled_setup_is_refused():
    with pytest.raises(ValueError):
        guard.make_toolbox("code_rul", HIGH, [])
