# homeostatic-memory

Homeostatic synaptic scaling and deterministic sleep-consolidation memory pruning for local AI agent memory stores, built by Epsilon Knot Systems.

## Why It Exists

Append-only agent memory stores accumulate stale revisions and low-salience noise until retrieval degrades. `homeostatic-memory` pairs mean-reverting plasticity controls (`plasticity.py`) with deterministic sleep-consolidation pruning (`consolidator.py`) that supersedes older revisions, applies tombstones, and drops low-salience clutter.

## Components

- **`consolidator.py`**: Deterministic sleep-consolidation pruning with logical ordering, revision supersession, tombstones, and NaN/Inf guards.
- **`plasticity.py`**: Mean-reverting homeostatic scaling controls to keep memory salience bounded.
- **`benchmarks/`**: Multi-seed invariance benchmarks covering supersession, tombstones, edge values, and shuffle invariance.
- **`negative-results/`**: Documented ablation and sandbox reference scripts showing what did *not* hold up under testing.

## Quickstart

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
```
