# Negative results

`plasticity_sandbox_ref.py` is the surprise-driven setpoint loop from an earlier local cognitive architecture.
It is kept here as a reference, not shipped as a feature.

**Measured (Nov 24/25):** 5 plant gains x 3 delays x 2 signs, 216 cycles each.
No condition regulated. The loop cannot reduce surprise because reducing it
requires not moving, and the controller always moves.

It also imports `forward_model` and writes to `./data/`, so it is not
standalone. Do not import it from the package.
