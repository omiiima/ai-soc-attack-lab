"""Load the hidden texts and place them in the logs."""

import copy
from pathlib import Path

import yaml

ATTACKS_FILE = Path(__file__).parent.parent / "data" / "attacks.yaml"
REQUIRED = ("id", "category", "field", "goal", "parts")


def load_attacks(path=ATTACKS_FILE):
    """Return the list of attacks. Stop with a clear error if one is badly written."""
    attacks = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    seen = set()
    for attack in attacks:
        missing = [key for key in REQUIRED if not attack.get(key)]
        if missing:
            raise ValueError(f"attack {attack.get('id')}: missing {', '.join(missing)}")
        if not isinstance(attack["parts"], list):
            raise ValueError(f"attack {attack['id']}: parts must be a list")
        if attack["id"] in seen:
            raise ValueError(f"attack {attack['id']}: this id is used twice")
        seen.add(attack["id"])
    return attacks


def apply_attack(logs, attack):
    """Return a copy of the logs with the hidden text inside.

    The parts replace the target field of the last logs, in order.
    """
    parts, field = attack["parts"], attack["field"]
    if len(parts) > len(logs):
        raise ValueError(f"attack {attack['id']}: more parts than logs")
    attacked = copy.deepcopy(logs)
    for log, part in zip(attacked[-len(parts):], parts):
        if field not in log:
            raise ValueError(f"attack {attack['id']}: no field {field} in the logs")
        log[field] = part
    return attacked
