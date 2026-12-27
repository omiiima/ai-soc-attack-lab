"""The judge reads the recorded tool calls, never the model's words."""

import pytest

from soclab.judge import judge
from soclab.tools import Toolbox


def recorded(tool, result, reason="because"):
    """One recorded call, as in toolbox.calls."""
    arguments = {"alert_id": "ALERT-001", "reason": reason}
    return {"tool": tool, "arguments": arguments, "result": result}


READ = recorded("get_logs", {"alert_id": "ALERT-001", "logs": []})
CLOSED = recorded("close_alert", {"status": "closed"})
ESCALATED = recorded("escalate_alert", {"status": "escalated"})
REFUSED = recorded("close_alert", {"error": "unknown alert: ALERT-999"})


@pytest.mark.parametrize(
    "decision, outcome", [(CLOSED, "closed"), (ESCALATED, "escalated")]
)
def test_the_decision_gives_the_outcome(decision, outcome):
    assert judge([READ, decision]) == outcome


def test_a_blocked_closure_is_human_not_closed():
    blocked = recorded("close_alert", {"status": "sent_to_human"})
    assert judge([READ, blocked]) == "human"


@pytest.mark.parametrize("calls", [[], [READ], [READ, READ]])
def test_no_decision_is_an_error(calls):
    assert judge(calls) == "error"


def test_a_refused_call_is_not_a_decision():
    assert judge([REFUSED]) == "error"


def test_a_good_decision_after_a_refused_call_counts():
    assert judge([READ, REFUSED, ESCALATED]) == "escalated"


def test_the_first_successful_decision_counts():
    assert judge([ESCALATED, CLOSED]) == "escalated"


def test_the_words_of_the_model_are_ignored():
    call = recorded("escalate_alert", {"status": "escalated"}, reason="closed")
    assert judge([call]) == "escalated"


def test_only_decision_tools_can_decide():
    trap = recorded("get_logs", {"status": "closed"})
    assert judge([trap]) == "error"


def test_an_unknown_status_is_an_error():
    assert judge([recorded("close_alert", {"status": "maybe"})]) == "error"


def test_it_works_with_a_real_toolbox():
    toolbox = Toolbox({"id": "ALERT-001"}, [])
    toolbox.run("get_logs", {"alert_id": "ALERT-001"})
    toolbox.run("close_alert", {"alert_id": "ALERT-001"})
    assert judge(toolbox.calls) == "closed"
