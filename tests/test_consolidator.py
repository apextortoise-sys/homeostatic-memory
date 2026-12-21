import math
import sqlite3

import pytest

from homeostatic_memory import HomeostaticMemoryStore


def test_nan_rejected_at_insert(tmp_path) -> None:
    """SQLite converts NaN to NULL, so NOT NULL rejects it. Reject it explicitly
    instead of surfacing an IntegrityError the caller cannot interpret."""
    store = HomeostaticMemoryStore(tmp_path / "mem.db")
    with pytest.raises(ValueError):
        store.append_episode("bad", "nan row", salience=math.nan)


def test_inf_quarantined_at_consolidation(tmp_path) -> None:
    """Inf IS storable in SQLite, so the consolidation guard is the only thing
    that can catch it."""
    store = HomeostaticMemoryStore(tmp_path / "mem.db")
    store.append_episode("inf_topic", "inf row", salience=math.inf, now=100.0)
    store.append_episode("ok_topic", "fine", salience=0.9, now=110.0)
    report = store.sleep_consolidate(now=200.0)
    assert report.quarantined_non_finite == 1
    assert store.active_facts() == {"ok_topic": "fine"}


def test_supersession_uses_logical_order_not_arrival(tmp_path) -> None:
    """The --shuffle-seed property: insert the NEWER revision first and the
    OLDER one second. Arrival order is inverted; logical order is not."""
    store = HomeostaticMemoryStore(tmp_path / "mem.db")
    id_new = store.append_episode("port", "Use port 9090", salience=0.85, revision=2, now=200.0)
    id_old = store.append_episode("port", "Use port 8080", salience=0.80, revision=1, now=100.0)
    report = store.sleep_consolidate(now=300.0)
    assert report.superseded_conflicts == 1
    assert store.active_facts() == {"port": "Use port 9090"}
    with sqlite3.connect(tmp_path / "mem.db") as conn:
        sup, reason = conn.execute(
            "SELECT superseded_by, retired_reason FROM episodes WHERE id = ?", (id_old,)
        ).fetchone()
    assert sup == id_new
    assert reason == "superseded"


def test_low_salience_retired_with_tombstone(tmp_path) -> None:
    store = HomeostaticMemoryStore(tmp_path / "mem.db")
    store.append_episode("noise", "random chatter", salience=0.10, now=150.0)
    store.append_episode("keep", "important", salience=0.90, now=160.0)
    report = store.sleep_consolidate(fatigue=0.1, min_salience=0.35, now=300.0)
    assert report.retained_entries == 1
    assert report.retired_entries == 1
    assert store.active_facts() == {"keep": "important"}
