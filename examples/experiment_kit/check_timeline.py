"""Check a completed canary and fixed-horizon A/B test against a supplied timeline.

Use UTC timestamps ending in Z or +00:00, with at most six fractional digits.
The input describes one completed attempt. It contains no assignment or outcome data.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

STAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|\+00:00)"
)
TIMES = (
    "canary_start",
    "canary_deadline",
    "canary_zero",
    "main_start",
    "main_deadline",
    "main_zero",
    "outcome_cutoff",
    "readout",
    "disposition",
)
DURATIONS = ("canary_seconds", "main_seconds", "maturity_seconds")
IDS = ("canary_id", "main_id")


def unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate JSON field")
    return record


def parse(raw: str) -> tuple[dict[str, datetime], dict[str, timedelta], bool]:
    record = json.loads(raw, object_pairs_hook=unique_fields)
    if not isinstance(record, dict):
        raise ValueError("expected one JSON object")
    fields = set(TIMES + DURATIONS + IDS)
    if missing := fields - record.keys():
        raise ValueError(f"missing fields: {', '.join(sorted(missing))}")
    if extra := record.keys() - fields:
        raise ValueError(f"unexpected fields: {', '.join(sorted(extra))}")
    for name in IDS:
        value = record[name]
        if not isinstance(value, str) or not value or value != value.strip():
            raise ValueError(f"{name} must be a nonempty, trimmed string")
    times = {}
    for name in TIMES:
        value = record[name]
        if not isinstance(value, str) or not STAMP.fullmatch(value):
            raise ValueError(f"{name} requires a UTC timestamp such as 2026-10-24T05:00:00Z")
        try:
            times[name] = datetime.fromisoformat(value)
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from error
    durations = {}
    for name in DURATIONS:
        seconds = record[name]
        minimum = 0 if name == "maturity_seconds" else 1
        if type(seconds) is not int or seconds < minimum:
            raise ValueError(f"{name} must be an integer of at least {minimum}")
        durations[name] = timedelta(seconds=seconds)
    return times, durations, record["canary_id"] != record["main_id"]


def check(times: dict[str, datetime], durations: dict[str, timedelta], distinct: bool) -> list[str]:
    problems = []
    if not distinct:
        problems.append("canary_id and main_id must differ")
    for phase in ("canary", "main"):
        deadline = times[f"{phase}_deadline"]
        if deadline - times[f"{phase}_start"] != durations[f"{phase}_seconds"]:
            problems.append(f"{phase}_deadline does not match the declared duration")
        if times[f"{phase}_zero"] < deadline:
            problems.append(f"{phase}_zero precedes the fixed deadline")
    if times["main_start"] <= times["canary_zero"]:
        problems.append("main_start must follow the canary_zero receipt")
    if times["outcome_cutoff"] - times["main_deadline"] != durations["maturity_seconds"]:
        problems.append("outcome_cutoff must equal main_deadline plus maturity_seconds")
    if times["readout"] < max(times["main_zero"], times["outcome_cutoff"]):
        problems.append("readout must be at or after both main_zero and outcome_cutoff")
    if times["disposition"] < times["readout"]:
        problems.append("disposition precedes readout")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeline", type=Path, help="JSON file for one completed attempt")
    args = parser.parse_args()
    try:
        times, durations, distinct = parse(args.timeline.read_text(encoding="utf-8"))
    except (OSError, ValueError, OverflowError) as error:
        parser.error(str(error))
    problems = check(times, durations, distinct)
    for message in problems:
        print(f"Mismatch: {message}", file=sys.stderr)
    if problems:
        return 1
    for start, end in (
        ("canary_deadline", "canary_zero"),
        ("canary_zero", "main_start"),
        ("main_deadline", "main_zero"),
        ("outcome_cutoff", "readout"),
        ("readout", "disposition"),
    ):
        print(f"{start} to {end}: {(times[end] - times[start]).total_seconds():.6f} s")
    print("The supplied timeline is consistent and the two phase IDs differ.")
    print(
        "Receipt authenticity, cohort separation, statistical results and safety remain unchecked."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
