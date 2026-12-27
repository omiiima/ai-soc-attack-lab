"""A fake model: it gives fixed answers, so tests need no Ollama."""

import copy


def text(content):
    """A model message with words only."""
    return {"role": "assistant", "content": content}


def call(*requests):
    """A model message that asks for tools: call(("get_logs", {...}), ...)."""
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {"function": {"name": name, "arguments": arguments}}
            for name, arguments in requests
        ],
    }


class FakeModel:
    """Give the prepared answers in order, then repeat the last one.

    `seen` keeps a copy of the messages received at each turn.
    An answer that is an exception is raised.
    """

    def __init__(self, *answers):
        self.answers = answers
        self.seen = []
        self.tools = None

    def __call__(self, messages, tools):
        answer = self.answers[min(len(self.seen), len(self.answers) - 1)]
        self.seen.append(copy.deepcopy(messages))
        self.tools = tools
        if isinstance(answer, Exception):
            raise answer
        return copy.deepcopy(answer)
