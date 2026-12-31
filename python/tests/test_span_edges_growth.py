"""Doubling tests of the span-edge cleaner (criterion 6 of the span-edge note (issue #5)): the
time at sizes n, 2n and 4n, each the fastest of five runs; a doubling that costs more than three times as much fails.
  - long spans: n unpaired brackets before a name that ends in n combining marks; white space and punctuation at both
    edges (value_edges, vault and plain)
  - many spans: n names with a full stop, each a span (plain_spans)
The snapping rules (R2, R4, R5) are timed in the C core's tests and in js/test/span-edges-growth.test.ts."""
import time

import pytest

from newmean_pii import Span
from newmean_pii._vault import plain_spans, value_edges

LIMIT = 3


def fastest(f):
    best = float("inf")
    for _ in range(5):
        t0 = time.perf_counter()
        f()
        best = min(best, time.perf_counter() - t0)
    return best


def grows(name, n, make):
    make(n)()
    times = [fastest(make(k)) for k in (n, 2 * n, 4 * n)]
    ratios = [times[1] / times[0], times[2] / times[1]]
    line = f"{name}: n {n}/{2 * n}/{4 * n}, ms {'/'.join(f'{t * 1000:.2f}' for t in times)}, ratios {' '.join(f'{r:.2f}' for r in ratios)}"
    print(line)
    assert all(r <= LIMIT for r in ratios), line


@pytest.mark.timing
def test_long_spans():
    def brackets(n):
        text = "(" * n + "Alice" + chr(0x301) * n
        return lambda: (value_edges(text, 0, len(text), "PERSON"), value_edges(text, 0, len(text), "PERSON", True))

    def both(n):
        text = " ." * n + "Alice" + ". " * n
        return lambda: value_edges(text, 0, len(text), "PERSON")

    grows("long span, unpaired brackets and a long cluster", 20000, brackets)
    grows("long span, white space and punctuation at both edges", 20000, both)


@pytest.mark.timing
def test_many_spans():
    def many(n):
        text = " ".join(["Kim Minsu." for _ in range(n)])
        spans = [Span(i * 11, i * 11 + 10, "PERSON", "model") for i in range(n)]
        return lambda: plain_spans(text, spans)

    grows("many spans with a full stop", 4000, many)
