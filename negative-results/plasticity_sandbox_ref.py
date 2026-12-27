"""Surprise-driven homeostatic plasticity.

Prediction error on firing_fraction modulates the per-neuron target rate.
The homeostat then drives the population toward the new target. The learning
lives in the SETPOINT, not in a drive term, so homeostatic rate regulation
cannot erase it -- it IS the mechanism.

Why the setpoint and not the hebbian weights:
  graph_adapter.py documents that the dynamics read BINARY adjacency, so
  self.weights is not read by advance(). Hebbian reward modifies weights that
  do not affect the dynamics. The only live plasticity is the homeostatic
  threshold (graph_tissue.py:311).

Why uniform scaling and not per-neuron:
  graph_tissue.py:68-75 measured that a single global target homogenises the
  tissue and that criticality was the TRANSIENT during convergence. The
  lognormal target_rate_vec is what keeps the tissue heterogeneous. A uniform
  multiplicative scale preserves that structure.

Three guards, each from a measured failure:
  1. PERSISTENCE -- target_rate_vec lives in memory, so a restart reset the
     treatment and made drift look continuous. Saved to plasticity_state.npz
     and restored on the first apply after startup.
  2. MEAN-REVERSION -- the multiplicative step compounds. Measured 16 cycles
     moved the setpoint from 0.0601 to 0.0659 and back to 0.0575, +/-7%, when
     the per-cycle step was only +/-2.4%. lambda must EXCEED the per-cycle gain
     or the equilibrium solves negative: lambda=0.02 with eta=0.05 is unstable
     at surprise 1.5. Using 0.05.
  3. CUMULATIVE BOUND -- a hard +/-20% clamp on deviation from baseline. The
     decay alone bounds nothing; this does.

Cadence: 3600s, not 1800s. surprise(limit=12) reads 12 ticks of a 5-minute
forward timer = a 60-minute window. Moving every 30 minutes acts on a window
that is half pre-move -- a delayed feedback loop, which oscillates.

Kill switch: HOMEOSTATIC_PLASTICITY=0
"""
import os
import numpy as np
import time as _time

_ETA = float(os.getenv("HOMEOSTATIC_PLASTICITY_ETA", "0.01"))
_DECAY = float(os.getenv("HOMEOSTATIC_PLASTICITY_DECAY", "0.05"))
_BOUND = float(os.getenv("HOMEOSTATIC_PLASTICITY_BOUND", "0.20"))
_INTERVAL = float(os.getenv("HOMEOSTATIC_PLASTICITY_INTERVAL", "3600"))
_SIGNAL = "firing_fraction"
_STATE = os.path.expanduser("./data/plasticity_state.npz")

_LAST = [0.0]
_BASE = [None]
# File-based control switch for the reversal. When this file exists the loop
# RESTORES the setpoint to baseline and holds it -- a neutral control, not a
# freeze at the drifted value. touch/rm, no restart, no cadence reset.
_OFF = os.path.expanduser("./data/PLASTICITY_OFF")
_HOLDING = [False]
_LAST_LOG = [0.0]
# Durable record for the reversal. The journal rotates and may not survive a
# reboot; a 9-day run cannot depend on it.
_LOG = os.path.expanduser("./data/plasticity_log.csv")


def _log(kind, s, mean, drift):
    try:
        new = not os.path.exists(_LOG)
        with open(_LOG, "a") as f:
            if new:
                f.write("ts,kind,surprise,setpoint_mean,drift_pct\n")
            f.write("%s,%s,%.4f,%.5f,%.2f\n"
                    % (_time.strftime("%Y-%m-%dT%H:%M:%S"), kind, s, mean, drift))
    except Exception:
        pass

# Restore the cadence timestamp at import, so a restart cannot defeat the
# guard. Measured: without this, a restart at 18:44 fired 2.5 minutes after the
# 18:42 call and moved the setpoint twice inside one interval.
try:
    _LAST[0] = float(np.load(_STATE)["last_ts"])
except Exception:
    _LAST[0] = 0.0


def _ratio():
    """Return the surprise ratio for _SIGNAL, or None.

    surprise() returns (recent, baseline, per_signal) where per_signal is
    {signal: (recent, baseline, ratio)}. The OVERALL ratio is dominated by
    adenosine, which is sleep pressure, not firing dynamics -- so use the
    per-signal ratio, not surprise_ratio().
    """
    try:
        import forward_model as FM
        _rec, _bas, per = FM.surprise()
    except Exception as e:
        print("[plasticity] surprise failed: " + type(e).__name__, flush=True)
        return None
    if not per:
        return None
    row = per.get(_SIGNAL)
    if not row:
        return None
    try:
        return float(row[2])
    except (TypeError, ValueError, IndexError):
        return None


def _ensure_baseline(g):
    """Restore the saved baseline + setpoint, or capture the initial one."""
    if _BASE[0] is not None:
        return True
    try:
        d = np.load(_STATE)
        base = d["baseline"].astype(np.float32)
        cur = d["target"].astype(np.float32)
        if base.shape == g.target_rate_vec.shape and cur.shape == base.shape:
            _BASE[0] = base
            g.target_rate_vec = cur
            print("[plasticity] restored setpoint mean=%.5f baseline=%.5f"
                  % (float(cur.mean()), float(base.mean())), flush=True)
            return True
        print("[plasticity] state shape mismatch (%s vs %s) -- recapturing"
              % (base.shape, g.target_rate_vec.shape), flush=True)
    except Exception:
        pass
    _BASE[0] = g.target_rate_vec.copy()
    print("[plasticity] baseline captured mean=%.5f" % float(_BASE[0].mean()),
          flush=True)
    return True


def _save(g):
    try:
        np.savez(_STATE, baseline=_BASE[0], target=g.target_rate_vec, last_ts=_LAST[0])
    except Exception as e:
        print("[plasticity] save failed: " + type(e).__name__, flush=True)


def apply(agent, eta=None, clip=None, force=False):
    """Scale the per-neuron target rate by prediction error on firing_fraction."""
    if os.getenv("HOMEOSTATIC_PLASTICITY", "1") == "0":
        return None
    g = getattr(agent, "_g", None)
    if g is None or not hasattr(g, "target_rate_vec"):
        return None
    if not _ensure_baseline(g) or _BASE[0] is None:
        return None
    # OFF is checked BEFORE the cadence guard. Turning the loop off must not
    # wait up to an hour for a slot, and _LAST must not advance while off, so
    # removing the file fires an apply immediately.
    if os.path.exists(_OFF):
        if not _HOLDING[0]:
            g.target_rate_vec = _BASE[0].copy()
            _save(g)
            _HOLDING[0] = True
            print("[plasticity] OFF -- setpoint restored to baseline and held",
                  flush=True)
        # Log the surprise hourly during the control phase, on a SEPARATE
        # timestamp so _LAST stays frozen and resuming fires immediately.
        # Without this the OFF phase produces no readings and the reversal has
        # nothing to compare against.
        _now = _time.time()
        if (_now - _LAST_LOG[0]) >= _INTERVAL:
            _LAST_LOG[0] = _now
            _s = _ratio()
            if _s is not None:
                print("[plasticity] OFF surprise=%.4f held=%.5f"
                      % (_s, float(g.target_rate_vec.mean())), flush=True)
                _log("OFF", _s, float(g.target_rate_vec.mean()), 0.0)
        return None
    if _HOLDING[0]:
        _HOLDING[0] = False
        print("[plasticity] ON -- resuming from baseline", flush=True)
    now = _time.time()
    if not force and (now - _LAST[0]) < _INTERVAL:
        return None
    _LAST[0] = now
    s = _ratio()
    if s is None or not np.isfinite(s):
        print("[plasticity] no signal", flush=True)
        return None
    eta = _ETA if eta is None else float(eta)
    base = _BASE[0]
    before = g.target_rate_vec.copy()
    ratio = float(np.clip(1.0 + eta * (s - 1.0), 1.0 - _BOUND, 1.0 + _BOUND))
    v = g.target_rate_vec * ratio
    v = v + _DECAY * (base - v)
    dev = np.clip(v / base, 1.0 - _BOUND, 1.0 + _BOUND)
    g.target_rate_vec = np.clip(base * dev, 0.005, 0.30).astype(np.float32)
    _save(g)
    _log("ON", s, float(g.target_rate_vec.mean()),
         100.0 * float((g.target_rate_vec / base).mean() - 1.0))
    return {
        "surprise": round(s, 4),
        "ratio": round(ratio, 4),
        "mean_before": round(float(before.mean()), 5),
        "mean_after": round(float(g.target_rate_vec.mean()), 5),
        "drift_pct": round(100.0 * float((g.target_rate_vec / base).mean() - 1.0), 2),
    }


def status(agent):
    """Read-only snapshot for the dashboard / logs."""
    g = getattr(agent, "_g", None)
    if g is None or not hasattr(g, "target_rate_vec"):
        return None
    v = g.target_rate_vec
    out = {
        "n": int(v.size),
        "mean": round(float(v.mean()), 5),
        "min": round(float(v.min()), 5),
        "max": round(float(v.max()), 5),
        "surprise": _ratio(),
    }
    if _BASE[0] is not None:
        out["drift_pct"] = round(100.0 * float((v / _BASE[0]).mean() - 1.0), 2)
    return out
