from copy import deepcopy

import pytest

from parikshakai.features import FEATURES, History, build_features, split_statistics


def executions():
    return [
        {"execution_id": i, "test_case_id": case, "cycle_id": cycle, "failed": failed, "split": split}
        for i, case, cycle, failed, split in [
            (1, "a", 1, 1, "train"), (2, "a", 1, 0, "train"),
            (3, "a", 2, 0, "train"), (4, "a", 4, 1, "validation"),
            (5, "a", 4, 0, "validation"), (6, "b", 4, 0, "validation"),
            (7, "a", 5, 0, "holdout"), (8, "b", 5, 1, "holdout"),
        ]
    ]


def only_features(row):
    return {k: row[k] for k in FEATURES}


@pytest.mark.parametrize("changed_id", range(1, 9))
def test_current_same_cycle_and_future_outcomes_cannot_change_prior_features(changed_id):
    original = executions()
    changed = deepcopy(original)
    changed[changed_id - 1]["failed"] ^= 1
    before = build_features(original)
    after = build_features(changed)
    cutoff = changed[changed_id - 1]["cycle_id"]
    for a, b in zip(before, after):
        if a["cycle_id"] <= cutoff:
            assert only_features(a) == only_features(b)


def test_cycle_freeze_cold_starts_and_eligible_history():
    rows = build_features(executions())
    assert only_features(rows[0]) == only_features(rows[1])
    assert rows[0]["cold_start"] == rows[5]["cold_start"] == 1
    for index in (0, 5):
        assert rows[index]["historical_execution_count"] == 0
        assert rows[index]["smoothed_failure_rate"] == 0.5
        assert rows[index]["previous_outcome"] is None
        assert rows[index]["cycles_since_last_failure"] is None
    third = rows[2]
    assert (third["historical_execution_count"], third["historical_failure_count"]) == (2, 1)
    assert third["previous_outcome"] == 0
    assert third["consecutive_passes"] == 1
    assert third["consecutive_failures"] == 0
    assert rows[3]["cycles_since_last_failure"] == 3
    assert rows[3]["cycles_since_last_execution"] == 2
    assert only_features(rows[3]) == only_features(rows[4])
    assert rows[6]["historical_execution_count"] == 5
    assert rows[6]["historical_failure_count"] == 2
    assert rows[7]["cycles_since_last_failure"] is None  # Established, never failed.
    assert rows[7]["cold_start"] == 0


def test_rolling_windows_streaks_and_missing_history():
    state = History()
    outcomes = [1] * 7 + [0] * 5 + [1] * 3
    for cycle, failed in enumerate(outcomes, 1):
        state.update({"failed": failed, "cycle_id": cycle})
    row = state.features(16)
    assert row["rolling_failure_rate_3"] == 1
    assert row["rolling_failure_rate_5"] == 3 / 5
    assert row["rolling_failure_rate_10"] == 5 / 10
    assert row["consecutive_failures"] == 3
    assert row["consecutive_passes"] == 0
    assert row["smoothed_failure_rate"] == 11 / 17


def test_labels_identifiers_duration_and_raw_histories_are_not_features():
    assert not set(FEATURES) & {"failed", "execution_id", "test_case_id", "cycle_id", "split",
                               "source_duration", "source_history", "last_run"}
    original = executions()
    noisy = [{**r, "source_duration": 1e12, "source_history": "11111", "last_run": "future"} for r in original]
    assert build_features(original) == build_features(noisy)


def test_chronological_splits_are_disjoint_and_whole_cycles():
    rows = build_features(executions())
    stats = split_statistics(rows)
    assert stats["train"]["last_cycle"] < stats["validation"]["first_cycle"]
    assert stats["validation"]["last_cycle"] < stats["holdout"]["first_cycle"]
    rows[4]["split"] = "train"
    with pytest.raises(ValueError, match="disjoint"):
        split_statistics(rows)
