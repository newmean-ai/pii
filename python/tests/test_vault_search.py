"""The thresholds of the 1.7.3 search (EQ4 of the release standard)
and its failure points (EQ8). Each threshold has a case below it, above it and across it:

  - Vault.find searches through its index when the vault holds at least _GRAM_VALUES (16) values and the text is at
    most _GRAM_TEXT (4,096) characters or the vault holds at least _INDEX_VALUES (16 with the walk of the index in C,
    512 without it); otherwise value by value
  - 32 characters: a spelling stops in the index's trie and is confirmed where its first 32 characters stand
  - a long spelling at few places is confirmed one place at a time, at many places by one pass over the text
  - the memo of find keeps the last 8 texts (_MEMO_MAX), for one version of the vault
  - the vault grows between two searches of one text
  - one walk of the white-space reading; a spelling with other white space or white space at an end in a trie of its
    own, walked in the reading as written

EQ8: a search whose index walk fails makes the middleware call fail, and nothing is sent.
"""
from __future__ import annotations

import pytest

from newmean_pii import Vault, _vault


def hits(v, text, variants=False):
    return [(h.start, h.end, h.value) for h in v.find(text, variants=variants)]


def letters(n, start=0):
    return "".join(chr(97 + (i + start) % 26) for i in range(n))


def each_value(v, text, variants=False):
    """find forced to look for each value in turn (the search of 1.7.2)."""
    kept = (_vault._GRAM_VALUES, _vault._INDEX_VALUES)
    try:
        _vault._GRAM_VALUES, _vault._INDEX_VALUES = 10**9, 10**9
        return hits(v, text, variants)
    finally:
        _vault._GRAM_VALUES, _vault._INDEX_VALUES = kept


def held(n, extra=()):
    v = Vault()
    for i in range(n):
        v.tag("PERSON", "Name%d Last%d" % (i, i))
    for label, value in extra:
        v.tag(label, value)
    return v


KNOWN = [("PERSON", "Kim Minsu"), ("EMAIL", "kim@example.com"), ("ADDRESS", "12 Main St\nSeoul"), ("PHONE", "821023456789"),
         ("PERSON", "José García"), ("ID_NUMBER", " AB-12 "), ("PERSON", "Weiss")]
LINE = "Kim Minsu wrote KIM@EXAMPLE.COM from 12 Main St, Seoul (8.21023456789e11), José García, x AB-12 y, WEISS. "


@pytest.mark.parametrize("values", [15, 16, 17, 511, 512, 513])
@pytest.mark.parametrize("length", [4095, 4096, 4097])
def test_index_or_value_by_value_at_the_thresholds(values, length):
    v = held(values - len(KNOWN), KNOWN)
    text = (LINE * (length // len(LINE) + 1))[:length]
    for variants in (False, True):
        assert hits(v, text, variants) == each_value(v, text, variants), (values, length, variants)


@pytest.mark.parametrize("values", [15, 16, 17, 64, 511, 512])
@pytest.mark.parametrize("length", [4097, 70_000])
def test_which_path_a_long_text_takes(values, length, monkeypatch):
    """With the walk of the index in C, a text over 4,096 characters goes through the index from 16 values on (before,
    from 512: value by value, 1 MiB with 500 values took up to 6.5 s); with 15 values, and without the walk in C below
    512 values, value by value. The hits are those of value by value either way (the test above and EQ3)."""
    v = held(values - len(KNOWN), KNOWN)
    text = (LINE * (length // len(LINE) + 1))[:length]
    want = each_value(v, text, True)
    calls = []
    real = _vault._each_value

    def counted(*a, **k):
        calls.append(1)
        return real(*a, **k)

    monkeypatch.setattr(_vault, "_each_value", counted)
    assert hits(v, text, True) == want
    native = _vault._NATIVE_TRIE is not None
    by_index = values >= 16 and (native or values >= 512)
    assert (not calls) == by_index, (values, length, native, len(calls))


@pytest.mark.parametrize("n", [31, 32, 33, 64])
def test_a_value_of_n_characters_as_written_in_capitals_and_caseless(n):
    word = letters(n)
    name = "A" + letters(n - 4, 3) + " Cd"
    v = held(20, [("ID_NUMBER", word), ("PERSON", name)])
    text = "x %s y %s z %s w" % (word, word.upper(), name.lower())
    assert hits(v, text) == [(2, 2 + n, word), (5 + n, 5 + 2 * n, word), (8 + 2 * n, 8 + 3 * n, name)]
    assert hits(v, text) == each_value(v, text)


def test_a_value_of_33_whose_first_32_are_another_value():
    short = letters(32)
    long = short + "q"
    v = held(20, [("ID_NUMBER", short), ("ID_NUMBER", long)])
    assert hits(v, "a %s b %s c" % (long, short)) == [(2, 35, long), (38, 70, short)]


def test_across_a_long_value_cut_at_the_end_of_the_text():
    long = letters(40)
    v = held(20, [("ID_NUMBER", long), ("ID_NUMBER", long[:33])])
    assert hits(v, "a " + long[:39]) == []
    assert hits(v, "a " + long[:33]) == [(2, 35, long[:33])]


def test_a_long_value_that_repeats_itself_at_few_places_and_at_many():
    value = " ".join(["ha"] * 20)
    v = held(20, [("PERSON", value)])
    assert hits(v, "so %s end" % value) == [(3, 3 + len(value), value)]
    for times in (20, 21, 40, 400):
        run = " ".join(["ha"] * times)
        assert hits(v, "so %s end" % run) == [(3, 3 + len(run), run)], times
        assert hits(v, "so %s end" % run) == each_value(v, "so %s end" % run)


@pytest.mark.parametrize("k", [7, 8, 9])
def test_the_memo_of_the_last_8_texts(k):
    v = held(20, [("PERSON", "Kim Minsu")])
    texts = ["%d Kim Minsu and KIM MINSU %d" % (i, i) for i in range(k)]
    first = [hits(v, t, True) for t in texts]
    assert hits(v, texts[0], True) == first[0] == hits(held(20, [("PERSON", "Kim Minsu")]), texts[0], True)


def test_texts_longer_than_the_memo_holds_together():
    """Texts longer than the memo keeps together (64 Ki characters), searched in turn and again: the same hits as a new
    vault (the memo only saves work)."""
    v = held(20, [("PERSON", "Kim Minsu")])
    texts = ["%d Kim Minsu %s KIM MINSU %d" % (i, "x " * (n >> 1), i) for i, n in enumerate([30000, 40000, 70000, 10])]
    first = [hits(v, t, True) for t in texts]
    for i, t in enumerate(texts):
        assert hits(v, t, True) == first[i] == hits(held(20, [("PERSON", "Kim Minsu")]), t, True)


def test_a_value_added_between_two_searches_of_one_text():
    v = held(20, [("PERSON", "Kim Minsu")])
    text = "Kim Minsu met Lee Jisoo"
    assert [h[2] for h in hits(v, text)] == ["Kim Minsu"]
    v.tag("PERSON", "Lee Jisoo")
    assert [h[2] for h in hits(v, text)] == ["Kim Minsu", "Lee Jisoo"]
    v.clear()
    assert hits(v, text) == []


def test_white_space_of_every_kind_and_at_the_ends():
    v = held(20, [("PERSON", "Kim Minsu"), ("ADDRESS", "12 Main St\nSeoul"), ("ID_NUMBER", " AB-12 "), ("PERSON", "Lee\tJisoo"), ("PERSON", "Park  Hana")])
    text = "Kim Minsu, Kim\nMinsu, 12 Main St\nSeoul, 12 Main St, Seoul, x AB-12 y, Lee\tJisoo, Lee Jisoo, Park  Hana, Park\nHana"
    for variants in (False, True):
        assert hits(v, text, variants) == each_value(v, text, variants)
    assert (60, 67, " AB-12 ") in hits(v, text)


def test_a_failed_walk_of_the_index_fails_the_call_and_nothing_is_sent():
    pytest.importorskip("langchain")
    from langchain.agents.middleware.types import ModelRequest, ModelResponse
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage, HumanMessage

    from newmean_pii.langchain import pii_middleware

    class Nothing:
        sensitivity = 0.0

        def detect(self, text):
            return []

    vault = held(20, [("PERSON", "Kim Minsu")])
    mw = pii_middleware(Nothing(), vault=vault)
    calls = []

    def handler(req):
        calls.append(req)
        return ModelResponse(result=[AIMessage("ok")])

    request = ModelRequest(model=GenericFakeChatModel(messages=iter([])), messages=[HumanMessage("Kim Minsu")])
    _vault._FAIL_NEXT.append("the search index could not be walked (test)")
    try:
        with pytest.raises(RuntimeError, match="could not be walked"):
            mw.wrap_model_call(request, handler)
    finally:
        _vault._FAIL_NEXT.clear()
    assert calls == []


# ---- the quick answers of the edge tests (B4, Python b1-nested-vm after G ea2c4e6): the same answers as before


def _joined_to_number_before(text, start, end, v):
    """joined_to_number as it was before its quick answer (1.7.3 G ea2c4e6), for the comparison below."""
    first, last = v[0], v[-1]
    number = _vault._SIGNED_NUMBER.fullmatch(v) is not None
    before = text[start - 1] if start > 0 else ""
    second = text[start - 2] if start > 1 else ""
    third = text[start - 3] if start > 2 else ""
    after = text[end : end + 1]
    n = _vault._is_number
    exponent_before = number and before in ("+", "-") and second in ("e", "E") and n(third)
    joined_before = (n(first) and ((before == "." and n(second)) or exponent_before)) or (
        number and first in ("+", "-") and n(v[1:2]) and before in ("e", "E") and n(second)
    )
    joined_after = n(last) and after == "." and n(text[end + 1 : end + 2])
    return joined_before or joined_after


def _widen_before(text, end):
    while end < len(text) and _vault._extends(text[end]):
        end += 1
    return end


def test_joined_to_number_quick_answer_is_the_same_answer():
    # values whose first or last character is ASCII or not, a sign, a digit, a number character outside ASCII
    # (superscript two, one half, an Arabic-Indic digit) or a letter; each in texts that join it to a number or not
    sup2, half, arabic1 = chr(0xB2), chr(0xBD), chr(0x661)
    values = ["Kim", "4524", "-4524", "+12", "12a", "a12", "x" + sup2, sup2 + "x", half + "b", "b" + half, arabic1 + "z",
              "z" + arabic1, "AB-12", "Minsu.", ".5", "e", "-", "+", "1", "Ünal", "김민수", "4e3", "1.5"]
    for v in values:
        for left in ["", "x", "1.", "9.", "1e+", "1e-", "1e", sup2 + ".", " ", "2", "a."]:
            for right in ["", "x", ".7", ". ", "." + sup2, ".", "7"]:
                text = left + v + right
                start, end = len(left), len(left) + len(v)
                assert _vault.joined_to_number(text, start, end, v) == _joined_to_number_before(text, start, end, v), (left, v, right)


def test_widen_quick_answer_is_the_same_answer():
    # every character below U+0300 and the first ones that join (a combining mark, a Hangul vowel, the zero width
    # joiner, a variation selector, an emoji modifier, a tag character)
    joiners = [chr(0x300), chr(0x36F), chr(0x1160), chr(0x200D), chr(0x200C), chr(0xFE0F), chr(0xFF9E), chr(0x1F3FB), chr(0xE0020)]
    for c in [chr(i) for i in range(0x300)] + joiners:
        for text in ["a" + c, "a" + c + c + "b", "a" + c + chr(0x301)]:
            assert _vault._widen(text, 1) == _widen_before(text, 1), (hex(ord(c)), text)
