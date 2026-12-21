from __future__ import annotations

import math
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ConsolidationReport:
    raw_entries: int
    retained_entries: int
    retired_entries: int
    superseded_conflicts: int
    quarantined_non_finite: int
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
                    superseded_by INTEGER,
                    retired_at REAL,
                    retired_reason TEXT,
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
        now: float | None = None,
    ) -> int:
        ts = time.time() if now is None else float(now)
        sal = float(salience)
        if math.isnan(sal):
            raise ValueError("salience must not be NaN")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO episodes (topic_key, content, salience, revision, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (topic_key, content, sal, int(revision), ts),
            )
            return int(cur.lastrowid)

    def sleep_consolidate(
        self,
        *,
        fatigue: float = 0.0,
        min_salience: float = 0.35,
        now: float | None = None,
    ) -> ConsolidationReport:
        start = time.perf_counter()
        retired_ts = time.time() if now is None else float(now)
        effective_threshold = min_salience + max(0.0, min(fatigue, 1.0)) * 0.25

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, topic_key, content, salience, revision, created_at
                FROM episodes
                WHERE retired_at IS NULL
                ORDER BY created_at ASC, id ASC
                """
            ).fetchall()
            raw_count = len(rows)

            quarantined_ids: list[int] = []
            by_topic: dict[str, list[tuple[int, str, float, int, float]]] = {}
            for row_id, topic, content, salience, rev, created_at in rows:
                if not math.isfinite(float(salience)):
                    quarantined_ids.append(row_id)
                    continue
                by_topic.setdefault(topic, []).append((row_id, content, float(salience), int(rev), float(created_at)))

            winners: dict[str, tuple[int, float]] = {}
            superseded = 0
            retire_updates: list[tuple[int | None, float, str, int]] = []

            for topic, entries in by_topic.items():
                entries.sort(key=lambda r: (r[3], r[4], r[0]))
                winner_id, _, winner_sal, _, _ = entries[-1]
                winners[topic] = (winner_id, winner_sal)
                for loser in entries[:-1]:
                    superseded += 1
                    retire_updates.append((winner_id, retired_ts, "superseded", loser[0]))

            keep_ids: list[int] = []
            for topic, (winner_id, winner_sal) in winners.items():
                if winner_sal >= effective_threshold:
                    keep_ids.append(winner_id)
                else:
                    retire_updates.append((None, retired_ts, "low_salience", winner_id))

            for row_id in quarantined_ids:
                retire_updates.append((None, retired_ts, "non_finite_salience", row_id))

            if retire_updates:
                conn.executemany(
                    """
                    UPDATE episodes
                    SET superseded_by = ?, retired_at = ?, retired_reason = ?
                    WHERE id = ?
                    """,
                    retire_updates,
                )

            if keep_ids:
                placeholders = ",".join("?" for _ in keep_ids)
                conn.execute(
                    f"UPDATE episodes SET consolidated = 1 WHERE id IN ({placeholders})",
                    keep_ids,
                )

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return ConsolidationReport(
            raw_entries=raw_count,
            retained_entries=len(keep_ids),
            retired_entries=len(retire_updates),
            superseded_conflicts=superseded,
            quarantined_non_finite=len(quarantined_ids),
            elapsed_ms=round(elapsed_ms, 3),
        )

    def active_facts(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT topic_key, content
                FROM episodes
                WHERE retired_at IS NULL
                ORDER BY topic_key ASC
                """
            ).fetchall()
        return {topic: content for topic, content in rows}
