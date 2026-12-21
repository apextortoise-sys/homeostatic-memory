from homeostatic_memory import HomeostaticMemoryStore


def test_sleep_consolidation_resolves_contradictions_and_prunes(tmp_path) -> None:
    store = HomeostaticMemoryStore(tmp_path / "mem.db")
    store.append_episode("port_rule", "Use port 8080", salience=0.8, revision=1)
    store.append_episode("port_rule", "Use port 9090", salience=0.85, revision=2)
    store.append_episode("noise_1", "random chatter", salience=0.1, revision=1)
    store.append_episode("noise_2", "more chatter", salience=0.2, revision=1)

    report = store.sleep_consolidate(fatigue=0.1, min_salience=0.35)
    assert report.raw_entries == 4
    assert report.retained_entries == 1
    assert report.pruned_entries == 3
    assert report.superseded_conflicts == 1
    assert store.active_facts() == {"port_rule": "Use port 9090"}
