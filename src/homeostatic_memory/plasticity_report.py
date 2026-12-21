"""Per-phase summary of the plasticity reversal.

Reads plasticity_log.csv and splits it into phases at every ON/OFF
transition, so the reversal can be read as: ON1 vs OFF vs ON2.

  ON1 ~= ON2 < OFF   -> the loop is causal
  ON1 > OFF > ON2    -> monotonic drift, the loop did nothing
  all three equal    -> the loop has no effect on surprise
"""
import csv
import os

LOG = os.path.expanduser("~/phanes_v2/plasticity_log.csv")


def main():
    if not os.path.exists(LOG):
        print("no log yet at " + LOG)
        return
    rows = list(csv.DictReader(open(LOG)))
    if not rows:
        print("log is empty")
        return
    phases = []
    cur = None
    for r in rows:
        k = r["kind"]
        if cur is None or cur["kind"] != k:
            cur = {"kind": k, "vals": [], "start": r["ts"], "end": r["ts"]}
            phases.append(cur)
        try:
            cur["vals"].append(float(r["surprise"]))
        except (TypeError, ValueError):
            continue
        cur["end"] = r["ts"]
    print("%-4s %-20s %-20s %5s %8s %8s %8s"
          % ("kind", "start", "end", "n", "mean", "sd", "min"))
    for p in phases:
        v = p["vals"]
        n = len(v)
        if not n:
            continue
        m = sum(v) / n
        sd = (sum((x - m) ** 2 for x in v) / n) ** 0.5 if n > 1 else 0.0
        print("%-4s %-20s %-20s %5d %8.4f %8.4f %8.4f"
              % (p["kind"], p["start"], p["end"], n, m, sd, min(v)))


if __name__ == "__main__":
    main()
