"""Doubling tests of the paths of the 1.7.3 search (EQ9 of the release standard), with the doubling floor's helper (doubling.py): sizes n, 2n and 4n, at most 3 times per doubling.
They are written before the search changes and pass on the code of BASE172 too; each axis searches texts the vault has
not searched just before (nine texts in turn), so that a memo of the last searches cannot answer.

  text length            find (with variants) over a text with 2,000 known values, values in it every few words
  known values           find over one text, with more and more values held (64 of them in the text)
  long values            more and more known values longer than 32 characters held, 100 of them in one text
  a long value repeated  one long value that repeats itself, written again and again
  leaves of JSON data    the LangChain middleware on a tool result with more and more leaves, a value in one of eight
  readings shared        redact_readings on nested JSON whose readings repeat known values, and on records where
                         every reading puts the places it left out back (since 1.7.3, review S3)

Timing tests: the private release gate runs the *growth* files alone; PII_SKIP_TIMING=1 skips them.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from doubling import assert_doubling
from newmean_pii import Vault

pytestmark = pytest.mark.timing  # PII_SKIP_TIMING=1 skips every test of this file (conftest.py)

VOCAB = json.loads(Path(__file__).with_name("eq3_vocab.json").read_text("utf-8"))
NAMES = ["%s %s" % (f, l) for l in VOCAB["last"] + VOCAB["spare_last"] for f in VOCAB["first"]]
VALUES = NAMES + ["%s.%d@relay.example" % (VOCAB["words"][i % len(VOCAB["words"])], 1000 + i) for i in range(2000 - len(NAMES))]
WORDS = VOCAB["words"]
NINE = range(9)


def held(values):
    v = Vault()
    for x in values:
        v.tag("EMAIL" if "@" in x else "PERSON", x)
    return v


def prose(size, values, salt):
    """Prose of about size characters: ordinary words, a value of values every fifth word."""
    out = ["%d" % salt]
    n = len(out[0])
    j = 0
    while n < size:
        w = values[(j * 31) % len(values)] if j % 5 == 4 else WORDS[(j * 7 + salt) % len(WORDS)]
        out.append(w)
        n += len(w) + 1
        j += 1
    return " ".join(out)


def cycle(xs):
    xs = list(xs)
    k = [0]

    def nxt():
        k[0] += 1
        return xs[k[0] % len(xs)]
    return nxt


def test_search_text_length():
    vault = held(VALUES)

    def make(n):
        nxt = cycle(prose(n, VALUES, s) for s in NINE)
        return lambda: vault.find(nxt(), variants=True)

    assert_doubling("search text-length", 8_000, make)


def test_search_known_values():
    texts = [prose(16_000, VALUES[:64], s) for s in NINE]

    def make(n):
        vault = held(VALUES[:n])
        nxt = cycle(texts)
        return lambda: vault.find(nxt(), variants=True)

    assert_doubling("search known-values", 500, make)


def _long(i):
    return "%s %s %s %d" % (NAMES[i % len(NAMES)], NAMES[(i * 7 + 3) % len(NAMES)], NAMES[(i * 13 + 5) % len(NAMES)], i)


def test_search_long_values():
    in_text = [_long(i) for i in range(100)]
    texts = ["%d %s" % (s, " ".join("%s %s" % (WORDS[i % len(WORDS)], v) for i, v in enumerate(in_text))) for s in NINE]

    def make(n):
        vault = held([_long(i) for i in range(n)])
        nxt = cycle(texts)
        return lambda: vault.find(nxt(), variants=True)

    assert_doubling("search long-values", 200, make)


def test_search_long_value_repeated():
    value = " ".join(["ha"] * 24)
    vault = held([value])

    def make(n):
        nxt = cycle("%d %s end" % (s, " ".join([value] * n)) for s in NINE)
        return lambda: vault.find(nxt(), variants=True)

    assert_doubling("search long-repeated", 100, make)


def _middleware_parts():
    pytest.importorskip("langchain")
    from langchain.agents.middleware.types import ModelRequest, ModelResponse
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    from newmean_pii.langchain import pii_middleware

    return ModelRequest, ModelResponse, GenericFakeChatModel, AIMessage, HumanMessage, ToolMessage, pii_middleware


def test_search_rows_learned_in_the_call_first_and_later():
    """B5 (c), G13: a tool result whose rows' names the vault learns while it is read, on the first call (a new vault
    each time) and on a later one (the same vault, the names held)."""
    ModelRequest, ModelResponse, GenericFakeChatModel, AIMessage, HumanMessage, ToolMessage, pii_middleware = _middleware_parts()
    from newmean_pii import Span

    class Finder:
        sensitivity = 0.0

        def __init__(self, names):
            self.names = names

        def detect(self, text):
            out = []
            for v in self.names:
                i = text.find(v)
                while i >= 0:
                    out.append(Span(i, i + len(v), "PERSON", "model"))
                    i = text.find(v, i + len(v))
            return sorted(out, key=lambda s: s.start)

    def rows(n):
        return [{"id": 100000 + i, "note": "order %d" % i, "name": NAMES[i % len(NAMES)]} for i in range(n)]

    def request(n):
        messages = [HumanMessage("Look up the customers."), AIMessage("", tool_calls=[{"id": "c1", "name": "crm", "args": {}}]),
                    ToolMessage(content=rows(n), tool_call_id="c1")]
        return ModelRequest(model=GenericFakeChatModel(messages=iter([])), messages=messages)

    def handler(req):
        return ModelResponse(result=[AIMessage("ok")])

    def first(n):
        req, names = request(n), sorted({r["name"] for r in rows(n)})
        return lambda: pii_middleware(Finder(names), vault=Vault()).wrap_model_call(req, handler)

    def later(n):
        req, names = request(n), sorted({r["name"] for r in rows(n)})
        mw = pii_middleware(Finder(names), vault=Vault())
        return lambda: mw.wrap_model_call(req, handler)

    # 250, 500 and 1,000 rows, then 500, 1,000 and 2,000: every doubling from 250 to 2,000 (B5 (c)); the gate's step
    # b5-growth keeps the printed lines, which give the seconds for 2,000 rows
    for n in (250, 500):
        assert_doubling("search learned-rows first", n, first)
        assert_doubling("search learned-rows later", n, later)


def test_search_json_leaves_through_the_middleware():
    pytest.importorskip("langchain")
    from langchain.agents.middleware.types import ModelRequest, ModelResponse
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    from newmean_pii.langchain import pii_middleware

    class Nothing:
        sensitivity = 0.0

        def detect(self, text):
            return []

    vault = held(VALUES)
    mw = pii_middleware(Nothing(), vault=vault)

    def request(n, s):
        data = {}
        for i in range(n):
            data["k%d_%d" % (s, i)] = ("note for %s" % VALUES[i % len(VALUES)]) if i % 8 == 0 else "%s %d %d" % (WORDS[i % len(WORDS)], s, i)
        messages = [HumanMessage("Read the tool result."), AIMessage("", tool_calls=[{"id": "c1", "name": "tool", "args": {}}]),
                    ToolMessage(content=[data], tool_call_id="c1")]
        return ModelRequest(model=GenericFakeChatModel(messages=iter([])), messages=messages)

    def handler(req):
        return ModelResponse(result=[AIMessage("ok")])

    def make(n):
        nxt = cycle(request(n, s) for s in NINE)
        return lambda: mw.wrap_model_call(nxt(), handler)

    assert_doubling("search json-leaves", 250, make)


# The readings of one text searched once for each hit (1.7.3, review S3, EQ9): redact_readings on a document whose
# readings repeat its known values (JSON in a JSON string in a JSON string: most places of a reading are left out), and
# on one where every reading puts its places back (in each record two known values of two labels overlap across an
# escape). A new vault for each call (its few values cost the same at every size), so that nothing it learned or read
# before can answer.
def _nested_rows(n, salt):
    rows = [{"id": "R-%d-%d" % (salt, i), "name": NAMES[(i * 7 + salt) % len(NAMES)],
             "note": "met %s\nwith %s" % (NAMES[(i * 7 + salt) % len(NAMES)], NAMES[(i * 11 + salt + 1) % len(NAMES)])}
            for i in range(n)]
    return json.dumps({"payload": json.dumps({"doc": json.dumps({"rows": rows}, ensure_ascii=False)})})


def _staggered_rows(n, salt):
    return " ".join("%d.%d %%41lex Kim Lee wrote, %%41nn  Bob Lee too;" % (salt, i) for i in range(n))


@pytest.mark.parametrize("shape", ["repeated", "put-back"])
def test_search_readings_shared(shape):
    from newmean_pii._redactor import redact_readings

    names = NAMES[:40]
    if shape == "repeated":
        values = [("PERSON", x) for x in names]
        text_of = _nested_rows
    else:
        values = [("ORG", "Alex Kim"), ("PERSON", "Kim Lee"), ("PERSON", "Ann Bob"), ("ORG", "Bob Lee")]
        values += [("ID_NUMBER", "QX-%04d" % i) for i in range(20)]
        text_of = _staggered_rows

    def vault():
        v = Vault()
        for label, x in values:
            v.tag(label, x)
        return v

    def make(n):
        nxt = cycle(text_of(n, s) for s in NINE)
        return lambda: redact_readings(nxt(), [], vault())

    assert_doubling("search readings-shared %s" % shape, 40 if shape == "repeated" else 60, make)


# Few known values in a long text (1.7.3, after the run of G d415810): with 16 to 511 values a text over 4,096
# characters was searched value by value, and 1 MiB took up to 6.5 s through the middleware (2,000 values: 1.9 s at most).
# Through the middleware, 1 MiB of prose and of log lines, with each number of values below: every call is within the
# Python bound of B4 (2.0 s), and fewer values cost at most FEW_SLACK times what 2,000 cost (plus 50 ms for the clock).
FEW_COUNTS = (16, 64, 128, 256, 500, 511, 512, 1000, 2000)
FEW_BOUND_S = 2.0
FEW_SLACK = 1.5
MIB = 1_048_576


def _log_lines(size, values):
    """Log lines of about size characters: a time, a level and key=value pairs, a value in every second line."""
    out, n, i = [], 0, 0
    while n < size:
        who = values[(i * 31) % len(values)] if i % 2 == 0 else "service-%d" % (i % 97)
        line = "2026-12-01T10:%02d:%02d INFO user=%s action=%s id=%d" % (i // 60 % 60, i % 60, who, WORDS[i % len(WORDS)], i)
        out.append(line)
        n += len(line) + 1
        i += 1
    return "\n".join(out)


def _few_values_faults(times):
    """What one measurement breaks: the counts at or over the bound of FEW_BOUND_S, and the counts that cost more than
    FEW_SLACK times what 2,000 values cost plus 50 ms (both bounds as before KT19)."""
    over = {k: t for k, t in times.items() if t >= FEW_BOUND_S}
    slow = {k: t for k, t in times.items() if t > FEW_SLACK * times[2000] + 0.05}
    return over, slow


def _few_values_verdict(name, measure):
    """KT19 of the 1.7.3 release standard: the plan KT15 gave npm's doubling tests. measure() times every count of
    FEW_COUNTS once (2,000 among them) and returns {count: seconds}. When that measurement breaks a bound, every count
    is timed again, and the test is failed only when the second measurement breaks a bound too (any count, either
    bound; not only the same one). The bounds do not move. Returns (failure message or None, the printed line)."""
    first = measure()
    line = "few values %s | 1 MiB | values %s | median per call (s) %s" % (
        name, list(FEW_COUNTS), ", ".join("%.3f" % first[k] for k in FEW_COUNTS))
    over, slow = _few_values_faults(first)
    if not over and not slow:
        return None, line
    second = measure()
    line += " | second %s" % ", ".join("%.3f" % second[k] for k in FEW_COUNTS)
    over2, slow2 = _few_values_faults(second)
    if not over2 and not slow2:
        return None, line
    line += " | REJECTED"
    if over2:
        return "over the bound of %.1f s in both measurements: %s, then %s" % (FEW_BOUND_S, over or slow, over2), line
    return "fewer values cost more than %.1f times 2,000 values in both measurements (%.3f s, then %.3f s): %s, then %s" % (
        FEW_SLACK, first[2000], second[2000], slow or over, slow2), line


@pytest.mark.parametrize("shape", ["prose", "logs"])
def test_search_few_values_in_a_long_text(shape):
    import statistics
    import time

    ModelRequest, ModelResponse, GenericFakeChatModel, AIMessage, HumanMessage, ToolMessage, pii_middleware = _middleware_parts()

    class Nothing:
        sensitivity = 0.0

        def detect(self, text):
            return []

    def handler(req):
        return ModelResponse(result=[AIMessage("ok")])

    reqs = {}
    for k in FEW_COUNTS:
        values = VALUES[:k]
        text = prose(MIB, values, 1) if shape == "prose" else _log_lines(MIB, values)
        reqs[k] = (values, ModelRequest(model=GenericFakeChatModel(messages=iter([])), messages=[HumanMessage(text)]))

    def measure():
        times = {}
        for k in FEW_COUNTS:
            values, req = reqs[k]
            # a new vault and middleware for each call, made outside the clock (find keeps what it read of the last texts)
            fresh = [pii_middleware(Nothing(), vault=held(values)) for _ in range(4)]
            fresh[0].wrap_model_call(req, handler)  # the warm-up
            samples = []
            for mw in fresh[1:]:
                t0 = time.perf_counter()
                mw.wrap_model_call(req, handler)
                samples.append(time.perf_counter() - t0)
            times[k] = statistics.median(samples)
        return times

    failure, line = _few_values_verdict(shape, measure)
    print(line)
    assert failure is None, failure


# KT19: the verdict alone, on planted times (no clock): the bounds hold in both measurements, a fault of one
# measurement alone passes, and a measurement without a fault is not taken again.
def _planted(*measurements):
    taken = []

    def measure():
        taken.append(1)
        return dict(measurements[len(taken) - 1])

    return measure, taken


_EVEN = {k: 0.22 for k in FEW_COUNTS} | {2000: 0.20}
_FEW_SLOW = dict(_EVEN) | {16: 0.52, 511: 0.58}  # as the quick at 09f90cc read them against 2,000 values
_FEW_OVER = dict(_EVEN) | {64: 2.10}


def test_few_values_verdict_rejects_fewer_values_slow_in_both_measurements():
    measure, taken = _planted(_FEW_SLOW, _FEW_SLOW)
    failure, line = _few_values_verdict("planted", measure)
    assert len(taken) == 2 and failure and "in both measurements" in failure and line.endswith("| REJECTED"), (failure, line)


def test_few_values_verdict_rejects_a_slow_count_in_the_second_even_if_another_one():
    measure, taken = _planted(_FEW_SLOW, dict(_EVEN) | {1000: 0.40})
    failure, _ = _few_values_verdict("planted", measure)
    assert len(taken) == 2 and failure, failure


def test_few_values_verdict_rejects_over_the_bound_in_both_measurements():
    measure, taken = _planted(_FEW_OVER, _FEW_OVER)
    failure, _ = _few_values_verdict("planted", measure)
    assert len(taken) == 2 and failure and "over the bound of 2.0 s" in failure, failure


def test_few_values_verdict_passes_a_fault_of_one_measurement_alone():
    measure, taken = _planted(_FEW_SLOW, _EVEN)
    failure, line = _few_values_verdict("planted", measure)
    assert len(taken) == 2 and failure is None and "| second " in line and "REJECTED" not in line, (failure, line)


def test_few_values_verdict_takes_one_measurement_without_a_fault():
    measure, taken = _planted(_EVEN, _FEW_SLOW)
    failure, line = _few_values_verdict("planted", measure)
    assert len(taken) == 1 and failure is None and "second" not in line, (failure, line)
