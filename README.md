# homeostatic-memory

Homeostatic synaptic scaling and sleep-consolidation memory pruning extracted from the **PHANES** local cognitive architecture.

## Why It Exists
Append-only agent memory stores accumulate stale revisions and low-salience noise until retrieval degrades. `homeostatic-memory` pairs mean-reverting plasticity controls (`plasticity.py`, `plasticity_report.py`) with deterministic sleep-consolidation pruning (`consolidator.py`) that supersedes older revisions and drops low-salience clutter.

## Quickstart
~~~bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
~~~
