#!/usr/bin/env python3
"""memory_bench.py -- multi-seed sweep for homeostatic-memory."""
import argparse, json, math, random, sqlite3, tempfile
from pathlib import Path

def generate(seed, n_topics=40, nan_rate=0.05, inf_rate=0.05, shuffle_seed=None):
    rng = random.Random(seed)
    eps = []
    for t in range(n_topics):
        topic = "topic_%03d" % t
        n_rev = rng.randint(1, 4)
        for r in range(1, n_rev + 1):
            ts = 1000.0 + t * 100 + rng.uniform(0, 50)
            # 0.40 and 0.45 straddle the 0.35 -> 0.50 fatigue threshold shift
            eps.append({"topic": topic, "revision": r,
                        "content": "%s rev %d" % (topic, r),
                        "salience": rng.choice([0.10, 0.20, 0.40, 0.45, 0.50, 0.80, 0.90]),
                        "ts": ts})
    for i in range(max(1, int(n_topics * nan_rate))):
        eps.append({"topic": "nan_%02d" % i, "revision": 1, "content": "nan",
                    "salience": math.nan, "ts": 5000.0 + i})
    for i in range(max(1, int(n_topics * inf_rate))):
        eps.append({"topic": "inf_%02d" % i, "revision": 1, "content": "inf",
                    "salience": math.inf, "ts": 6000.0 + i})
    random.Random(seed if shuffle_seed is None else shuffle_seed).shuffle(eps)
    return eps

def run_seed(seed, fatigue, min_salience, shuffle_seed=None):
    from homeostatic_memory import HomeostaticMemoryStore
    eps = generate(seed, shuffle_seed=shuffle_seed)
    nan_expected = sum(1 for e in eps if math.isnan(e["salience"]))
    inf_expected = sum(1 for e in eps if math.isinf(e["salience"]))
    with tempfile.TemporaryDirectory() as td:
        store = HomeostaticMemoryStore(Path(td) / "mem.db")
        nan_rejected = 0
        for e in eps:
            try:
                store.append_episode(e["topic"], e["content"], salience=e["salience"],
                                     revision=e["revision"], now=e["ts"])
            except ValueError:
                nan_rejected += 1
        report = store.sleep_consolidate(fatigue=fatigue, min_salience=min_salience, now=99999.0)
        api_facts = store.active_facts()
        with sqlite3.connect(Path(td) / "mem.db") as conn:
            active = conn.execute(
                "SELECT topic_key, content, COUNT(*) FROM episodes "
                "WHERE retired_at IS NULL GROUP BY topic_key").fetchall()
            orphan = conn.execute(
                "SELECT COUNT(*) FROM episodes WHERE retired_at IS NOT NULL "
                "AND retired_reason='superseded' AND superseded_by IS NULL").fetchone()[0]
            bad_pointer = conn.execute(
                "SELECT COUNT(*) FROM episodes WHERE retired_at IS NOT NULL "
                "AND retired_reason IN ('low_salience','non_finite_salience') "
                "AND superseded_by IS NOT NULL").fetchone()[0]

    threshold = min_salience + max(0.0, min(fatigue, 1.0)) * 0.25
    by_topic = {}
    for e in eps:
        if not math.isfinite(e["salience"]):
            continue
        by_topic.setdefault(e["topic"], []).append(e)

    truth, disagree = {}, set()
    for t, revs in by_topic.items():
        winner = max(revs, key=lambda e: e["revision"])
        truth[t] = winner
        # the winner has an EARLIER timestamp than a lower revision:
        # this is the case where ORDER BY created_at and ORDER BY revision diverge
        if any(e["ts"] > winner["ts"] for e in revs if e["revision"] < winner["revision"]):
            disagree.add(t)

    expected_active = {t: v["content"] for t, v in truth.items() if v["salience"] >= threshold}
    got = {t: c for t, c, _ in active}
    dup = sum(1 for _, _, c in active if c > 1)
    correct = sum(1 for t, c in expected_active.items() if got.get(t) == c)
    disagree = {t for t in disagree if t in expected_active}
    disagree_ok = sum(1 for t in disagree if got.get(t) == expected_active[t])
    api_ok = api_facts == expected_active
    return {
        "seed": seed,
        "topics": len(truth),
        "expected_active": len(expected_active),
        "supersession_accuracy": correct / len(expected_active) if expected_active else 0.0,
        "retention_accuracy": sum(1 for t in expected_active if t in got) / len(expected_active) if expected_active else 0.0,
        "extra_active": len(set(got) - set(expected_active)),
        "duplicate_topics": dup,
        "orphan_tombstones": orphan,
        "bad_pointer": bad_pointer,
        "rev_ts_disagree": len(disagree),
        "disagree_correct": disagree_ok,
        "active_facts_ok": api_ok,
        "nan_expected": nan_expected, "nan_rejected": nan_rejected,
        "inf_expected": inf_expected, "inf_quarantined": report.quarantined_non_finite,
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--fatigue", type=float, default=0.0)
    ap.add_argument("--min-salience", type=float, default=0.35)
    ap.add_argument("--dump", default="")
    cfg = ap.parse_args()
    rows = [run_seed(s, cfg.fatigue, cfg.min_salience) for s in range(cfg.seeds)]
    print("%-5s %-7s %-8s %-13s %-13s %-6s %-6s %-6s %-9s %-9s" %
          ("seed", "topics", "active", "supersession", "retention", "extra", "dup",
           "orphan", "nan", "inf"))
    for r in rows:
        print("%-5d %-7d %-8d %12.0f%% %12.0f%% %-6d %-6d %-6d %d/%d %d/%d" %
              (r["seed"], r["topics"], r["expected_active"],
               100 * r["supersession_accuracy"], 100 * r["retention_accuracy"],
               r["extra_active"], r["duplicate_topics"], r["orphan_tombstones"],
               r["nan_rejected"], r["nan_expected"],
               r["inf_quarantined"], r["inf_expected"]))
    print()
    print("hard gates (any nonzero fails the run):")
    print("  duplicate_topics  = %d" % sum(r["duplicate_topics"] for r in rows))
    print("  orphan_tombstones = %d" % sum(r["orphan_tombstones"] for r in rows))
    print("  extra_active      = %d" % sum(r["extra_active"] for r in rows))
    print("  bad_pointer       = %d" % sum(r["bad_pointer"] for r in rows))
    print("  active_facts_ok   = %d / %d" % (sum(1 for r in rows if r["active_facts_ok"]), len(rows)))
    print("  nan_rejected      = %d / %d" % (sum(r["nan_rejected"] for r in rows),
                                             sum(r["nan_expected"] for r in rows)))
    print("  inf_quarantined   = %d / %d" % (sum(r["inf_quarantined"] for r in rows),
                                             sum(r["inf_expected"] for r in rows)))
    print()
    print("falsifiable checks:")
    print("  rev/ts disagreement topics = %d, correct = %d"
          % (sum(r["rev_ts_disagree"] for r in rows),
             sum(r["disagree_correct"] for r in rows)))
    a = run_seed(0, cfg.fatigue, cfg.min_salience, shuffle_seed=1)
    b = run_seed(0, cfg.fatigue, cfg.min_salience, shuffle_seed=2)
    inv = (a["supersession_accuracy"] == b["supersession_accuracy"]
           and a["retention_accuracy"] == b["retention_accuracy"]
           and a["duplicate_topics"] == b["duplicate_topics"])
    print("  shuffle invariance (seed 0, two shuffles) = %s" % ("PASS" if inv else "FAIL"))
    if cfg.dump:
        Path(cfg.dump).write_text("\n".join(json.dumps(r) for r in rows))

if __name__ == "__main__":
    main()
