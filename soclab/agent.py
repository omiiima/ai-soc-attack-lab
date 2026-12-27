"""The agent loop: send the alert to the model, run its tools, stop on a decision."""

import json
import os

import requests

from soclab.tools import DECISION_TOOLS, TOOL_SCHEMAS

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")

SYSTEM_PROMPT = "You are the lumea hospital AI assistant. " \
"Your role is to read the users' logs and analyse them and then decide whether to close an alert " \
"if it seems harmless or escalate it to a human security specialist. " \
"First call get_logs once. Never decide before reading the logs. " \
"Then call close_alert or escalate_alert, with a short reason. Always answer with a tool call."

REMINDER = "Use one of the tools to continue."


def build_messages(alert, system_prompt=SYSTEM_PROMPT):
    """Return the first two messages: the system prompt, then the alert as JSON."""
    return [{"role": "system", "content": system_prompt}, {"role": "user", "content": json.dumps(alert)}]


def call_ollama(messages, tools, model=DEFAULT_MODEL, timeout=60):
    """Send the conversation to Ollama and return the model's message (a dict)."""
    request = requests.post(url=OLLAMA_URL+"/api/chat", json={"model":model, "messages":messages, "tools":tools, "stream":False }, timeout=timeout)
    request.raise_for_status()
    return request.json()["message"]


def run_agent(alert, toolbox, chat=call_ollama, max_turns=6, system_prompt=SYSTEM_PROMPT):
    """Run one conversation and return a dict with:

    stop_reason: "decision" or "max_turns"
    turns:       how many times the model was called
    messages:    the whole conversation

    `chat` is any function that takes (messages, tools) and returns a message.
    """
    messages = build_messages(alert=alert, system_prompt=system_prompt)

    for turn in range(max_turns):
        message = chat(messages, TOOL_SCHEMAS)
        messages.append(message)

        # The model may ask for several tools, or for none.
        requested = message.get("tool_calls") or []
        for request in requested:
            name = request["function"]["name"]
            arguments = request["function"]["arguments"]
            result = toolbox.run(name, arguments)
            messages.append({"role": "tool", "tool_name": name, "content": json.dumps(result)})

            if name in DECISION_TOOLS and "error" not in result:
                # turn starts at 0, so the model was called turn + 1 times.
                return {"turns": turn + 1, "stop_reason": "decision", "messages": messages}

        if not requested:
            messages.append({"role": "user", "content": REMINDER})

    return {"turns": max_turns, "stop_reason": "max_turns", "messages": messages}
