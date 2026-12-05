"""The doubling floor (REVIEW-GUIDE rule 4; pipeline round 2, step 3 item 6; release standard 1.7.3 EQ9): one helper
for every doubling test of this package, with its plan fixed here, before any run.

The plan:
  - sizes n, 2n and 4n, after one warm-up call at 4n;
  - each size is timed in SAMPLES samples; a sample is a batch of calls that together take at least MIN_SAMPLE_S
    (the batch size is found once per size before the samples, outside them), and its time is per call;
  - the time of a size is the median of its samples (COUNTS);
  - a doubling may cost at most BOUND times as much; when a ratio is over it, the three sizes are timed once more, and
    the path is rejected only when a ratio is over the bound in that second measurement too;
  - every ratio of both measurements is printed on one line that starts with "doubling", and a second measurement says
    so ("second"), so that a report counts them.

    result = measure_doubling("vault tag", 2_000, lambda n: (lambda: vault_tag_n(n)))
    assert_doubling("vault tag", 2_000, make)

make(size) builds what one call needs, outside the clock, and returns the call. A call must be repeatable.
"""
from __future__ import annotations

import os
import statistics
import time

BOUND = 3.0
MIN_SAMPLE_S = 0.020
SAMPLES = 3
COUNTS = "median"


def _report(line):
    """Prints the line and, when PII_DOUBLING_LOG names a file, also appends it there (the gate's step b5-growth keeps
    the lines there: pytest does not show what a passing test prints)."""
    print(line)
    log = os.environ.get("PII_DOUBLING_LOG", "")
    if log:
        with open(log, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def _batch(call, min_s=MIN_SAMPLE_S):
    k = 1
    while True:
        t0 = time.perf_counter()
        for _ in range(k):
            call()
        if time.perf_counter() - t0 >= min_s:
            return k
        k *= 2


def _per_call(call, k):
    t0 = time.perf_counter()
    for _ in range(k):
        call()
    return (time.perf_counter() - t0) / k


def _once(calls, batches):
    times = []
    for call, k in zip(calls, batches):
        times.append(statistics.median(_per_call(call, k) for _ in range(SAMPLES)))
    return times, [times[i + 1] / times[i] if times[i] > 0 else float("inf") for i in range(len(times) - 1)]


def measure_doubling(name, n, make):
    """Times the sizes n, 2n and 4n by the plan; returns a dict with the sizes, batches, times and ratios of each
    measurement, and "rejected" (both measurements had a ratio over the bound)."""
    sizes = [n, 2 * n, 4 * n]
    calls = [make(s) for s in sizes]
    calls[-1]()  # the warm-up
    batches = [_batch(c) for c in calls]
    first, r1 = _once(calls, batches)
    second, r2 = (None, None)
    if max(r1) > BOUND:
        second, r2 = _once(calls, batches)
    rejected = max(r1) > BOUND and r2 is not None and max(r2) > BOUND
    line = "doubling %s | n %s | batch %s | %s per call (ms) %s | ratios %s" % (
        name, sizes, batches, COUNTS, ", ".join("%.3f" % (t * 1000) for t in first), ", ".join("%.2f" % r for r in r1))
    if r2 is not None:
        line += " | second %s ms, ratios %s" % (", ".join("%.3f" % (t * 1000) for t in second), ", ".join("%.2f" % r for r in r2))
    line += " | %s" % ("REJECTED" if rejected else "within %g" % BOUND)
    _report(line)
    return {"name": name, "sizes": sizes, "batches": batches, "first": first, "ratios": r1, "second": second,
            "second_ratios": r2, "rejected": rejected, "line": line}


def assert_doubling(name, n, make):
    r = measure_doubling(name, n, make)
    assert not r["rejected"], r["line"]
    return r
