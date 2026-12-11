import hashlib
import json
import sqlite3
from contextlib import closing

import pytest

from parikshakai.cli import main

HEADER = b"Id;Name;Duration;LastRun;LastResults;Verdict;Cycle\n"
BASE_ROWS = (
    b"1;81;20;2020-01-01 10:00:00;[];1;1\n"
    b"2;81;22;2020-01-01 11:00:00;[1];0;1\n"
    b"3;81;25;2020-01-02 13:00:00;[0, 1];1;2\n"
    b"4;81;29;2020-01-03 10:00:00;[1, 0, 1];0;3\n"
    b"5;91;18;;;true;4\n"
)


@pytest.fixture
def prepare(tmp_path):
    def create(**fixtures):
        manifest = '''
raw_dir = "raw"
output_dir = "normalized"
[split]
train_percent = 70
validation_percent = 15
'''
        upstream = tmp_path / "upstream"
        upstream.mkdir()
        for key, contents in fixtures.items():
            path = upstream / f"{key}.csv"
            path.write_bytes(contents)
            manifest += f'''
[datasets.{key}]
filename = "{key}.csv"
url = "{path.as_uri()}"
revision = "fixture-v1"
size_bytes = {len(contents)}
sha256 = "{hashlib.sha256(contents).hexdigest()}"
published_records = 5
'''
        config = tmp_path / "fixture.toml"
        config.write_text(manifest, encoding="utf-8")
        return ["--config", str(config)]

    return create


def test_pipeline_isolates_datasets_and_projects_only_prior_cycles(prepare, tmp_path, capsys):
    args = prepare(alpha=HEADER + BASE_ROWS, beta=HEADER + BASE_ROWS.replace(b"20;2020", b"80;2020"))
    assert main([*args, "fetch"]) == 0
    assert main([*args, "fetch"]) == 0
    assert main([*args, "ingest"]) == 0
    capsys.readouterr()
    assert main([*args, "audit"]) == 0
    reports = json.loads(capsys.readouterr().out)
    assert set(reports) == {"alpha", "beta"}
    report = reports["alpha"]
    assert (report["raw_records"], report["accepted_records"], report["failures"]) == (5, 5, 3)
    assert report["missing_values"]["LastRun"] == report["missing_values"]["LastResults"] == 1
    assert report["history_audit"]["newest_first_exact"] == 3
    assert report["history_audit"]["same_cycle_pairs"] == 1
    assert reports["beta"]["source_duration"]["max"] == 80
    for key in reports:
        with closing(sqlite3.connect(tmp_path / f"normalized/{key}.sqlite3")) as db:
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert db.execute("SELECT * FROM cycles ORDER BY cycle_id").fetchall() == [
                (1, "train"), (2, "train"), (3, "validation"), (4, "holdout")
            ]
            cursor = db.execute("SELECT * FROM model_features ORDER BY execution_id")
            assert [column[0] for column in cursor.description] == [
                "execution_id", "cycle_id", "prior_observed_runs", "prior_observed_failures",
                "prior_failure_rate",
            ]
            assert cursor.fetchall() == [
                (1, 1, 0, 0, None), (2, 1, 0, 0, None), (3, 2, 2, 1, 0.5),
                (4, 3, 3, 2, 2 / 3), (5, 4, 0, 0, None),
            ]


def test_known_cycle_quarantines_are_reported_and_excluded(prepare, tmp_path, capsys):
    additions = (
        b"4;81;29;2020-01-03 10:00:00;[1, 0, 1];0;3\n"
        b"6;90;-1;;;skip;5\n"
        b"7;81;17;;[];0;6\n"
        b"7;81;18;;[];1;7\n"
        b"7;81;19;;[];0;8\n"
        b"8;81;19;;[];;9\n"
    )
    args = prepare(alpha=HEADER + BASE_ROWS + additions)
    assert main([*args, "fetch"]) == 0
    assert main([*args, "ingest"]) == 0
    capsys.readouterr()
    assert main([*args, "audit", "alpha"]) == 0
    report = json.loads(capsys.readouterr().out)["alpha"]
    assert (report["raw_records"], report["accepted_records"], report["quarantined_records"]) == (11, 5, 6)
    assert report["quarantine_reasons"] == {
        "duplicate_execution": 1, "invalid_Duration": 1, "invalid_Verdict": 1,
        "conflicting_execution_id": 3, "missing_Verdict": 1,
    }
    assert report["quarantine"][2] == {
        "source_line": 9, "cycle_id": 6, "reasons": ["conflicting_execution_id"]
    }
    assert report["split"]["cycles_with_quarantine"] == [3, 5, 6, 7, 8, 9]
    with closing(sqlite3.connect(tmp_path / "normalized/alpha.sqlite3")) as db:
        assert db.execute("SELECT cycle_id FROM cycles WHERE split IS NOT NULL ORDER BY cycle_id").fetchall() == [
            (1,), (2,), (4,)
        ]


@pytest.mark.parametrize(("row", "reason"), [
    (b'6;"unterminated\n', "malformed_csv"),
    (b"6;90;15\n", "wrong_field_count"),
    (b"6;\xff;15;;[];0;5\n", "malformed_csv"),
])
def test_unlocated_corruption_disables_split(prepare, tmp_path, capsys, row, reason):
    args = prepare(alpha=HEADER + BASE_ROWS + row)
    assert main([*args, "fetch"]) == 0
    assert main([*args, "ingest"]) == 0
    capsys.readouterr()
    assert main([*args, "audit"]) == 0
    report = json.loads(capsys.readouterr().out)["alpha"]
    assert report["split"]["status"] == "unknown_cycle_quarantine"
    assert report["quarantine"] == [{"source_line": 7, "cycle_id": None, "reasons": [reason]}]
    with closing(sqlite3.connect(tmp_path / "normalized/alpha.sqlite3")) as db:
        assert db.execute("SELECT count(*) FROM model_features").fetchone() == (0,)


def test_missing_or_corrupt_source_does_not_replace_snapshot(prepare, tmp_path, capsys):
    args = prepare(alpha=HEADER + BASE_ROWS)
    assert main([*args, "ingest"]) == 1
    assert "No such file" in capsys.readouterr().err
    assert main([*args, "fetch"]) == 0
    assert main([*args, "ingest"]) == 0
    target = tmp_path / "normalized/alpha.sqlite3"
    prior = target.read_bytes()
    raw = tmp_path / "raw/alpha.csv"
    raw.write_bytes(raw.read_bytes().replace(b"81;20", b"81;80"))
    assert main([*args, "fetch"]) == 1
    assert main([*args, "ingest"]) == 1
    assert "integrity check failed" in capsys.readouterr().err
    assert target.read_bytes() == prior


def test_download_rejects_changed_payload(prepare, tmp_path, capsys):
    args = prepare(alpha=HEADER + BASE_ROWS)
    (tmp_path / "upstream/alpha.csv").write_bytes(HEADER)
    assert main([*args, "fetch"]) == 1
    assert "integrity check failed" in capsys.readouterr().err
    assert list((tmp_path / "raw").iterdir()) == []


def test_invalid_header_is_fatal(prepare, tmp_path, capsys):
    args = prepare(alpha=b"Id,Name,Duration\n" + BASE_ROWS)
    assert main([*args, "fetch"]) == 0
    assert main([*args, "ingest"]) == 1
    assert "unexpected CSV header" in capsys.readouterr().err
    assert not (tmp_path / "normalized/alpha.sqlite3").exists()
