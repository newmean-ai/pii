"""The readings of one text searched once for each hit (1.7.3).

redact_readings searches every reading of a text for the vault's known values. Since 1.7.3 a reading leaves out a place
whose hit an earlier reading already kept at the same place of the text (Vault._find_reading), and puts the places back
as find would take them where one touches another hit. Each case below pins what 1.7.2 gives (recorded on BASE172, the
commit public 1.7.2 was built from) and checks which way the new search went, so the case tests the path it names: the
cases of the design, the eight cases that each fail when one guard is dropped, find's memo after the readings, the
thresholds of the search, a failed walk, and 2,000 generated cases (readings_cases.py).
"""
import hashlib
import json
from pathlib import Path

import pytest

from newmean_pii import Vault
from newmean_pii import _vault as V
from newmean_pii._redactor import redact_readings
from newmean_pii._vault import _ascii_lower

BS = chr(92)
JOSE = "Jose" + chr(0x301) + " Park"
NAMED = [
    ("[PERSON_1]", "PERSON", "Kim Minsu"),
    ("[PERSON_2]", "PERSON", "Minsu Lee"),
    ("[PERSON_3]", "PERSON", "Lee Jiwoo"),
    ("[PERSON_4]", "PERSON", JOSE),
    ("[ZIP_1]", "ZIP", "4524"),
]


def _vault() -> Vault:
    v = Vault()
    # (sixteen values and more: find walks the search index, the path that leaves places out)
    for i in range(20):
        v.tag("ID_NUMBER", "QX-%04d-%02d" % (7301 + i * 37, i))
    for _tag, label, value in NAMED:
        v.tag(label, value)
    return v


@pytest.fixture
def calls(monkeypatch):
    """How Vault._find_reading went in one case: hits given, None (find ran), places left out, and readings where a
    place left out touched another hit and the places were put back (taken as take takes them)."""
    got = {"given": 0, "fell_back": 0, "left_out": 0, "put_back": 0}
    inner = Vault._find_reading
    touches = V._touches

    def counted(self, text, loose, skip):
        out = inner(self, text, loose, skip)
        got["given" if out is not None else "fell_back"] += 1
        if out is not None:
            got["left_out"] += len(skip[2])
        return out

    def counted_touches(left_out, ranges):
        hit = touches(left_out, ranges)
        got["put_back"] += hit
        return hit

    monkeypatch.setattr(Vault, "_find_reading", counted)
    monkeypatch.setattr(V, "_touches", counted_touches)
    return got


# (case, text, the masked text and placeholders 1.7.2 gives, the values the vault holds after it beyond _vault's)
CASES = [
    (
        # a repeat next to a separator that is not plain ("_", ".", a letter) is searched as before
        "not_plain_separator",
        "Kim Minsu wrote" + BS + "n_Kim Minsu_ x.Kim Minsu.y Kim Minsuz %20 Kim Minsu.",
        "[PERSON_1] wrote" + BS + "n_Kim Minsu_ x.[PERSON_1].y Kim Minsuz %20 [PERSON_1].",
        ["[PERSON_1]", "[PERSON_1]", "[PERSON_1]"],
        [],
    ),
    (
        # a repeat that a longer value overlaps in one reading only ("Minsu Lee" across %20): the places left out there
        # are put back
        "overlap_in_reading",
        "Kim Minsu%20Lee and Kim Minsu " + BS + "n done",
        "[PERSON_5] and [PERSON_1] " + BS + "n done",
        ["[PERSON_5]", "[PERSON_1]"],
        [("[PERSON_5]", "PERSON", "Kim Minsu Lee")],
    ),
    (
        # a reading with a map of its own (a combining mark) leaves nothing out
        "reading_with_map",
        JOSE + "%20met " + JOSE + " " + BS + "n Kim Minsu",
        "[PERSON_4]%20met [PERSON_4] " + BS + "n [PERSON_1]",
        ["[PERSON_4]", "[PERSON_4]", "[PERSON_1]"],
        [],
    ),
    (
        # a number joined to a longer one in another reading ("4524%2E7" is "4524.7"): joined drops it, and a later
        # reading leaves it out
        "joined_number",
        "zip 4524%2E7 and 4524 " + BS + "n 4524, also 4524%20end",
        "zip 4524%2E7 and [ZIP_1] " + BS + "n [ZIP_1], also [ZIP_1]%20end",
        ["[ZIP_1]", "[ZIP_1]", "[ZIP_1]"],
        [],
    ),
    (
        # a value only one reading holds ("Lee%20Jiwoo") is found there
        "one_reading_only",
        "Lee%20Jiwoo met Kim Minsu " + BS + "n Kim Minsu and Lee Jiwoo",
        "[PERSON_3] met [PERSON_1] " + BS + "n [PERSON_1] and [PERSON_3]",
        ["[PERSON_3]", "[PERSON_1]", "[PERSON_1]", "[PERSON_3]"],
        [],
    ),
]


@pytest.mark.parametrize("name,text,out,tags,learned", CASES, ids=[c[0] for c in CASES])
def test_readings_shared_as_172(calls, name, text, out, tags, learned):
    v = _vault()
    assert redact_readings(text, [], v) == (out, tags)
    held = [(e["tag"], e["label"], e["value"]) for e in v.to_json()["entries"][20:]]
    assert held == NAMED + learned
    # the path each case is about
    assert calls["given"] > 0
    if name == "overlap_in_reading":
        assert calls["put_back"] > 0
    elif name == "reading_with_map":
        assert calls["left_out"] == 0 and calls["fell_back"] == 0
    else:
        assert calls["left_out"] > 0 and calls["fell_back"] == 0 and calls["put_back"] == 0


# The eight cases of the independent review of the design (its section 3): each one fails when one guard of the places
# left out is dropped. 1 to 5: a place is left out only between plain separators (another character after the value in
# one reading moves the hit's end, _widen, so the wider hit masks the escape too); 6 and 7: a place left out that
# touches another hit is put back (find merges the two with the first one's label, as 1.7.2 does); 8: produced starts
# empty every round (the second round, after the vault learned "Alex Kim Lee", applies the readings' hits again, also in
# a second part of the text). Percent escapes, not JSON's: the through reading would find the JSON ones first. Each pins
# 1.7.2's output (recorded on BASE172), with 20 values before the case's own so that find walks the search index.
GUARDS = [
    # (case, the case's values, text, loose, the masked text and placeholders, entries learned, the path)
    ("zwj_after", [("PERSON", "Kim Minsu")], "a Kim Minsu%E2%80%8D b", False,
     "a [PERSON_1] b", ["[PERSON_1]"], [], "none_left_out"),
    ("zwj_after_loose", [("PERSON", "Kim Minsu")], "a Kim Minsu%E2%80%8D b", True,
     "a [PERSON_1] b", ["[PERSON_1]"], [], "none_left_out"),
    ("variation_selector_after_hangul", [("PERSON", chr(0xAE40) + chr(0xBBFC) + chr(0xC218))],
     chr(0xC774) + chr(0xB984) + ": " + chr(0xAE40) + chr(0xBBFC) + chr(0xC218) + "%EF%B8%8F, ok", False,
     chr(0xC774) + chr(0xB984) + ": [PERSON_1], ok", ["[PERSON_1]"], [], "none_left_out"),
    ("combining_mark_after_a_dot", [("ORG", "Tiffany & Co.")], "at Tiffany & Co.%CC%81 today", False,
     "at [ORG_1] today", ["[ORG_1]"], [], "none_left_out"),
    ("emoji_modifier_after", [("PERSON", "Kim Minsu")], "a Kim Minsu%F0%9F%8F%BB b", False,
     "a [PERSON_1] b", ["[PERSON_1]"], [], "none_left_out"),
    ("staggered_two_labels", [("ORG", "Alex Kim"), ("PERSON", "Kim Lee")], "%41lex Kim Lee", False,
     "[ORG_2]", ["[ORG_2]"], [("[ORG_2]", "ORG", "Alex Kim Lee")], "put_back"),
    ("staggered_spaced", [("PERSON", "Ann Bob"), ("ORG", "Bob Lee")], "%41nn  Bob Lee", False,
     "[PERSON_2]", ["[PERSON_2]"], [("[PERSON_2]", "PERSON", "Ann  Bob Lee")], "put_back"),
    ("two_rounds_two_parts", [("PERSON", "Park Jiho"), ("ORG", "Alex Kim"), ("PERSON", "Kim Lee")],
     "%41lex Kim Lee, " + "word " * 900 + "Park%20Jiho ok", False,
     "[ORG_2], " + "word " * 900 + "[PERSON_1] ok", ["[ORG_2]", "[PERSON_1]"], [("[ORG_2]", "ORG", "Alex Kim Lee")], "put_back"),
]
FILLERS = [("ID_NUMBER", "QX-%04d-%02d" % (7301 + i * 37, i)) for i in range(20)]


def _held(values) -> Vault:
    v = Vault()
    for label, value in values:
        v.tag(label, value)
    return v


@pytest.mark.parametrize("name,values,text,loose,out,tags,learned,path", GUARDS, ids=[g[0] for g in GUARDS])
def test_each_guard_of_the_places_left_out(calls, name, values, text, loose, out, tags, learned, path):
    v = _held(FILLERS + values)
    assert redact_readings(text, [], v, loose=loose) == (out, tags)
    held = [(e["tag"], e["label"], e["value"]) for e in v.to_json()["entries"][len(FILLERS):]]
    assert held == [(v.tag(label, value), label, value) for label, value in values] + learned
    assert calls["given"] > 0
    if path == "none_left_out":
        assert calls["left_out"] == 0 and calls["put_back"] == 0
    else:
        assert calls["put_back"] > 0


def _fresh(v: Vault) -> Vault:
    """A new vault with v's values, in the same order (nothing searched yet)."""
    return _held([(e["label"], e["value"]) for e in v.to_json()["entries"]])


def test_find_after_the_readings_is_find_of_a_new_vault():
    # find keeps what it read of the last texts (a memo); Vault._find_reading leaves places out without writing that
    # memo, so find after redact_readings, on the text and on each of its readings, is what a new vault finds
    runs = [(_vault, c[1], False) for c in CASES]
    runs += [(lambda g=g: _held(FILLERS + g[1]), g[2], g[3]) for g in GUARDS]
    for make, text, loose in runs:
        v = make()
        redact_readings(text, [], v, loose=loose)
        w = _fresh(v)
        for r in [text] + [x[0] for x in V.escaped_readings(text, v._reach())][:40]:
            for kw in ({"variants": True}, {}, {"loose": True, "variants": True}):
                assert v.find(r, **kw) == w.find(r, **kw), (text[:40], r[:40], kw)


# The thresholds of the search (EQ4 of the release standard): find, and with it Vault._find_reading, walks the search
# index for 16 values and more (_GRAM_VALUES), for a text over 4,096 characters (_GRAM_TEXT) only from _INDEX_VALUES
# values on: 16 with the walk in C, 512 without it. _find_reading gives None (find runs) where find would not walk the
# index; the output is the same either way (the oracle: find on every reading, as before 1.7.3).
def _reading(v: Vault, text: str):
    return v._find_reading(text, False, (list(range(len(text) + 1)), set(), []))


def _oracle(monkeypatch, run):
    with monkeypatch.context() as m:
        m.setattr(Vault, "_find_reading", lambda self, text, loose, skip: None)
        return run()


@pytest.mark.parametrize(
    "index_values,values,length,walks",
    [
        (16, 15, 200, False), (16, 16, 200, True), (16, 17, 200, True),  # with the walk in C
        (16, 15, 5000, False), (16, 16, 5000, True), (16, 17, 5000, True),
        (512, 511, 5000, False), (512, 512, 5000, True), (512, 513, 5000, True),  # without it
        (512, 20, 4095, True), (512, 20, 4096, True), (512, 20, 4097, False),
    ],
)
def test_the_thresholds_of_the_search(monkeypatch, index_values, values, length, walks):
    monkeypatch.setattr(V, "_INDEX_VALUES", index_values)
    names = [("ID_NUMBER", "QX-%05d" % i) for i in range(values - 2)] + [("PERSON", "Kim Minsu"), ("PERSON", "Lee Jiwoo")]
    reading = ("Kim Minsu met Lee Jiwoo " + "y" * length)[:length]
    assert (_reading(_held(names), reading) is not None) == walks
    assert V._walks_index(values, length) == walks
    # find writes the same test out: it walks the search index exactly when _walks_index says so
    read = V._Search.read
    walked = []

    def counted(self, t):
        walked.append(len(t))
        return read(self, t)

    monkeypatch.setattr(V._Search, "read", counted)
    _held(names).find(reading, variants=True)
    monkeypatch.setattr(V._Search, "read", read)
    assert (length in walked) == walks
    # a text whose readings stand on both sides of the length
    text = "Kim%20Minsu met Lee Jiwoo, " + "word " * ((length - 60) // 5) + "Kim Minsu " + BS + "n Lee%20Jiwoo."
    v = _held(names)
    got = redact_readings(text, [], v)
    w = _held(names)
    assert got == _oracle(monkeypatch, lambda: redact_readings(text, [], w))
    assert v.to_json() == w.to_json()


def test_a_failed_later_walk_fails_the_call_and_nothing_is_sent(monkeypatch):
    # (EQ8) a walk of the search index that fails in a reading after the first fails the call, and the model is called
    # with nothing
    pytest.importorskip("langchain")
    from langchain.agents.middleware.types import ModelRequest, ModelResponse
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage, HumanMessage

    from newmean_pii.langchain import pii_middleware

    class Nothing:
        sensitivity = 0.0

        def detect(self, text):
            return []

    text = "Kim%20Minsu wrote " + BS + "n to Kim Minsu: Kim+Minsu, Lee Jiwoo%2C Kim Minsu"
    walks = [0]
    fail_at = [0]
    inner = V._Trie.places

    def places(self, t, limit):
        walks[0] += 1
        if walks[0] == fail_at[0]:
            raise RuntimeError("the search index could not be walked (test)")
        return inner(self, t, limit)

    monkeypatch.setattr(V._Trie, "places", places)

    def call():
        calls = []

        def handler(req):
            calls.append(req)
            return ModelResponse(result=[AIMessage("ok")])

        mw = pii_middleware(Nothing(), vault=_held(FILLERS + [("PERSON", "Kim Minsu"), ("PERSON", "Lee Jiwoo")]))
        request = ModelRequest(model=GenericFakeChatModel(messages=iter([])), messages=[HumanMessage(text)])
        walks[0] = 0
        try:
            mw.wrap_model_call(request, handler)
        except RuntimeError as e:
            assert "could not be walked" in str(e)
            return calls, True
        return calls, False

    calls_ok, failed = call()
    total = walks[0]
    assert not failed and len(calls_ok) == 1 and total >= 4
    for k in range(2, total + 1):
        fail_at[0] = k
        sent, failed = call()
        assert failed and sent == [], k


def test_a_reading_with_lone_surrogates():
    # a reading of escapes that stand for half a surrogate pair: the lower case through bytes keeps them (surrogatepass)
    v = _held(FILLERS + [("USERNAME", "kim_minsu"), ("PERSON", "Kim Minsu")])
    text = "KIM_MINSU " + BS + "ud83d KIM MINSU%20" + BS + "udc00 Kim%5FMinsu"
    assert redact_readings(text, [], v) == (
        "[USERNAME_1] " + BS + "ud83d [PERSON_1]%20" + BS + "udc00 [USERNAME_1]", ["[USERNAME_1]", "[PERSON_1]", "[USERNAME_1]"])


# Generated cases (review S4): readings_cases.py writes, with a fixed seed, vaults and texts where the same value stands
# at the same place of the text in several readings and something touches it in one reading only; what they give (the
# text sent, the placeholders, the vault after each call) has the digest recorded on BASE172. The cases are also written
# out, one a line, in readings_cases.jsonl, whose first line holds the seed and the digests; npm runs the same file
# (js/test/vault-readings.test.ts) against its own digest recorded on BASE172. Seed 1740 holds a case that G 3dcca1e
# gave wrong in both packages (a range merged over escapes that reached its neighbour, KT17 section 6).
CASES_FILE = Path(__file__).with_name("readings_cases.jsonl")

# The cases the span-edge fix of issue #5 (1.7.4) changes, by index (from 0), each with the digest of what it gives now
# (RC.digest of its result alone). Case 379: the found span '"}' + ZWJ + 'Mar' loses '"}' at its start, and since 1.7.4
# the ZWJ goes with the "}" it joins (rule R3: a cluster at an edge goes whole), so the vault learns "Mar", not ZWJ + "Mar",
# and the later ZWJ + "Mary-Jane, x\y" is the known "Mary-Jane, x\y" with the ZWJ before it. The same in npm. The other
# 1,999 cases give what BASE172 gives: RESULTS_WITHOUT_T6 is the digest of BASE172's results without these cases (made
# on internal 4d342a3, whose results for all 2,000 have the digest head["results_python"]).
T6_CASES = {379: "480627f1c8a16394cd5e7033f6c62c52a748f98ac0aadd656f78c2e9a47d2603"}
RESULTS_WITHOUT_T6 = "0d8f678c28d381e59f01d1b3b57631d4d90b9f2af5c5e70f04ad155e2aef5020"


def test_generated_cases_as_172(calls, monkeypatch):
    import readings_cases as RC

    head, *lines = CASES_FILE.read_text(encoding="ascii").splitlines()
    head = json.loads(head)
    cs = RC.cases(head["seed"], head["count"])
    # (the file is what the generator writes, on every Python from 3.9)
    assert [json.dumps(c, ensure_ascii=True, sort_keys=True) for c in cs] == lines
    assert RC.digest(cs) == head["cases"]
    assert hashlib.sha256("\n".join(lines).encode("ascii")).hexdigest() == head["lines"]
    got = [RC.run(c) for c in cs]
    rest = [g for i, g in enumerate(got) if i not in T6_CASES]
    if RC.digest(rest) != RESULTS_WITHOUT_T6:
        # (which cases differ from find on every reading, as before 1.7.3)
        want = _oracle(monkeypatch, lambda: [RC.run(c) for c in cs])
        differ = [i for i, (a, b) in enumerate(zip(got, want)) if a != b and i not in T6_CASES]
        raise AssertionError("not BASE172's digest; cases that differ from find on every reading: %s" % differ[:20])
    assert {i: RC.digest(got[i]) for i in T6_CASES} == T6_CASES
    learned = [e[2] for e in got[379][-1][2]]
    assert "Mar" in learned and chr(0x200D) + "Mar" not in learned
    assert chr(0x200D) + "[PERSON_2]" in got[379][-1][0]
    assert calls["left_out"] > 0 and calls["put_back"] > 0


def _nested_text() -> str:
    """A small b1-nested document: records of known values, as JSON inside a JSON string inside a JSON string, so most
    of it is read again through two levels of escapes (the shape of the B4 cell b1-nested-vm)."""
    people = ["Kim Minsu", "Lee Jiwoo", "Park Seoyeon", "Choi Junho", "Jung Hana", "Kang Doyun"]
    rows = []
    for i in range(120):
        rows.append(
            {
                "id": "QX-%04d-%02d" % (7301 + (i % 20) * 37, i % 20),
                "name": people[i % len(people)],
                "note": "met %s at 4524 Main St\nfollow up with %s" % (people[i % len(people)], people[(i + 1) % len(people)]),
                "mail": "user%d@example.com" % (i % 7),
            }
        )
    inner = json.dumps({"rows": rows}, ensure_ascii=False)
    return json.dumps({"payload": json.dumps({"doc": inner})})


def test_nested_document_as_172(calls):
    # the reproduction case of the B4 cell b1-nested-vm, small: the masked text, the placeholders and the vault after it
    # are 1.7.2's (sha256 recorded on BASE172), and most readings leave places out
    v = _vault()
    for name in ["Park Seoyeon", "Choi Junho", "Jung Hana", "Kang Doyun"]:
        v.tag("PERSON", name)
    for i in range(7):
        v.tag("EMAIL", "user%d@example.com" % i)
    out, tags = redact_readings(_nested_text(), [], v)
    digest = hashlib.sha256(json.dumps([out, tags, v.to_json()], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    assert digest == NESTED_172
    assert calls["given"] > 0 and calls["left_out"] > 0


NESTED_172 = "59e3155c0e1f70fab58d0aed5603fb2fb3782fd6fd5bada4825148b836f5b439"


RWV_TEXT = "Alex Kim Lee wrote to Alex Kim and Kim Lee. Alex Kim Lee again, Kim Lee twice: Kim Lee."


@pytest.mark.parametrize(
    "text,found,out,spans,tags,learned,finds",
    [
        (
            # the first round learns "Alex Kim Lee" and "Alex Kim": the next round finds again (1.7.2 found three times)
            RWV_TEXT,
            [(0, 8)],
            "[PERSON_2] wrote to [PERSON_3] and [PERSON_1]. [PERSON_2] again, [PERSON_1] twice: [PERSON_1].",
            [(0, 12), (22, 30), (35, 42), (44, 56), (64, 71), (79, 86)],
            ["[PERSON_2]", "[PERSON_3]", "[PERSON_1]", "[PERSON_2]", "[PERSON_1]", "[PERSON_1]"],
            [("[PERSON_2]", "PERSON", "Alex Kim Lee"), ("[PERSON_3]", "PERSON", "Alex Kim")],
            2,
        ),
        (
            # nothing new (a held value, also in capitals): one find (1.7.2 found twice)
            "Kim Lee and Kim Lee and KIM LEE, then Kim Lee.",
            [],
            "[PERSON_1] and [PERSON_1] and [PERSON_1], then [PERSON_1].",
            [(0, 7), (12, 19), (24, 31), (38, 45)],
            ["[PERSON_1]"] * 4,
            [],
            1,
        ),
    ],
    ids=["learns_in_the_first_round", "nothing_new"],
)
def test_redact_with_vault_finds_again_only_after_a_change(monkeypatch, text, found, out, spans, tags, learned, finds):
    # a round of redact_with_vault reuses the hits while the vault's version is unchanged, and apply_vault asks
    # _tag_found once per value while it is; the output, spans, placeholders and vault are 1.7.2's (BASE172)
    from newmean_pii import Span
    from newmean_pii._redactor import redact_with_vault

    count = [0]
    inner = Vault.find

    def counted(self, *a, **k):
        count[0] += 1
        return inner(self, *a, **k)

    monkeypatch.setattr(Vault, "find", counted)
    v = Vault()
    for i in range(20):
        v.tag("ID_NUMBER", "QX-%04d-%02d" % (7301 + i * 37, i))
    v.tag("PERSON", "Kim Lee")
    got_out, got_spans, got_tags = redact_with_vault(text, [Span(a, b, "PERSON", "model") for a, b in found], v)
    assert got_out == out and got_tags == tags
    assert [(s.start, s.end, s.label, s.source) for s in got_spans] == [(a, b, "PERSON", "vault") for a, b in spans]
    held = [(e["tag"], e["label"], e["value"]) for e in v.to_json()["entries"][20:]]
    assert held == [("[PERSON_1]", "PERSON", "Kim Lee")] + learned
    assert count[0] == finds


def _used_up(*labels: str) -> Vault:
    # a vault state whose numbers are used up for each label and every family that goes on after it (a state made by
    # hand): _tag_found answers such a value by its label ("[PERSON]") and adds nothing
    counters = {}
    for fam in labels:
        for _ in range(V._FAMILY_STEPS + 1):
            counters[fam] = V._MAX_NUMBER
            fam = V._next_family(fam)
    return Vault({"entries": [], "counters": counters, "replays": []})


@pytest.mark.parametrize(
    "call,used_up,out,tags,learned",
    [
        (
            "apply_vault",
            ["PERSON"],
            "[PERSON] wrote. [ORG_1] signed.",
            ["[PERSON]", "[ORG_1]"],
            [("[ORG_1]", "ORG", "Dana Roe")],
        ),
        ("apply_vault", ["PERSON", "ORG"], "[PERSON] wrote. [ORG] signed.", ["[PERSON]", "[ORG]"], []),
        ("redact_readings", ["PERSON", "ORG"], "[PERSON] wrote. [ORG] signed.", ["[PERSON]", "[ORG]"], []),
    ],
    ids=["apply_vault_person_used_up", "apply_vault_both_used_up", "redact_readings_both_used_up"],
)
def test_one_value_under_two_labels_whose_numbers_are_used_up(call, used_up, out, tags, learned):
    # apply_vault keeps _tag_found's answers for a pass (since 1.7.3): by label and value, since the answer for a value
    # the vault cannot number is its label's. One value found as PERSON, then as ORG; the output, placeholders and vault
    # are 1.7.2's (BASE172)
    from newmean_pii import Span, apply_vault

    text = "Dana Roe wrote. Dana Roe signed."
    spans = [Span(0, 8, "PERSON", "model"), Span(16, 24, "ORG", "model")]
    v = _used_up(*used_up)
    if call == "apply_vault":
        got_out, got_tags = apply_vault(text, spans, v)
    else:
        got_out, got_tags = redact_readings(text, spans, v)[:2]
    assert got_out == out and list(got_tags) == tags
    assert [(e["tag"], e["label"], e["value"]) for e in v.to_json()["entries"]] == learned


def test_a_hit_applied_again_where_a_merged_value_took_its_place():
    # (1.7.3, after 054ab41: a reading's merge of the found '\"' and the known '"Kim"' takes the exact place of '"Kim"'
    # with a value the vault does not hold; 1.7.2 applies '"Kim"' again from the next reading and learns nothing more,
    # and so must 1.7.3: the output and the vault, byte for byte, are those of BASE172)
    from newmean_pii._types import Span

    v = Vault()
    v.tag("PERSON", '"Kim"')
    text = BS + "x9E" + BS + '"' + BS + BS + '"Kim' + BS + '"'
    view = V.json_escapes_view(text)
    got = redact_readings(text, [], v, loose=True, through=(view, [Span(1, 3, "USERNAME", "model")]))
    assert got == (BS + "x9E[USERNAME_1][PERSON_1]", ["[USERNAME_1]", "[PERSON_1]"])
    assert json.dumps(v.to_json(), ensure_ascii=False, sort_keys=True) == (
        '{"counters": {"PERSON": 1, "USERNAME": 1}, "entries": [{"label": "PERSON", "tag": "[PERSON_1]", "value": "'
        + BS + '"Kim' + BS + '""}, {"label": "USERNAME", "tag": "[USERNAME_1]", "value": "' + BS + BS + BS + '""}], '
        '"local": ["[USERNAME_1]"], "replays": []}'
    )


def test_a_hit_applied_again_where_a_range_merged_over_escapes_reached_its_place():
    # (1.7.3, after 054ab41: a range merged over whole escapes in one reading reaches into the range of a hit applied
    # before, so the ranges are no longer apart; 1.7.2 applies that hit again from the next reading and merges the two,
    # and so must 1.7.3: the output and the vault are those of BASE172. Generated cases, seed 6, case 3828, cut down)
    from newmean_pii._types import Span

    v = Vault()
    v.tag("PERSON", "Jos" + chr(0xE9))
    escaped = BS + "c2" + BS + "xa0Jos" + BS + "xc3" + BS + "xa9"
    text = "}[(Kim)-1" + chr(0xFF0B) + "\nKim%20Minsu\n" + BS + "u0020 AB-12 \n_id:'[ID_NUMBER_2]E AB-12 " + escaped
    got = redact_readings(text, [Span(64, 67, "ID_NUMBER", "model"), Span(68, 74, "ORG", "model")], v)
    head = text[: len(text) - len(escaped)].replace("'[", "'" + chr(0xFF3B))  # (placeholder-like text escaped)
    assert got == (head + BS + "[ID_NUMBER_2]", ["[ID_NUMBER_2]"])
    assert v.to_json() == {
        "entries": [
            {"tag": "[PERSON_1]", "label": "PERSON", "value": "Jos" + chr(0xE9)},
            {"tag": "[ID_NUMBER_1]", "label": "ID_NUMBER", "value": "c2" + BS},
            {"tag": "[ORG_1]", "label": "ORG", "value": "a0Jos" + BS},
            {"tag": "[ID_NUMBER_2]", "label": "ID_NUMBER", "value": escaped[1:]},
        ],
        "replays": [],
        "counters": {"PERSON": 1, "ID_NUMBER": 2, "ORG": 1},
    }


class _Learned:
    """A stand-in detector: the first place of each learned value in the text it is given (the text's reading through
    its escapes, when it has one)."""

    sensitivity = 0.0

    def __init__(self, learned):
        self.learned = learned

    def detect(self, text):
        from newmean_pii._types import Span

        out = []
        for label, value in self.learned:
            i = text.find(value)
            if i >= 0:
                out.append(Span(i, i + len(value), label, "model"))
        return sorted(out, key=lambda s: (s.start, -s.end))


def _entry_point(path, held, text, learned):
    """What a public entry point sends for text, and the vault's entries and counters afterwards. docs: mask_documents.
    user: pii_middleware, a human message (searched as received, not loosely). model: pii_middleware, an AI message
    without a record (a model's text, searched loosely)."""
    import newmean_pii.langchain as L

    v = Vault()
    for label, value in held:
        v.tag(label, value)
    if path == "docs":

        class Doc:
            def __init__(self, page_content, metadata=None):
                self.page_content = page_content
                self.metadata = metadata or {}

        sent = L.mask_documents([Doc(text)], _Learned(learned), vault=v)[0].page_content
    else:
        pytest.importorskip("langchain")
        from langchain.agents.middleware.types import ModelRequest, ModelResponse
        from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
        from langchain_core.messages import AIMessage, HumanMessage

        seen = []

        def handler(req):
            seen.append(req)
            return ModelResponse(result=[AIMessage("ok")])

        messages = [HumanMessage(text)] if path == "user" else [HumanMessage("Go on."), AIMessage(text)]
        L.pii_middleware(_Learned(learned), vault=v).wrap_model_call(
            ModelRequest(model=GenericFakeChatModel(messages=iter([])), messages=messages), handler)
        sent = seen[0].messages[-1].content
    state = v.to_json()
    return sent, [(e["tag"], e["label"], e["value"]) for e in state["entries"]], state["counters"]


# The two shapes that 054ab41 gave wrong (KT17 section 6) reach the public entry points when the detector puts its spans
# there: received text (mask_documents, a human or tool message) and a model's own text. Each case pins what 1.7.2 sends
# and the vault afterwards (recorded on BASE172).


@pytest.mark.parametrize("path", ["docs", "user", "model"])
def test_entry_points_a_merged_range_that_reaches_its_neighbour(path):
    # (generated cases, seed 1753, case 1210, cut down: G 3dcca1e sent and learned otherwise on all three paths)
    text = BS * 3 + "%27Neil%EC%9D%80Ann+"
    got = _entry_point(path, [("PERSON", "'Neil")], text, [("URL", "Neil%EC%"), ("ADDRESS", "%80Ann+")])
    assert got == (
        "[URL_2]",
        [("[PERSON_1]", "PERSON", "'Neil"), ("[URL_1]", "URL", "Neil%EC%"), ("[ADDRESS_1]", "ADDRESS", "%80Ann+"),
         ("[URL_2]", "URL", "'Neil" + chr(0xC740) + "Ann+")],
        {"PERSON": 1, "URL": 2, "ADDRESS": 1},
    )


@pytest.mark.parametrize("path", ["docs", "user"])
def test_entry_points_a_merged_range_that_reaches_its_neighbour_in_received_text(path):
    # (generated cases, seed 1744, case 1093, cut down: G 3dcca1e gave the received-text paths wrong)
    text = BS * 3 + "2442%23kim_Minsu"
    got = _entry_point(path, [("USERNAME", "kim_minsu")], text, [("ID_NUMBER", "2442%"), ("DATE_OF_BIRTH", "3kim_")])
    assert got == (
        BS * 3 + "[ID_NUMBER_2]",
        [("[USERNAME_1]", "USERNAME", "kim_minsu"), ("[ID_NUMBER_1]", "ID_NUMBER", "2442%"),
         ("[DATE_OF_BIRTH_1]", "DATE_OF_BIRTH", "3kim_"), ("[ID_NUMBER_2]", "ID_NUMBER", "2442%23kim_Minsu")],
        {"USERNAME": 1, "ID_NUMBER": 2, "DATE_OF_BIRTH": 1},
    )


@pytest.mark.parametrize("path", ["docs", "user", "model"])
def test_entry_points_a_merged_value_at_the_place_of_a_hit(path):
    # (the first shape: G 3dcca1e learned a third value on the model path, which searches loosely. Received text is not
    # searched loosely; no case of this shape was found there, 80,000 generated cases with every call not loose
    # included, and the received-text paths pin the same output so that they stay as 1.7.2)
    text = BS + "x9E" + BS + '"' + BS + BS + '"Kim' + BS + '"'
    got = _entry_point(path, [("PERSON", '"Kim"')], text, [("USERNAME", BS + '"')])
    assert got == (
        BS + "x9E[USERNAME_1][PERSON_1]",
        [("[PERSON_1]", "PERSON", '"Kim"'), ("[USERNAME_1]", "USERNAME", BS + '"')],
        {"PERSON": 1, "USERNAME": 1},
    )


def test_ascii_lower_through_bytes():
    # the ASCII lower case through bytes is the translate route of 1.7.2: only A to Z change
    old = {c: c + 32 for c in range(65, 91)}
    for s in [
        "",
        "Kim MINSU",
        "김민수 KIM",
        "A" + chr(0xD800) + "B" + chr(0xDFFF),
        chr(0x130) + "STANBUL",
        chr(0x212A) + "ELVIN K",
        chr(0x10400) + "Q" + chr(0xFF21),
        "Jose" + chr(0x301) + " PARK",
        "ÀÉÎ ÕÜ ABC",
    ]:
        assert _ascii_lower(s) == s.translate(old)
    # every code point, surrogates too, in pieces
    for start in range(0, 0x110000, 0x10000):
        s = "".join(map(chr, range(start, start + 0x10000)))
        assert _ascii_lower(s) == s.translate(old), hex(start)
