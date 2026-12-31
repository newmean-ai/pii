"""Issue #5, span edges (the span-edge note): the shared fixed-span cases of
criterion 2 (span_edge_cases.json, run by all six packages), the plain entry points of rule R1 with a stand-in detector
(criterion 1: callback arguments, mask length, offsets, label and source) and the expected outputs of the note that do not
need a model. The snapping rules R2, R4 and R5 live in the C core: native/core/tests/snap_cases.json."""
import json
import os

import pytest

from newmean_pii import Span, Vault, apply_redaction
from newmean_pii._redactor import Redactor
from newmean_pii._vault import plain_spans, value_edges, value_spans

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = json.load(open(os.path.join(HERE, "span_edge_cases.json"), encoding="utf-8"))["cases"]


class Stub(Redactor):
    """A Redactor whose detector returns given spans (no model): the plain paths run as written."""

    def __init__(self, spans):
        self._sensitivity, self.regex, self.keep_emoji, self.whole_words, self.strict_short_names = 0.0, False, False, True, False
        self._spans = spans

    def detect(self, text):
        return list(self._spans)

    def detect_table(self, text, delimiter="auto", header=True, vote=True, context="none"):
        return list(self._spans)


def test_shared_cases_through_the_helpers():
    bad = []
    for c in CASES:
        span = Span(c["start"], c["end"], c["label"], c["source"])
        for mode, f in (("vault", value_spans), ("plain", plain_spans)):
            got = f(c["text"], [span])
            g = [got[0].start, got[0].end] if got else None
            if g != c[mode]:
                bad.append(f"{c['id']} {mode}: {g} want {c[mode]}")
        if not (c["label"] == "SECRET" or c["id"].startswith("hand/x1-")) and c["vault"] != c["plain"]:
            bad.append(f"{c['id']}: plain and vault differ")
    assert bad[:10] == []
    assert len(CASES) == 14000


def test_shared_cases_through_the_public_apis():
    bad = []
    for c in CASES:
        if c["source"] in ("vault", "table", "regex"):
            continue  # (helper level above)
        text, span = c["text"], Span(c["start"], c["end"], c["label"], c["source"])
        r = Stub([span])
        want = c["plain"]
        # tag mode, and the spans returned
        res = r.redact(text)
        wanted_spans = [] if want is None else [Span(want[0], want[1], c["label"], c["source"])]
        if res.spans != wanted_spans:
            bad.append(f"{c['id']} spans {res.spans}")
        # mask mode: one mask character per code point of the cleaned span
        masked = r.redact(text, "mask").text
        wm = text if want is None else text[: want[0]] + "*" * (want[1] - want[0]) + text[want[1]:]
        if masked != wm:
            bad.append(f"{c['id']} mask {masked!r}")
        # the callback gets the cleaned span and its text
        seen = []
        r.redact(text, replace=lambda s, orig: seen.append((s, orig)) or "<X>")
        if seen != [(s, text[s.start : s.end]) for s in wanted_spans]:
            bad.append(f"{c['id']} callback {seen}")
        # the vault learns the vault edges
        v = Vault()
        apply_redaction(text, [span], vault=v)
        learned = [e.value for e in v.entries()]
        marked = text[span.start : span.end]
        exp = ([marked] if marked.strip() else []) if c["source"] == "block" else ([] if c["vault"] is None else [text[c["vault"][0] : c["vault"][1]]])
        if learned != exp:
            bad.append(f"{c['id']} vault learned {learned}")
    assert bad[:10] == []


def test_redact_table_is_cleaned_too():
    text = "name,addr\nKim,12 Main St.\n"
    r = Stub([Span(14, 25, "ADDRESS", "model")])
    out = r.redact_table(text)
    assert out.text == "name,addr\nKim,[ADDRESS].\n"
    assert out.spans == [Span(14, 24, "ADDRESS", "model")]


def test_adapters_clean_once():
    # the LangChain pii_detector: its value, start and end are the cleaned span's
    from newmean_pii.langchain import pii_detector

    text = "He lives at 12 Main St."
    detect = pii_detector(Stub([Span(12, 23, "ADDRESS", "model")]))
    assert detect(text) == [{"type": "address", "value": "12 Main St", "start": 12, "end": 22}]
    # the Presidio recognizer (when Presidio is installed)
    presidio = pytest.importorskip("presidio_analyzer")
    assert presidio
    from newmean_pii.presidio import NewmeanPIIRecognizer

    rec = NewmeanPIIRecognizer(redactor=Stub([Span(8, 19, "DATE_OF_BIRTH", "model")]))
    got = rec.analyze("Born on 1990-01-02.")
    assert [(x.start, x.end) for x in got] == [(8, 18)]


def test_expected_outputs():
    # SECRET marked with its spaces: as marked (x2)
    text = 'pw: " hunter2 "'
    assert Stub([Span(5, 14, "SECRET", "model")]).redact(text).text == 'pw: "[SECRET]"'
    # split grapheme
    text = "!" + chr(0x301) + "Alice"
    r = Stub([Span(0, len(text), "PERSON", "model")])
    assert r.redact(text).text == "!" + chr(0x301) + "[PERSON]"
    v = Vault()
    assert apply_redaction(text, [Span(0, len(text), "PERSON", "model")], vault=v) == "!" + chr(0x301) + "[PERSON_1]"
    assert [e.value for e in v.entries()] == ["Alice"]
    # explicit spans: as given
    assert apply_redaction("x 1998.", [Span(2, 7, "DATE_OF_BIRTH", "model")]) == "x [DATE_OF_BIRTH]"
    # short value: the short fallback
    text = "I met Al."
    assert Stub([Span(6, 9, "PERSON", "model")]).redact(text).text == "I met [PERSON]"
    v = Vault()
    assert apply_redaction(text, [Span(6, 9, "PERSON", "model")], vault=v) == "I met [PERSON_1]"
    assert [e.value for e in v.entries()] == ["Al."]
    # CRLF
    text = "Kim\r\nLee"
    assert Stub([Span(0, 5, "PERSON", "model")]).redact(text).text == "[PERSON]\r\nLee"
    v = Vault()
    apply_redaction(text, [Span(0, 5, "PERSON", "model")], vault=v)
    assert [e.value for e in v.entries()] == ["Kim"]
    # x1: the time stays in the plain paths; the vault cuts at the date
    text = "Born 1990-01-02T00:00."
    assert Stub([Span(5, 22, "DATE_OF_BIRTH", "model")]).redact(text).text == "Born [DATE_OF_BIRTH]."
    assert value_edges(text, 5, 22, "DATE_OF_BIRTH") == (5, 15)


TEXTS = [
    "He lives at 12 Main St.", "The claim (CLM-IND-98271) was filed.", "Born on 1990-01-02.", "Kim's car. Kim" + chr(0x2019) + "s car.",
    "Call Maria Lopez at 010-1234-5678.", "Email kim@example.com, please.", "My password is hunter2!", "I met Al.",
]


def test_entry_points_with_a_model(nano):
    """Criterion 1 with a real model: redact, redact_table, replace and mask mode give, mask and pass the cleaned spans;
    the LangChain pii_detector reports them."""
    from newmean_pii.langchain import pii_detector

    detect = pii_detector(nano)
    for text in TEXTS:
        found = nano.detect(text)
        out = nano.redact(text)
        assert out.spans == plain_spans(text, found), text
        assert plain_spans(text, out.spans) == out.spans, text
        assert out.text == apply_redaction(text, out.spans), text
        seen = []
        nano.redact(text, replace=lambda s, orig: seen.append((s, orig)) or "<X>")
        assert seen == [(s, text[s.start : s.end]) for s in out.spans], text
        masked = nano.redact(text, "mask").text
        assert masked.count("*") == sum(s.end - s.start for s in out.spans) + text.count("*"), text
        assert [(d["start"], d["end"]) for d in detect(text)] == [(s.start, s.end) for s in out.spans], text
    csv = "name,address\nKim Minsu,12 Main St.\nLee Jiwon,3 Oak Ave.\n"
    t = nano.redact_table(csv)
    assert t.spans == plain_spans(csv, nano.detect_table(csv))
    assert t.text == apply_redaction(csv, t.spans)


def test_mask_documents_uses_the_plain_path():
    pytest.importorskip("langchain_core")
    from langchain_core.documents import Document

    from newmean_pii.langchain import mask_documents

    text = "He lives at 12 Main St."
    stub = Stub([Span(12, 23, "ADDRESS", "model")])
    docs = mask_documents([Document(page_content=text)], stub)
    assert docs[0].page_content == "He lives at [ADDRESS]."
