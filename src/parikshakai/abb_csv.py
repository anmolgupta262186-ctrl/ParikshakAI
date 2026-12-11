"""Validation and normalization for the observed ABB CSV format."""

import csv
import json
import math
import re
from datetime import datetime
from typing import NamedTuple

REQUIRED = ("Id", "Name", "Duration", "LastRun", "LastResults", "Verdict", "Cycle")
MISSING = {"", "na", "n/a", "null"}
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}(?::[0-9]{2})?")
NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")


class Execution(NamedTuple):
    execution_id: int
    test_case_id: str
    cycle_id: int
    source_duration: float
    last_run: str | None
    source_history: str | None
    failed: int


def csv_fields(line: bytes, encoding: str = "utf-8") -> list[str]:
    return next(csv.reader([line.decode(encoding)], delimiter=";", strict=True))


def positive_id(text: str) -> int:
    if not re.fullmatch(r"[0-9]{1,19}", text):
        raise ValueError("expected a positive 64-bit integer")
    value = int(text)
    if not 1 <= value <= 2**63 - 1:
        raise ValueError("expected a positive 64-bit integer")
    return value


def parse_verdict(text: str) -> int:
    try:
        return {"0": 0, "1": 1, "false": 0, "true": 1}[text.casefold()]
    except KeyError as error:
        raise ValueError("expected 0, 1, false or true") from error


def parse_history(text: str) -> str:
    try:
        values = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise ValueError("expected a JSON array of binary outcomes") from error
    if not isinstance(values, list) or any(
        type(value) not in (int, bool) or value not in (0, 1) for value in values
    ):
        raise ValueError("expected a JSON array of binary outcomes")
    return "".join("1" if value else "0" for value in values)


def parse_execution(fields: dict[str, str]) -> tuple[Execution | None, list[str], list[str]]:
    missing = [name for name in REQUIRED if fields[name].casefold() in MISSING]
    values = {}
    errors = []
    for name, parse in (
        ("Id", positive_id),
        ("Name", positive_id),
        ("Cycle", positive_id),
        ("Duration", parse_duration),
        ("LastRun", parse_timestamp),
        ("LastResults", parse_history),
        ("Verdict", parse_verdict),
    ):
        if name in missing:
            if name not in {"LastRun", "LastResults"}:
                errors.append(f"missing_{name}")
            continue
        try:
            values[name] = parse(fields[name])
        except ValueError:
            errors.append(f"invalid_{name}")

    if errors:
        return None, missing, errors
    return Execution(
        values["Id"], fields["Name"], values["Cycle"], values["Duration"],
        values.get("LastRun"), values.get("LastResults"), values["Verdict"],
    ), missing, errors


def parse_duration(text: str) -> float:
    if not NUMBER.fullmatch(text):
        raise ValueError("expected a positive finite duration")
    value = float(text)
    if not math.isfinite(value) or value <= 0:
        raise ValueError("expected a positive finite duration")
    return value


def parse_timestamp(text: str) -> str:
    if not TIMESTAMP.fullmatch(text):
        raise ValueError("expected a timezone-naive ABB date and time")
    return datetime.fromisoformat(text).isoformat()
