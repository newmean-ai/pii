#!/usr/bin/env python3
"""Writes span_edge_cases.json: the shared fixed-span cases of criterion 2 of the span-edge note
(issue #5), run by all six packages at the span-helper level (the edge
cleaner of the vault paths and of the plain paths). Every expectation is written here from the rules, not from a
package's output:

  * 13 labels x 5 sources (model, regex, table, block, vault) x every member of the cleaner's sets (white space, sentence
    punctuation, each bracket, each straight quotation mark) at the end, at the start and at both edges of a value of the
    label;
  * hand-written cases: nested and unmatched pairs, a bracket whose partner is inside, the "b'" prefix, all-punctuation
    spans, the short fallback, x1 (the timestamp cut) and x2 (a SECRET as marked) of the plain paths, astral characters,
    combining clusters, CR LF, a control before a mark, and Prepend (rule R3).

Each case: text, [start, end) in code points, label, source, and the expected [start, end) of the vault cleaner
("vault") and of the plain cleaner ("plain"), null when nothing is left. A block-list span and a known value's span stay
as they are in both. Run: python3 python/tests/gen_span_edge_cases.py (deterministic; the file is committed).
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
BS = chr(92)

LABELS = ["PERSON", "PERSON_L2", "EMAIL", "PHONE", "ADDRESS", "ID_NUMBER", "FINANCIAL", "ORG", "USERNAME", "URL", "URL_L2",
          "DATE_OF_BIRTH", "SECRET"]
VALUES = {
    "PERSON": "Kim Minsu", "PERSON_L2": "Mr Kim", "EMAIL": "kim@example.com", "PHONE": "010-1234-5678",
    "ADDRESS": "12 Main St", "ID_NUMBER": "CLM-IND-98271", "FINANCIAL": "4111 1111 1111 1111", "ORG": "Tiffany & Co",
    "USERNAME": "kim_minsu", "URL": "https://example.com/a?b=c", "URL_L2": "https://example.com/kim",
    "DATE_OF_BIRTH": "1990-01-02", "SECRET": "hunter2",
}
SOURCES = ["model", "regex", "table", "block", "vault"]
SPACE = [0x9, 0xA, 0xB, 0xC, 0xD, 0x20, 0x85, 0xA0, 0x1680] + list(range(0x2000, 0x200B)) + [0x2028, 0x2029, 0x202F, 0x205F, 0x3000]
STOP = [0x2E, 0x2C, 0x3B, 0x3A, 0x21, 0x3F, 0x2026, 0x3001, 0x3002, 0xFF01, 0xFF0C, 0xFF0E, 0xFF1A, 0xFF1B, 0xFF1F]
BRACKETS = [(0x28, 0x29), (0x5B, 0x5D), (0x7B, 0x7D), (0x3C, 0x3E), (0x201C, 0x201D), (0x2018, 0x2019), (0xAB, 0xBB),
            (0x300C, 0x300D), (0x300E, 0x300F), (0xFF08, 0xFF09), (0xFF3B, 0xFF3D), (0xFF5B, 0xFF5D), (0x3008, 0x3009),
            (0x300A, 0x300B), (0x3010, 0x3011), (0xFF1C, 0xFF1E), (0x3014, 0x3015)]
QUOTES = [0x22, 0x27, 0x60]
BEFORE, AFTER = "At ", " now"
assert len(SPACE) == 25

cases = []


def add(cid, inner, label, source, vault, plain, before=BEFORE, after=AFTER):
    """inner: the span's text; vault, plain: [a, b) inside inner (code points), or None."""
    base = len(before)
    shift = lambda r: None if r is None else [base + r[0], base + r[1]]
    cases.append({"id": cid, "text": before + inner + after, "start": base, "end": base + len(inner), "label": label,
                  "source": source, "vault": shift(vault), "plain": shift(plain)})


def expect(label, source, inner, core_at, core_len, peeled_start, peeled_end, plain_secret=True):
    """The expected edges when the members at the edges are peeled (peeled_start, peeled_end: whether each goes)."""
    whole = [0, len(inner)]
    if source in ("block", "vault"):
        return whole, whole
    a = core_at if peeled_start else 0
    b = core_at + core_len if peeled_end else len(inner)
    return [a, b], [a, b]


members = [("space", c) for c in SPACE] + [("stop", c) for c in STOP] + [("open", o) for o, _ in BRACKETS] + \
          [("close", c) for _, c in BRACKETS] + [("quote", q) for q in QUOTES]

for label in LABELS:
    v = VALUES[label]
    for source in SOURCES:
        kept = source in ("block", "vault")
        for kind, m in members:
            ch = chr(m)
            for pos in ("end", "start", "both"):
                if pos == "both" and kind in ("open", "close"):
                    continue  # (pairs below)
                inner = (ch if pos != "end" else "") + v + (ch if pos != "start" else "")
                at = 1 if pos != "end" else 0
                if kind == "space":
                    goes = (True, True)
                elif label == "SECRET":
                    goes = (False, False)
                elif kind == "stop":
                    goes = (m != 0x2E, not (m == 0x2E and label == "ORG"))
                else:  # an unmatched bracket at either edge, a lone quotation mark, two of one quotation mark around all
                    goes = (True, True)
                ps = pos != "end" and goes[0]
                pe = pos != "start" and goes[1]
                if kind == "stop" and pos == "both" and m == 0x2E and label not in ("ORG", "SECRET"):
                    ps, pe = False, True
                a = at if ps else 0
                b = at + len(v) if pe else len(inner)
                vault = [0, len(inner)] if kept else [a, b]
                # plain: a SECRET as marked (x2); otherwise as the vault
                plain = [0, len(inner)] if kept or label == "SECRET" else [a, b]
                if label == "SECRET" and kind == "space" and not kept:
                    vault = [at if pos != "end" else 0, (at + len(v)) if pos != "start" else len(inner)]
                add(f"{label}/{source}/{kind}-{m:04x}/{pos}", inner, label, source, vault, plain)
        for o, c in BRACKETS:
            inner = chr(o) + v + chr(c)
            kept_all = kept or label == "SECRET"
            vault = [0, len(inner)] if kept_all else [1, 1 + len(v)]
            plain = [0, len(inner)] if kept_all else [1, 1 + len(v)]
            add(f"{label}/{source}/pair-{o:04x}", inner, label, source, vault, plain)

# hand-written cases (PERSON unless named); [a, b) inside the span's text
P = "PERSON"
CR, LF = chr(0xD), chr(0xA)
ACUTE = chr(0x301)
SARA_AM = chr(0xE33)  # Thai: SpacingMark and a letter (Lo)
ARABIC_NUMBER = chr(0x600)  # Prepend
MOD = chr(0x1F3FB)  # emoji modifier: Extend, not a letter
SCRIPT_A = chr(0x1D4D0)  # MATHEMATICAL BOLD SCRIPT CAPITAL A (astral, a letter)
hand = [
    # nested and unmatched pairs; a bracket whose partner is inside
    ("nested-pairs", "((Kim Minsu))", P, [2, 11], [2, 11]),
    ("nested-mixed", "[(Kim Minsu)]", P, [2, 11], [2, 11]),
    ("unmatched-open-start", "(Kim Minsu", P, [1, 10], [1, 10]),
    ("unmatched-close-end", "Kim Minsu)", P, [0, 9], [0, 9]),
    ("unmatched-close-start", ")Kim Minsu", P, [1, 10], [1, 10]),
    ("open-at-end", "Kim Minsu (", P, [0, 9], [0, 9]),
    ("partner-inside", "(02) 1234-5678", "PHONE", [0, 14], [0, 14]),
    ("partner-inside-dot", "(02) 1234-5678.", "PHONE", [0, 14], [0, 14]),
    ("claim-id", "(CLM-IND-98271)", "ID_NUMBER", [1, 14], [1, 14]),
    ("claim-id-open", "(CLM-IND-98271", "ID_NUMBER", [1, 14], [1, 14]),
    # the "b'" prefix
    ("bytes-single", "b'Kim Minsu'", P, [2, 11], [2, 11]),
    ("bytes-double", 'b"Kim Minsu"', P, [2, 11], [2, 11]),
    ("bytes-open", "b'Kim Minsu", P, [2, 11], [2, 11]),
    ("bob-quote", "Bob'", P, [0, 3], [0, 3]),
    # all punctuation; the short fallback
    ("all-punctuation", "...", P, None, None),
    ("all-brackets", "()", P, None, None),
    ("all-space", "  ", P, None, None),
    ("short-fallback-dot", "Al.", P, [0, 3], [0, 3]),
    ("short-fallback-pair", "(Al)", P, [0, 4], [0, 4]),
    ("short-fallback-space", " Al. ", P, [1, 4], [1, 4]),
    ("short-two-syllables", "민수.", P, [0, 2], [0, 2]),
    ("short-han", "王明.", P, [0, 2], [0, 2]),
    # x1 and x2
    ("x1-timestamp", "1990-01-02T00:00", "DATE_OF_BIRTH", [0, 10], [0, 16]),
    ("x1-timestamp-dot", "1990-01-02T00:00.", "DATE_OF_BIRTH", [0, 10], [0, 16]),
    ("x2-secret-space", " hunter2 ", "SECRET", [1, 8], [0, 9]),
    ("x2-secret-bang", "hunter2!", "SECRET", [0, 8], [0, 8]),
    ("x2-secret-dot", "Tr0ub4dor&3.", "SECRET", [0, 12], [0, 12]),
    ("org-dot", "Tiffany & Co.", "ORG", [0, 13], [0, 13]),
    ("org-dot-comma", "Tiffany & Co.,", "ORG", [0, 13], [0, 13]),
    # astral characters
    ("astral-value", SCRIPT_A + "lice!", P, [0, 5], [0, 5]),
    ("astral-emoji-end", "Alice" + chr(0x1F600), P, [0, 6], [0, 6]),
    # combining clusters (R3)
    ("mark-on-bang-start", "!" + ACUTE + "Alice", P, [2, 7], [2, 7]),
    ("mark-on-dot-end", "Alice." + ACUTE, P, [0, 5], [0, 5]),
    ("mark-on-name-end", "Alice" + ACUTE, P, [0, 6], [0, 6]),
    ("modifier-on-bang", "Alice!" + MOD, P, [0, 5], [0, 5]),
    ("zwj-on-space", "Alice " + chr(0x200D), P, [0, 5], [0, 5]),
    ("zwnj-on-paren", "(" + chr(0x200C) + "Alice", P, [2, 7], [2, 7]),
    ("letter-mark-start", "!" + SARA_AM + "Alice", P, [0, 7], [0, 7]),
    ("letter-mark-end", "Alice!" + SARA_AM, P, [0, 7], [0, 7]),
    ("mark-alone-start", ACUTE + "Alice", P, [0, 6], [0, 6]),
    # CR LF; a control takes no mark
    ("crlf-end", "Kim" + CR + LF, P, [0, 3], [0, 3]),
    ("crlf-start", CR + LF + "Kim", P, [2, 5], [2, 5]),
    ("cr-end", "Kim" + CR, P, [0, 3], [0, 3]),
    ("lf-mark-end", "Kim" + LF + ACUTE, P, [0, 5], [0, 5]),
    # Prepend: a cluster that starts before the punctuation stays
    ("prepend-dot-end", "Kim" + ARABIC_NUMBER + ".", P, [0, 5], [0, 5]),
]
for cid, inner, label, vault, plain in hand:
    for source in ("model", "block"):
        if source == "block":
            add(f"hand/{cid}/block", inner, label, source, [0, len(inner)], [0, len(inner)])
        else:
            add(f"hand/{cid}", inner, label, source, vault, plain)

ids = [c["id"] for c in cases]
assert len(ids) == len(set(ids)), "duplicate ids"
out = os.path.join(HERE, "span_edge_cases.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump({"about": "Shared fixed-span cases of criterion 2 of the span-edge note of issue #5, "
               "written by python/tests/gen_span_edge_cases.py. Offsets in code points; vault and plain: the expected "
               "[start, end) of each cleaner, null when nothing is left.", "cases": cases}, f, ensure_ascii=True, indent=None,
              separators=(",", ":"))
    f.write("\n")
print(f"{len(cases)} cases -> {out}")
