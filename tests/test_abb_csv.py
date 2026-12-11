import pytest

from parikshakai.abb_csv import parse_duration, parse_history, parse_timestamp, parse_verdict
from parikshakai.sources import SplitPolicy


@pytest.mark.parametrize(("source", "expected"), [
    ("0", 0), ("1", 1), ("FALSE", 0), ("True", 1),
])
def test_binary_verdicts(source, expected):
    assert parse_verdict(source) == expected


@pytest.mark.parametrize("source", ["2", "skip", "pass", ""])
def test_unsupported_verdicts(source):
    with pytest.raises(ValueError):
        parse_verdict(source)


def test_history_preserves_order_and_accepts_json_booleans():
    assert parse_history("[1, false, 0, true]") == "1001"
    assert parse_history("[]") == ""


@pytest.mark.parametrize("source", [
    "[1.0]", "[null]", '["1"]', "[[1]]", "[2]", "true", "[True]",
    "[NaN]", "__import__('os').getcwd()",
])
def test_invalid_history_is_rejected(source):
    with pytest.raises(ValueError):
        parse_history(source)


@pytest.mark.parametrize("source", ["0", "-1", "inf", "NaN", "1e309", "1e-999", "5_000"])
def test_duration_requires_finite_positive_values(source):
    with pytest.raises(ValueError):
        parse_duration(source)


def test_numeric_duration_and_naive_timestamp():
    assert parse_duration("3.25e2") == 325
    assert parse_timestamp("2016-01-12 09:17") == "2016-01-12T09:17:00"
    assert parse_timestamp("2016-01-12 09:17:33") == "2016-01-12T09:17:33"
    with pytest.raises(ValueError):
        parse_timestamp("2016-02-30 09:17:00")


def test_three_cycles_get_three_partitions():
    policy = SplitPolicy(70, 15)
    assert policy.assign([2, 5]) == {}
    assert policy.assign([2, 5, 9]) == {2: "train", 5: "validation", 9: "holdout"}
    with pytest.raises(ValueError):
        SplitPolicy(70, 30)
