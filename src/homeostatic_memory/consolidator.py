from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ConsolidationReport:
    raw_entries: int
    retained_entries: int
    pruned_entries: int
    superseded_conflicts: int
    elapsed_ms: float


class HomeostaticMemoryStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic_key TEXT NOT NULL,
                    content TEXT NOT NULL,
                    salience REAL NOT NULL DEFAULT 0.5,
                    revision INTEGER NOT NULL DEFAULT 1,
                    consolidated INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                )
                """
            )

    def append_episode(
        self,
        topic_key: str,
        content: str,
        *,
        salience: float = 0.5,
        revision: int = 1,
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO episodes (topic_key, content, salience, revision, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (topic_key, content, float(salience), int(revision), time.time()),
            )
            return int(cur.lastrowid)

    def sleep_consolidate(
        self,
        *,
        fatigue: float = 0.0,
        min_salience: float = 0.35,
    ) -> ConsolidationReport:
        start = time.perf_counter()
        effective_threshold = min_salience + max(0.0, min(fatigue, 1.0)) * 0.25

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, topic_key, content, salience, revision
                FROM episodes
                ORDER BY id ASC
                """
            ).fetchall()
            raw_count = len(rows)

            latest_by_topic: dict[str, tuple[int, str, float, int]] = {}
            superseded = 0
            for row_id, topic, content, salience, rev in rows:
                prev = latest_by_topic.get(topic)
                if prev is None:
                    latest_by_topic[topic] = (row_id, content, salience, rev)
                else:
                    if rev >= prev[3]:
                        superseded += 1
                        latest_by_topic[topic] = (row_id, content, salience, rev)
                    else:
                        superseded += 1

            keep_ids = {
                row_id
                for row_id, (_, salience, _) in (
                    (v[0], (v[1], v[2], v[3])) for v in latest_by_topic.values()
                )
                if salience >= effective_threshold
            }

            all_ids = {r[0] for r in rows}
            drop_ids = sorted(all_ids - keep_ids)
            if drop_ids:
                placeholders = ",".join("?" for _ in drop_ids)
                conn.execute(f"DELETE FROM episodes WHERE id IN ({placeholders})", drop_ids)
            if keep_ids:
                placeholders = ",".join("?" for _ in keep_ids)
                conn.execute(
                    f"UPDATE episodes SET consolidated = 1 WHERE id IN ({placeholders})",
                    sorted(keep_ids),
                )

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return ConsolidationReport(
            raw_entries=raw_count,
            retained_entries=len(keep_ids),
            pruned_entries=len(drop_ids),
            superseded_conflicts=superseded,
            elapsed_ms=round(elapsed_ms, 3),
        )

    def active_facts(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT topic_key, content FROM episodes ORDER BY topic_key ASC"
            ).fetchall()
        return {topic: content for topic, content in rows}
