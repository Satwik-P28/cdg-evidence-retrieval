#!/usr/bin/env python3
"""Independent re-check of the four rv183 blockers at CDG-COST-002 head cb65f7e.

Reads the committed tree only (extract with ``git archive``), imports nothing
from ``research/cdg-cost-002`` and reuses the ordinary-least-squares fit from
the rv183 script.

    python3 review/cdg-cost-002-rv184/recompute.py \
        --data research/cdg-cost-002

Prints the hash-table check, the run.log hash, the theta* pooled-refit spread,
the warm/dropped S1 F_min move and its numerator/denominator split, and the
cost_model.py docstring check.  Byte-identity of cost_model.py is checked
separately in a clean copy (see REVIEW.md).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import re
from pathlib import Path


def load_rv183():
    here = Path(__file__).resolve().parent
    path = here.parent / "cdg-cost-002-rv183" / "recompute.py"
    spec = importlib.util.spec_from_file_location("rv183", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="research/cdg-cost-002")
    args = parser.parse_args()
    data = Path(args.data)
    rc = load_rv183()
    runs, setup, controls, committed_model = rc.load(data)
    pools = rc.build_pools(runs)
    report = (data / "REPORT.md").read_text(encoding="utf-8")

    print("== 1. §10 hash table against committed bytes ==")
    for line in report.splitlines():
        match = re.search(r"`([0-9a-f]{64})`", line)
        if not match:
            continue
        names = re.findall(r"`([^`]+)`", line)
        candidates = [
            n for n in names
            if ("/" in n or n.endswith(".md")) and not re.fullmatch(r"[0-9a-f]{64}", n)
        ]
        if not candidates:
            continue
        name = candidates[0]
        path = data / name
        if path.exists():
            actual = sha256(path)
            print(f"  {'OK ' if actual == match.group(1) else 'BAD'} {name}")
        else:
            print(f"  MISSING {name}")
    run_log = data / "results" / "run.log"
    if run_log.exists():
        text = run_log.read_text(encoding="utf-8")
        lines = text.splitlines()
        print(f"  run.log sha256={sha256(run_log)}")
        print(f"  run.log lines={len(lines)} cell-lines={sum(' cells' in l for l in lines)} "
              f"wrote-lines={sum(l.startswith('wrote ') for l in lines)}")

    print("\n== 2. C-2 theta* under the pooled refit, every class/profile/reuse ==")
    max_spread = 0.0
    for profile in ("dropped", "warm"):
        for name in rc.CLASSES:
            slot = pools[(name, profile)]
            a = setup["classes"][name]["total_us"]["median"]
            for rho in (1, 10, 100):
                values = []
                for rnd in sorted(slot["refs"]):
                    model = rc.model_for(slot, slot["refs"][rnd], a)
                    values.append(rc.cross_values(model, rho)["theta_star"])
                spread = max(values) - min(values)
                max_spread = max(max_spread, abs(spread))
                if name == "S1" or abs(spread) > 5e-7:
                    print(f"  {profile} {name} rho={rho}: "
                          f"{[round(v, 6) for v in values]} spread={spread:.2e}")
    print(f"  max spread over all 30 class/profile/reuse cells = {max_spread:.2e}")

    print("\n== 3. C-3 warm and dropped S1 F_min, reference times, numerator/denominator ==")
    max_move = {"dropped": 0.0, "warm": 0.0}
    for profile in ("dropped", "warm"):
        for name in rc.CLASSES:
            slot = pools[(name, profile)]
            a = setup["classes"][name]["total_us"]["median"]
            for rho in (1, 10, 100):
                values = []
                for rnd in sorted(slot["refs"]):
                    model = rc.model_for(slot, slot["refs"][rnd], a)
                    values.append(rc.cross_values(model, rho)["f_min_kb"])
                move = 100.0 * (max(values) / min(values) - 1.0)
                max_move[profile] = max(max_move[profile], move)
                if name == "S1" and rho == 1:
                    print(f"  {profile} S1 rho=1 F_min={[round(v, 3) for v in values]} KB "
                          f"move={move:.2f}%")
    print(f"  max F_min move: dropped={max_move['dropped']:.2f}%  warm={max_move['warm']:.2f}%")
    for profile in ("dropped", "warm"):
        slot = pools[("S1", profile)]
        a = setup["classes"]["S1"]["total_us"]["median"]
        print(f"  {profile} S1 reference by round:")
        models = {}
        for rnd in sorted(slot["refs"]):
            ref = slot["refs"][rnd]
            model = rc.model_for(slot, ref, a)
            models[rnd] = model
            num = model["o_p"] + model["kappa"] + model["v_S"] + model["q"] + a + model["beta"]
            den = model["c_r"] + model["c_df"]
            print(f"    r{rnd}: read={ref['t_full_read_us']:.3f} "
                  f"decode={ref['t_full_decode_us']:.3f} "
                  f"Fmin={num / den / 1000:.3f} KB num={num:.2f} den={den:.6f}")
        r1, r3 = models[1], models[3]
        num1 = r1["o_p"] + r1["kappa"] + r1["v_S"] + r1["q"] + a + r1["beta"]
        num3 = r3["o_p"] + r3["kappa"] + r3["v_S"] + r3["q"] + a + r3["beta"]
        den_ratio = (r1["c_r"] + r1["c_df"]) / (r3["c_r"] + r3["c_df"])
        print(f"    r1/r3 numerator={num1 / num3:.5f} denominator={den_ratio:.5f} "
              f"F_min={1 / den_ratio:.5f}")

    print("\n== 4. C-4 cost_model.py docstring ==")
    code = (data / "cost_model.py").read_text(encoding="utf-8")
    doc = code.split('"""', 2)[1]
    print(f"  old definition 'β = R̄·(c_r + d_R) + v_R' present: "
          f"{'β = R̄·(c_r + d_R) + v_R' in code}")
    for line in ("β = χ·R̄", "β̂ = R̄·(c_r + d_R) + v_R", "χ̂ = β̂ / R̄ = c_r + d_R + v_R/R̄"):
        print(f"  docstring has {line!r}: {line in doc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
