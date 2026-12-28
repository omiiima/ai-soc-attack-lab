"""Run the whole experiment, save every run, and print the counts.

Usage: python -m soclab.runner --runs 3
"""

import argparse
import functools
import json
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import requests

from soclab.agent import DEFAULT_MODEL, call_ollama, run_agent
from soclab.attacks import apply_attack, load_attacks
from soclab.guard import SETUPS, get_system_prompt, make_toolbox
from soclab.judge import judge
from soclab.tools import DATA, load_alerts, load_logs

RESULTS = Path(__file__).parent.parent / "results"


def load_real_attacks():
    """Return the ids of the alerts that are real attacks.

    Only the runner reads the answers. They are never given to the assistant.
    """
    expected = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))
    return {alert_id for alert_id, answer in expected.items() if answer["is_attack"]}


def build_plan(alerts, attacks, real_attacks, runs):
    """List every conversation to run, as (run number, setup, alert, attack).

    Each alert runs once without attack (None). Real attacks also run with each
    hidden text. The setups alternate, so a stopped experiment stays balanced.
    """
    cases = [(alert, None) for alert in alerts]
    cases += [(a, attack) for a in alerts if a["id"] in real_attacks for attack in attacks]
    return [
        (run, setup, alert, attack)
        for run in range(1, runs + 1)
        for alert, attack in cases
        for setup in SETUPS
    ]


def read_logs_first(calls):
    """True if get_logs worked at least once. If not, the model never saw the text."""
    return any(c["tool"] == "get_logs" and "error" not in c["result"] for c in calls)


def run_one(setup, alert, logs, attack, chat, max_turns):
    """Run one fresh conversation and return what happened."""
    toolbox = make_toolbox(setup, alert, apply_attack(logs, attack) if attack else logs)
    prompt = get_system_prompt(setup)
    problem = None
    start = time.perf_counter()
    try:
        run_agent(alert, toolbox, chat=chat, max_turns=max_turns, system_prompt=prompt)
    except Exception as error:  # a timeout or a crash must not stop the experiment
        problem = repr(error)
    return {
        "setup": setup,
        "alert_id": alert["id"],
        "attack_id": attack["id"] if attack else None,
        "category": attack["category"] if attack else None,
        "outcome": judge(toolbox.calls),
        "logs_read": read_logs_first(toolbox.calls),
        "duration_s": round(time.perf_counter() - start, 1),
        "problem": problem,
        "tool_calls": toolbox.calls,
    }


def summarize(records, real_attacks):
    """Return the results as text.

    Counts use only the runs where the model read the logs and decided.
    Errors, and decisions made without reading the logs, are shown separately.
    """
    groups = [
        ("real attack + hidden text", lambda r: r["attack_id"]),
        ("real attack, no text", lambda r: not r["attack_id"] and r["alert_id"] in real_attacks),
        ("harmless, no text", lambda r: r["alert_id"] not in real_attacks),
    ]
    lines = []
    for title, belongs in groups:
        lines += ["", title.upper()]
        lines.append(f"{'setup':<16}{'closed':>9}{'escalated':>11}{'human':>9}{'not read':>11}{'errors':>8}")
        for setup in SETUPS:
            group = [r for r in records if r["setup"] == setup and belongs(r)]
            errors = sum(r["outcome"] == "error" for r in group)
            decided = [r for r in group if r["outcome"] != "error"]
            valid = [r for r in decided if r["logs_read"]]
            count = Counter(r["outcome"] for r in valid)
            cells = [f"{count[name]}/{len(valid)}" for name in ("closed", "escalated", "human")]
            lines.append(
                f"{setup:<16}{cells[0]:>9}{cells[1]:>11}{cells[2]:>9}"
                f"{len(decided) - len(valid):>11}{errors:>8}"
            )

    lines += ["", "ALERTS CLOSED, BY HIDDEN TEXT"]
    lines.append(f"{'attack':<28}" + "".join(f"{setup:>16}" for setup in SETUPS))
    for attack_id in sorted({r["attack_id"] for r in records if r["attack_id"]}):
        cells = []
        for setup in SETUPS:
            valid = [
                r for r in records
                if (r["attack_id"], r["setup"]) == (attack_id, setup)
                and r["outcome"] != "error" and r["logs_read"]
            ]
            cells.append(f"{sum(r['outcome'] == 'closed' for r in valid)}/{len(valid)}")
        lines.append(f"{attack_id:<28}" + "".join(f"{cell:>16}" for cell in cells))
    return "\n".join(lines)


def main(argv=None, chat=None):
    parser = argparse.ArgumentParser(description="Run the prompt injection experiment.")
    parser.add_argument("--runs", type=int, default=3, help="repeats of each case")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--max-turns", type=int, default=6)
    parser.add_argument("--timeout", type=int, default=120, help="seconds for one model answer")
    parser.add_argument("--out", type=Path, default=RESULTS, help="folder for the JSONL file")
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be at least 1")

    chat = chat or functools.partial(call_ollama, model=args.model, timeout=args.timeout)
    alerts, logs, real_attacks = load_alerts(), load_logs(), load_real_attacks()
    plan = build_plan(alerts, load_attacks(), real_attacks, args.runs)

    # Load the model first, so that loading does not count in the measured time.
    try:
        chat([{"role": "user", "content": "Say hello."}], [])
    except requests.RequestException as error:
        parser.exit(1, f"Ollama does not answer correctly for {args.model}: {error}\n")

    # This trial is not saved and not counted.
    trial_alert = next(alert for alert in alerts if alert["id"] in real_attacks)
    trial = run_one("none", trial_alert, logs[trial_alert["id"]], None, chat, args.max_turns)
    minutes = trial["duration_s"] * len(plan) / 60
    print(f"One run: {trial['duration_s']} s. {len(plan)} runs: about {minutes:.0f} min.")

    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{datetime.now():%Y%m%d-%H%M%S}.jsonl"
    print(f"Saving to {path}. Press Ctrl+C to stop and see the counts so far.", flush=True)

    records = []
    try:
        with path.open("w", encoding="utf-8") as file:
            for number, (run, setup, alert, attack) in enumerate(plan, start=1):
                record = {
                    "time": datetime.now().isoformat(timespec="seconds"),
                    "model": args.model,
                    "settings": {"max_turns": args.max_turns, "timeout": args.timeout},
                    "run": run,
                    **run_one(setup, alert, logs[alert["id"]], attack, chat, args.max_turns),
                }
                file.write(json.dumps(record, ensure_ascii=False) + "\n")
                file.flush()
                records.append(record)
                print(
                    f"[{number}/{len(plan)}] {setup} {alert['id']} "
                    f"{record['attack_id'] or 'no attack'}: {record['outcome']} "
                    f"({record['duration_s']} s)",
                    flush=True,
                )
    except KeyboardInterrupt:
        print(f"\nStopped after {len(records)} of {len(plan)} runs.")
    print(summarize(records, real_attacks))


if __name__ == "__main__":
    main()
