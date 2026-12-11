"""Application-owned schedule records in a separate SQLite database."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .errors import ApiError
from .schemas import ScheduleRequest, ScheduleResult


class ScheduleStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def transaction(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path, timeout=2)) as db:
                db.row_factory = sqlite3.Row
                with db:
                    db.execute("BEGIN")
                    db.execute("""
                        CREATE TABLE IF NOT EXISTS schedules (
                            id TEXT PRIMARY KEY,
                            created_at TEXT NOT NULL,
                            mode TEXT NOT NULL CHECK(mode IN ('historical', 'custom')),
                            dataset TEXT,
                            strategy TEXT,
                            request_json TEXT NOT NULL,
                            result_json TEXT NOT NULL
                        )
                    """)
                    db.execute("CREATE INDEX IF NOT EXISTS schedules_created ON schedules(created_at DESC, id)")
                    yield db
        except (OSError, sqlite3.Error):
            raise ApiError(503, "persistence_unavailable", "Local schedule storage is unavailable.") from None

    def save(self, request: ScheduleRequest, result: ScheduleResult):
        with self.transaction() as db:
            db.execute("""
                INSERT INTO schedules (id, created_at, mode, dataset, strategy, request_json, result_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (result.id, result.created_at, result.mode, result.dataset, result.strategy,
                  request.model_dump_json(), result.model_dump_json()))

    def get(self, schedule_id: str) -> ScheduleResult:
        with self.transaction() as db:
            row = db.execute("SELECT result_json FROM schedules WHERE id = ?", (schedule_id,)).fetchone()
            if row is None:
                raise ApiError(404, "schedule_not_found", "Saved schedule was not found.")
            return ScheduleResult.model_validate_json(row["result_json"])

    def list(self, offset, limit):
        with self.transaction() as db:
            total, = db.execute("SELECT COUNT(*) FROM schedules").fetchone()
            rows = db.execute("""
                SELECT id, created_at, mode, dataset, strategy FROM schedules
                ORDER BY created_at DESC, id LIMIT ? OFFSET ?
            """, (limit, offset))
            return {"items": [dict(row) for row in rows], "total": total, "offset": offset, "limit": limit}

    def delete(self, schedule_id: str):
        with self.transaction() as db:
            if not db.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,)).rowcount:
                raise ApiError(404, "schedule_not_found", "Saved schedule was not found.")
