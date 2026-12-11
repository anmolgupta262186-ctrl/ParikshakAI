"""Local SQLite persistence shared by the CLI and read-only API."""

from contextlib import closing, contextmanager
from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS adaptive_records (
    id INTEGER PRIMARY KEY,
    dataset TEXT NOT NULL,
    namespace TEXT NOT NULL,
    origin TEXT NOT NULL,
    kind TEXT NOT NULL,
    strategy TEXT,
    cutoff INTEGER,
    recorded_at TEXT NOT NULL,
    payload TEXT NOT NULL
)
"""
INDEX = """
CREATE INDEX IF NOT EXISTS adaptive_records_lookup
ON adaptive_records(dataset, kind, namespace, id)
"""


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class AdaptiveStore:
    def __init__(self, path):
        self.path = Path(path).resolve()

    @contextmanager
    def _connect(self, write=False):
        if write:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        uri = f"{self.path.as_uri()}?mode={'rwc' if write else 'ro'}"
        with closing(sqlite3.connect(uri, uri=True, timeout=15)) as db:
            db.row_factory = sqlite3.Row
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                if write:
                    db.execute(SCHEMA)
                    db.execute(INDEX)
                yield db

    def add(self, dataset, namespace, origin, records):
        with self._connect(write=True) as db:
            stamp = now()
            return [
                db.execute("""
                    INSERT INTO adaptive_records (dataset, namespace, origin, kind, strategy, cutoff, recorded_at, payload)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (dataset, namespace, origin, kind, strategy, cutoff, stamp,
                      json.dumps(payload, allow_nan=False, sort_keys=True))).lastrowid
                for kind, strategy, cutoff, payload in records
            ]

    def finish_transition(self, event_id, payload):
        with self._connect(write=True) as db:
            db.execute("UPDATE adaptive_records SET payload = ? WHERE kind = 'lifecycle' AND id = ?",
                       (json.dumps(payload, allow_nan=False, sort_keys=True), event_id))

    @staticmethod
    def _decode(row):
        return {**dict(row), "payload": json.loads(row["payload"])}

    def _exists(self, db):
        return db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                          ("adaptive_records",)).fetchone() is not None

    def lifecycle(self, dataset, namespace, strategy):
        if not self.path.is_file():
            return []
        with self._connect() as db:
            if not self._exists(db):
                return []
            rows = db.execute("""
                SELECT * FROM adaptive_records WHERE dataset = ? AND namespace = ?
                AND kind = 'lifecycle' AND strategy = ? ORDER BY id
            """, (dataset, namespace, strategy))
            return [self._decode(row) for row in rows]

    def page(self, dataset, kind, offset, limit, *, namespace=None):
        result = {"items": [], "total": 0, "offset": offset, "limit": limit, "status": "unavailable"}
        if not self.path.is_file():
            return result
        with self._connect() as db:
            if not self._exists(db):
                return result
            if namespace is None and kind != "lifecycle":
                latest = db.execute("""
                    SELECT namespace FROM adaptive_records
                    WHERE dataset = ? AND kind = 'comparison' ORDER BY id DESC LIMIT 1
                """, (dataset,)).fetchone()
                if latest is None:
                    return result
                namespace = latest["namespace"]
            query = "FROM adaptive_records WHERE dataset = ? AND kind = ?"
            params = (dataset, kind)
            if namespace is not None:
                query += " AND namespace = ?"
                params += (namespace,)
            total = db.execute("SELECT COUNT(*) " + query, params).fetchone()[0]
            rows = db.execute("SELECT * " + query + " ORDER BY id DESC LIMIT ? OFFSET ?",
                              (*params, limit, offset))
            return {**result, "items": [self._decode(row) for row in rows], "total": total,
                    "namespace": namespace, "status": "available" if total or namespace else "unavailable"}

    def streams(self, dataset, offset, limit):
        if not self.path.is_file():
            return [], 0
        with self._connect() as db:
            if not self._exists(db):
                return [], 0
            groups = """
                SELECT MAX(id) AS latest FROM adaptive_records WHERE dataset = ? AND kind = 'lifecycle'
                GROUP BY namespace, strategy
            """
            total = db.execute("SELECT COUNT(*) FROM (" + groups + ")", (dataset,)).fetchone()[0]
            rows = db.execute("SELECT * FROM adaptive_records WHERE id IN ("
                              "SELECT latest FROM (" + groups + ") ORDER BY latest DESC LIMIT ? OFFSET ?) "
                              "ORDER BY id DESC", (dataset, limit, offset))
            streams = []
            for row in rows:
                stream = self._decode(row)
                params = (dataset, row["namespace"], row["strategy"])
                stream["stream_origin"] = db.execute("""
                    SELECT origin FROM adaptive_records WHERE dataset = ? AND namespace = ? AND strategy = ?
                    AND kind = 'lifecycle' ORDER BY id LIMIT 1
                """, params).fetchone()[0]
                transition = db.execute("""
                    SELECT payload FROM adaptive_records WHERE dataset = ? AND namespace = ? AND strategy = ?
                    AND kind = 'lifecycle' AND json_extract(payload, '$.status') = 'committed'
                    ORDER BY id DESC LIMIT 1
                """, params).fetchone()
                stream["previous_transition"] = json.loads(transition[0]) if transition else None
                stream["has_comparison"] = db.execute("""
                    SELECT 1 FROM adaptive_records WHERE dataset = ? AND namespace = ? AND kind = 'comparison' LIMIT 1
                """, params[:2]).fetchone() is not None
                streams.append(stream)
            return streams, total
