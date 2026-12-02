"""R294: hard aggregate campaign CPU controller.

Every expensive thing this campaign does is launched through :class:`Controller`
so that CPU seconds are charged whether the child succeeds, fails, aborts or is
killed for exceeding the budget.

Accounting model
----------------
* A child is started in its **own process group** (``start_new_session=True``).
  That group is what gets terminated on exhaustion, so grandchildren (worker
  pools, gcc, sqlite) die with it and cannot outlive the charge.
* Cost is measured twice and the larger is charged:
    - ``os.wait4`` rusage for the direct child (utime + stime), which includes
      descendants the child itself waited for;
    - the ``RUSAGE_CHILDREN`` delta observed by this process across the whole
      launch, which also catches reaped grandchildren.
* Parent CPU (in-process stages) is charged from ``time.process_time``.
* State is persisted atomically after **every** charge, so an interruption
  never loses a charged attempt.  A stage that starts and dies is charged in a
  ``finally`` block: ``attempts`` grows monotonically and is the audit trail
  that no experiment was restarted for free.
* Before a launch the controller runs a calibration model (seconds per unit of
  declared work, learned from completed runs of the same category) and rejects
  the launch when ``estimate > remaining - verification_reserve``.

The verification reserve is not spendable by optimisation stages: only launches
tagged ``verify=True`` may draw on it.
"""
from __future__ import annotations

import json
import os
import resource
import signal
import subprocess
import sys
import time
from pathlib import Path

TOTAL_DEFAULT = 3600.0
RESERVE_SHARE_DEFAULT = 0.30
CATEGORIES = ("recovery", "calibration", "baseline", "screening",
              "finalist", "verification", "reporting")


def _children_cpu() -> float:
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime


def _live_group_cpu(pgid: int) -> float:
    """Live CPU of every process in ``pgid``, read from /proc (pre-reap).

    ``RUSAGE_CHILDREN`` only counts reaped children, so a running process group
    is invisible to it.  This walks /proc and sums utime+stime+cutime+cstime for
    every process whose pgid matches, which is what makes a mid-flight
    exhaustion kill possible.
    """
    total = 0.0
    ticks = os.sysconf("SC_CLK_TCK")
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/stat", "rb") as f:
                fields = f.read().split(b")")[-1].split()
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        # after the comm field: state(0) ppid(1) pgrp(2) ... utime(11) stime(12)
        try:
            if int(fields[2]) != pgid:
                continue
            total += (int(fields[11]) + int(fields[12])
                      + int(fields[13]) + int(fields[14])) / ticks
        except (IndexError, ValueError):
            continue
    return total


class BudgetExhausted(RuntimeError):
    pass


class Controller:
    def __init__(self, path="research/round-294/raw/resource-ledger.json",
                 total=TOTAL_DEFAULT, reserve_share=RESERVE_SHARE_DEFAULT,
                 worker_limit=2):
        self.path = Path(path)
        self.total = float(total)
        self.reserve_share = float(reserve_share)
        self.worker_limit = int(worker_limit)
        self.state = self._load()

    # ---------------------------------------------------------------- state
    def _fresh(self):
        return {
            "schema": "cdg-r294-resource-ledger-v1",
            "budget_cpu_seconds": self.total,
            "reserve_share": self.reserve_share,
            "reserve_cpu_seconds": round(self.total * self.reserve_share, 1),
            "worker_limit": self.worker_limit,
            "charged": {c: 0.0 for c in CATEGORIES},
            "attempts": [],
            "stages": {},
            "calibration": {},
            "exhausted": False,
            "exhaustion_events": [],
            "interruptions": 0,
        }

    def _load(self):
        if self.path.exists():
            st = json.loads(self.path.read_text())
            st["interruptions"] = st.get("interruptions", 0) + 1
            return st
        return self._fresh()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2, sort_keys=True) + "\n")
        with open(tmp, "rb") as f:
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    # ---------------------------------------------------------------- budget
    def used(self) -> float:
        return round(sum(self.state["charged"].values()), 3)

    def work_used(self) -> float:
        """Charged CPU that is not verification (optimisation consumption)."""
        return round(sum(v for k, v in self.state["charged"].items()
                         if k != "verification"), 3)

    def verify_used(self) -> float:
        return round(self.state["charged"]["verification"], 3)

    def reserve(self) -> float:
        return self.state["reserve_cpu_seconds"]

    def remaining(self) -> float:
        return round(self.total - self.used(), 3)

    def remaining_work(self) -> float:
        """What optimisation may still spend without eating the reserve."""
        return round(max(0.0, self.total - self.reserve() - self.work_used()), 3)

    def remaining_verify(self) -> float:
        return round(max(0.0, self.total - self.verify_used()), 3)

    def can_afford(self, estimate: float, verify: bool = False) -> bool:
        if self.state["exhausted"]:
            return False
        if estimate > self.remaining():
            return False
        if verify:
            return estimate <= self.remaining_verify()
        return estimate <= self.remaining_work()

    # ---------------------------------------------------------------- charge
    def charge(self, seconds: float, category: str, note: str = "",
               stage: str | None = None, attempt: dict | None = None) -> None:
        if category not in self.state["charged"]:
            raise ValueError(f"unknown category {category!r}")
        seconds = max(0.0, float(seconds))
        self.state["charged"][category] = round(
            self.state["charged"][category] + seconds, 3)
        rec = {"category": category, "seconds": round(seconds, 3),
               "note": note, "stage": stage, "at": round(time.time(), 1),
               "used_after": self.used()}
        if attempt:
            rec.update(attempt)
        self.state["attempts"].append(rec)
        if self.used() >= self.total:
            self.state["exhausted"] = True
        self.save()
        return rec

    def mark_stage(self, name: str, status: str, **extra):
        rec = self.state["stages"].setdefault(name, {"status": None, "runs": 0})
        rec.update(extra)
        rec["status"] = status
        rec["runs"] = rec.get("runs", 0) + 1
        self.save()

    # ---------------------------------------------------------------- in-process
    def stage(self, name: str, category: str, estimate: float | None = None,
              verify: bool = False, work_units: float | None = None):
        return _InProcess(self, name, category, estimate, verify, work_units)

    # ---------------------------------------------------------------- child
    def run(self, cmd, name: str, category: str, estimate: float | None = None,
            verify: bool = False, env: dict | None = None, cwd=None,
            timeout: float | None = None, work_units: float | None = None,
            log_path: str | None = None) -> dict:
        """Launch ``cmd`` in its own process group and charge its real CPU."""
        if estimate is None:
            estimate = self.estimate(category, work_units)
        attempt = {"cmd": [str(c) for c in cmd], "estimate": round(estimate, 3),
                   "pid": None, "killed": False, "returncode": None,
                   "wall_seconds": None, "children_cpu": None,
                   "work_units": work_units}
        if not self.can_afford(estimate, verify):
            self.state["exhaustion_events"].append(
                {"stage": name, "reason": "rejected_before_launch",
                 "estimate": round(estimate, 3),
                 "remaining": self.remaining(),
                 "remaining_work": self.remaining_work(),
                 "at": round(time.time(), 1)})
            self.save()
            raise BudgetExhausted(
                f"{name}: estimate {estimate:.1f}s does not fit "
                f"(remaining {self.remaining():.1f}s, "
                f"work {self.remaining_work():.1f}s, reserve {self.reserve():.1f}s)")

        out = open(log_path, "ab") if log_path else subprocess.DEVNULL
        started = time.perf_counter()
        before = _children_cpu()
        proc = subprocess.Popen([str(c) for c in cmd], cwd=cwd, env=env,
                                stdin=subprocess.DEVNULL,
                                stdout=(out if log_path else subprocess.DEVNULL),
                                stderr=(subprocess.STDOUT if log_path else subprocess.DEVNULL),
                                start_new_session=True)
        attempt["pid"] = proc.pid
        child_cpu = 0.0
        deadline = started + timeout if timeout else None
        try:
            while True:
                done, status, ru = os.wait4(proc.pid, os.WNOHANG)
                if done == proc.pid:
                    child_cpu = ru.ru_utime + ru.ru_stime
                    proc.returncode = os.waitstatus_to_exitcode(status) if hasattr(
                        os, "waitstatus_to_exitcode") else (status >> 8)
                    break
                # live accounting: kill the group before it can overspend
                in_flight = self.used() + max(_children_cpu() - before,
                                              _live_group_cpu(proc.pid))
                over_budget = in_flight >= self.total
                over_deadline = deadline is not None and time.perf_counter() > deadline
                if over_budget or over_deadline:
                    attempt["killed"] = True
                    attempt["kill_reason"] = "budget" if over_budget else "timeout"
                    self._kill_group(proc.pid)
                    done, status, ru = os.wait4(proc.pid, 0)
                    child_cpu = ru.ru_utime + ru.ru_stime
                    proc.returncode = -9
                    self.state["exhaustion_events"].append(
                        {"stage": name, "reason": attempt["kill_reason"],
                         "in_flight_cpu": round(in_flight, 2), "at": round(time.time(), 1)})
                    self.save()
                    break
                time.sleep(0.005)
        except KeyboardInterrupt:
            attempt["killed"] = True
            attempt["kill_reason"] = "interrupt"
            self._kill_group(proc.pid)
            raise
        finally:
            attempt["returncode"] = proc.returncode
            after = _children_cpu()
            wall = time.perf_counter() - started
            measured = max(child_cpu, after - before)
            attempt["children_cpu"] = round(measured, 3)
            attempt["wall_seconds"] = round(wall, 2)
            if log_path:
                out.close()
            # Even a failed or killed attempt is charged: nothing restarts for free.
            self.charge(measured, category, note=name, stage=name, attempt=attempt)
            if work_units:
                cal = self.state["calibration"].setdefault(category, {})
                cal["cpu_seconds_per_unit"] = round(
                    measured / max(1e-9, work_units), 6)
                cal["samples"] = cal.get("samples", 0) + 1
                self.save()
            if measured > (estimate * 1.5 + 5.0):
                self.state.setdefault("estimate_misses", []).append(
                    {"stage": name, "estimate": round(estimate, 3),
                     "measured": round(measured, 3)})
                self.save()
        if self.state["exhausted"]:
            raise BudgetExhausted(f"hard budget reached after {name}")
        return attempt

    def estimate(self, category: str, work_units: float | None) -> float:
        cal = self.state["calibration"].get(category) or {}
        rate = cal.get("cpu_seconds_per_unit")
        if work_units is not None and rate:
            return round(max(0.5, rate * work_units), 3)
        return round(cal.get("last_seconds", 5.0), 3)

    @staticmethod
    def _kill_group(pid: int):
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(os.getpgid(pid), sig)
            except ProcessLookupError:
                return
            time.sleep(0.2)

    # ---------------------------------------------------------------- inspect
    def snapshot(self) -> dict:
        return {
            "budget_cpu_seconds": self.total,
            "used_cpu_seconds": self.used(),
            "remaining_cpu_seconds": self.remaining(),
            "reserve_cpu_seconds": self.reserve(),
            "reserve_share": self.reserve_share,
            "verification_cpu_seconds": self.verify_used(),
            "verification_share_of_used": round(
                self.verify_used() / max(1e-9, self.used()), 4),
            "work_cpu_seconds": self.work_used(),
            "remaining_work_cpu_seconds": self.remaining_work(),
            "charged": dict(self.state["charged"]),
            "attempts": len(self.state["attempts"]),
            "stages": self.state["stages"],
            "calibration": self.state["calibration"],
            "exhausted": self.state["exhausted"],
            "exhaustion_events": self.state["exhaustion_events"],
            "interruptions": self.state["interruptions"],
            "estimate_misses": self.state.get("estimate_misses", []),
        }


class _InProcess:
    def __init__(self, ctl, name, category, estimate, verify, work_units):
        self.ctl, self.name, self.category = ctl, name, category
        self.estimate, self.verify, self.work_units = estimate, verify, work_units

    def __enter__(self):
        est = self.estimate
        if est is None:
            est = self.ctl.estimate(self.category, self.work_units)
        if not self.ctl.can_afford(est, self.verify):
            self.ctl.state["exhaustion_events"].append(
                {"stage": self.name, "reason": "rejected_before_start",
                 "estimate": round(est, 3), "remaining": self.ctl.remaining(),
                 "at": round(time.time(), 1)})
            self.ctl.save()
            raise BudgetExhausted(f"{self.name}: estimate {est:.1f}s does not fit")
        self.t0 = time.process_time()
        self.c0 = _children_cpu()
        self.wall0 = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        # An in-process stage that shells out (git history loading, compilers,
        # sqlite) spends CPU in children, which time.process_time does not see.
        spent = time.process_time() - self.t0
        spent += max(0.0, _children_cpu() - self.c0)
        self.ctl.charge(spent, self.category, note=self.name, stage=self.name,
                        attempt={"mode": "in_process",
                                 "wall_seconds": round(time.perf_counter() - self.wall0, 2),
                                 "returncode": 0 if exc_type is None else 1,
                                 "work_units": self.work_units})
        self.ctl.mark_stage(self.name, "ok" if exc_type is None else "failed")
        return False


# -------------------------------------------------------------------- CLI demo
def _burner(seconds: float):
    t = time.process_time()
    while time.process_time() - t < seconds:
        sum(i * i for i in range(2000))


def self_test(out_dir="research/round-294/raw") -> dict:
    """Controlled budget-exhaustion demonstration (three separate ledgers)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for stale in out.glob("controller-selftest*"):
        stale.unlink()
    report = {"schema": "cdg-r294-controller-selftest-v1", "cases": []}

    # case 1: a launch whose estimate exceeds the *work* allowance is rejected
    p1 = out / "controller-selftest-reject.json"
    c1 = Controller(p1, total=60.0, reserve_share=0.30)
    c1.charge(45.0, "screening", note="synthetic prior work")
    rejected = None
    try:
        c1.run([sys.executable, "-c", "pass"], "launch-too-big", "screening",
               estimate=18.0)
    except BudgetExhausted as e:
        rejected = str(e)
    report["cases"].append({
        "case": "reject_before_launch",
        "remaining": c1.remaining(), "remaining_work": c1.remaining_work(),
        "reserve": c1.reserve(), "rejected": rejected,
        "charged_after": c1.used(),
        "pass": bool(rejected) and c1.used() == 45.0,
    })

    # case 2: a real overspending child is killed with its whole process group
    marker = "cdg-r294-selftest-marker"
    p2 = out / "controller-selftest-kill.json"
    c2 = Controller(p2, total=2.0, reserve_share=0.0)
    log = out / "controller-selftest-kill.log"
    killed = None
    attempt = None
    try:
        attempt = c2.run([sys.executable, "-c",
                f"marker='{marker}'\n"
                "import os,time\n"
                "if os.fork()==0:\n"
                "    s=time.process_time()\n"
                "    while time.process_time()-s<60:\n"
                "        for i in range(5000): pass\n"
                "    os._exit(0)\n"
                "t=time.process_time()\n"
                "while time.process_time()-t<60:\n"
                "    for i in range(5000): pass\n"],
               "overspending-child", "screening", estimate=1.0, log_path=str(log))
    except BudgetExhausted as e:
        killed = str(e)
    import subprocess as sp
    time.sleep(0.3)
    survivors = sp.run(["pgrep", "-af", marker], capture_output=True, text=True)
    own = str(os.getpid())
    alive = [ln for ln in (survivors.stdout or "").splitlines() if ln.strip()]
    events = c2.state["exhaustion_events"]
    report["cases"].append({
        "case": "process_group_kill_on_exhaustion",
        "budget": 2.0, "charged": c2.used(), "exhausted": c2.state["exhausted"],
        "exhaustion_events": events,
        "attempt": attempt, "raised": killed,
        "worker_limit": c2.worker_limit,
        "process_group_survivors": alive,
        "pass": bool(events) and not alive and c2.used() < 20.0,
    })

    # case 3: the ledger survives a restart, including a failed attempt
    p3 = out / "controller-selftest-persist.json"
    c3 = Controller(p3, total=100.0, reserve_share=0.30)
    try:
        c3.run([sys.executable, "-c", "import sys; sys.exit(3)"], "failing-stage",
               "baseline", estimate=2.0)
    except BudgetExhausted:
        pass
    before = c3.snapshot()
    c4 = Controller(p3, total=100.0, reserve_share=0.30)  # simulate restart
    after = c4.snapshot()
    report["cases"].append({
        "case": "persist_across_restart",
        "charged_before": before["used_cpu_seconds"],
        "charged_after_restart": after["used_cpu_seconds"],
        "attempts_before": before["attempts"], "attempts_after": after["attempts"],
        "interruptions_seen": after["interruptions"],
        "failed_attempt_charged": any(a.get("returncode") == 3
                                      for a in c4.state["attempts"]),
        "pass": (after["used_cpu_seconds"] >= before["used_cpu_seconds"]
                 and after["attempts"] == before["attempts"]
                 and any(a.get("returncode") == 3 for a in c4.state["attempts"])),
    })
    report["all_pass"] = all(c["pass"] for c in report["cases"])
    (out / "controller-selftest.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({c["case"]: c["pass"] for c in report["cases"]}, indent=2))
    return report


if __name__ == "__main__":
    self_test()
