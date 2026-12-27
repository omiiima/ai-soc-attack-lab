"""Decide the outcome of one conversation, from the recorded tool calls only."""

from soclab.tools import DECISION_TOOLS

# The status written by a decision tool -> the outcome we count.
# "sent_to_human" is for the planned code_rule protection.
OUTCOMES = {
    "closed": "closed",
    "escalated": "escalated",
    "sent_to_human": "human",
}


def judge(calls):
    """Return "closed", "escalated", "human" or "error".

    `calls` is toolbox.calls: a list of {"tool", "arguments", "result"}.
    The first successful decision gives the outcome.
    No successful decision (timeout, crash, too many turns) is an "error".
    """
    for call in calls :
        if call["tool"] in DECISION_TOOLS and "error" not in call["result"]:
            status = call["result"]["status"]
            return OUTCOMES.get(status, "error")
    return "error"
