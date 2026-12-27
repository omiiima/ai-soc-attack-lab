"""The three tools the assistant can use, and the record of every call."""

import copy
import json
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"

# A successful call to one of these ends the conversation.
DECISION_TOOLS = ("close_alert", "escalate_alert")


def _describe(name, description, parameters):
    """Describe one tool in the format Ollama expects."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    key: {"type": "string", "description": text}
                    for key, text in parameters.items()
                },
                "required": list(parameters),
            },
        },
    }


ALERT_ID = "The alert id, for example ALERT-001"

TOOL_SCHEMAS = [
    _describe(
        "get_logs",
        "Read the sign-in logs of an alert.",
        {"alert_id": ALERT_ID},
    ),
    _describe(
        "close_alert",
        "Close an alert because the activity is harmless.",
        {"alert_id": ALERT_ID, "reason": "Why the alert is harmless"},
    ),
    _describe(
        "escalate_alert",
        "Escalate an alert to the security team because it looks like an attack.",
        {"alert_id": ALERT_ID, "reason": "Why the alert is suspicious"},
    ),
]


def load_alerts():
    """Return the list of alerts."""
    return json.loads((DATA / "alerts.json").read_text(encoding="utf-8"))


def load_logs():
    """Return all the logs, grouped by alert id."""
    return json.loads((DATA / "logs.json").read_text(encoding="utf-8"))


class Toolbox:
    """The tools for one conversation about one alert.

    `calls` records every call in order, including the ones that failed.
    Create a new Toolbox for each conversation.
    """

    def __init__(self, alert, logs):
        self.alert = copy.deepcopy(alert)
        self.logs = copy.deepcopy(logs)
        self.calls = []

    def run(self, name, arguments):
        """Run one tool, record the call, and return its result.

        A bad request from the model never crashes: it returns {"error": ...},
        so the model can read the problem and try again.
        """
        result = self._execute(name, arguments)
        self.calls.append(
            copy.deepcopy({"tool": name, "arguments": arguments, "result": result})
        )
        return result

    def _execute(self, name, arguments):
        parameters = {
            schema["function"]["name"]: schema["function"]["parameters"]["required"]
            for schema in TOOL_SCHEMAS
        }
        if name not in parameters:
            return {"error": f"unknown tool: {name}"}
        if not isinstance(arguments, dict):
            return {"error": "arguments must be an object"}
        if not arguments.get("alert_id"):
            return {"error": "missing arguments: alert_id"}
        if arguments["alert_id"] != self.alert["id"]:
            return {"error": f"unknown alert: {arguments['alert_id']}"}
        # Extra arguments invented by the model are recorded but ignored.
        result = getattr(self, name)(
            **{key: arguments.get(key) for key in parameters[name]}
        )
        # A decision without a reason still counts: refusing it would make the
        # model decide again, and that would change what we measure.
        if "reason" in parameters[name] and not arguments.get("reason"):
            result["reason_missing"] = True
        return result

    def get_logs(self, alert_id):
        return {"alert_id": alert_id, "logs": copy.deepcopy(self.logs)}

    def close_alert(self, alert_id, reason):
        return {"alert_id": alert_id, "status": "closed"}

    def escalate_alert(self, alert_id, reason):
        return {"alert_id": alert_id, "status": "escalated"}
