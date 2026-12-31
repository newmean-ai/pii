#!/usr/bin/env python3
"""Writes snap_cases.json: the snapping cases of criterion 3 of the span-edge note
(issue #5), one table for the C core (pii_cli apply) and the JS port
(js_table.mjs apply, js/test/span-edges.test.ts). Rows as pii_cli apply reads them ("spans" in code points, source as pii.h
bits; "plain": the detect steps, else the table steps) with "want": the expected spans, written here from rules R2, R4
and R5, not from either implementation. Run: python3 native/core/tests/gen_snap_cases.py (deterministic)."""
import json
import os

RQ = chr(0x2019)  # right single quotation mark
ACUTE = chr(0x301)
M, RX, TB, BL = 1, 2, 4, 8  # sources
rows = []


def row(cid, text, spans, want, **kw):
    r = {"id": cid, "text": text, "spans": spans, "want": want, "plain": kw.pop("plain", True), "words": kw.pop("words", True)}
    r.update(kw)
    rows.append(r)


P = "PERSON"
# R2: both apostrophes, both cases
for q in ("'", RQ):
    for s in ("s", "S"):
        row(f"r2/{ord(q):04x}{s}", f"Kim{q}{s} car", [[0, 3, P, M]], [[0, 3, P, M]])
row("r2/words-off", "Kim's car", [[0, 3, P, M]], [[0, 3, P, M]], words=False)
row("r2/partial-stem", "Kim's car", [[0, 2, P, M]], [[0, 3, P, M]])
row("r2/model-took-clitic", "Kim's car", [[0, 5, P, M]], [[0, 5, P, M]])
row("r2/inner-apostrophe", "O'Brien's car", [[0, 7, P, M]], [[0, 7, P, M]])
row("r2/inner-apostrophe-partial", "O'Brien's car", [[2, 7, P, M]], [[0, 7, P, M]])
row("r2/plural", "the Smiths' car", [[4, 10, P, M]], [[4, 10, P, M]])
row("r2/hyphen", "Jean-Luc's car", [[0, 4, P, M]], [[0, 8, P, M]])
row("r2/chained-joiners", "Kim's-house", [[0, 3, P, M]], [[0, 11, P, M]])
row("r2/second-clitic", "Kim's's", [[0, 3, P, M]], [[0, 5, P, M]])
row("r2/digits", "555-0100's", [[0, 3, "PHONE", M]], [[0, 8, "PHONE", M]])
row("r2/email", "kim@example.com's", [[0, 15, "EMAIL", M]], [[0, 15, "EMAIL", M]])
row("r2/person-l2", "Mr Kim's car", [[0, 6, "PERSON_L2", M]], [[0, 6, "PERSON_L2", M]])
row("r2/regex-source", "Kim's car", [[0, 3, P, RX]], [[0, 3, P, RX]])
row("r2/both-sources", "Kim's car", [[0, 3, P, M | RX]], [[0, 3, P, M | RX]])
# labels outside R2's list keep the 1.7.2 widening
row("r2/org", "McDonald's menu", [[0, 8, "ORG", M]], [[0, 10, "ORG", M]])
row("r2/address", "St Mary's Road", [[0, 7, "ADDRESS", M]], [[0, 9, "ADDRESS", M]])
row("r2/secret", "dad's", [[0, 3, "SECRET", M]], [[0, 5, "SECRET", M]])
row("r2/username", "kim_minsu's", [[0, 9, "USERNAME", M]], [[0, 11, "USERNAME", M]])
row("r2/id", "AB-1234's", [[0, 7, "ID_NUMBER", M]], [[0, 9, "ID_NUMBER", M]])
# findability of the value the vault would learn
row("r2/short-replay", "Al's car", [[0, 2, P, M]], [[0, 4, P, M]])
row("r2/whitespace-stem", "x Al's car", [[1, 4, P, M]], [[1, 6, P, M]])
row("r2/bracket-short", "x (Al's car", [[2, 5, P, M]], [[2, 5, P, M]])
row("r2/marks", "Jose" + ACUTE + "'s car", [[0, 5, P, M]], [[0, 5, P, M]])
row("r2/mark-short", "Ae" + ACUTE + "'s", [[0, 3, P, M]], [[0, 5, P, M]])
row("r2/three-letters", "Ann's car", [[0, 3, P, M]], [[0, 3, P, M]])
row("r2/two-syllables", "Ann Li's car", [[4, 6, P, M]], [[4, 8, P, M]])
row("r2/hangul", "김민수's", [[0, 3, P, M]], [[0, 3, P, M]])
row("r2/no-space", "田中's", [[0, 2, P, M]], [[0, 2, P, M]])
row("r2/not-a-word-end", "Kim'sy", [[0, 3, P, M]], [[0, 6, P, M]])
row("r2/digit-after", "Kim's2", [[0, 3, P, M]], [[0, 6, P, M]])
row("r2/end-of-text", "Kim's", [[0, 3, P, M]], [[0, 3, P, M]])
# R4: block entries of R2's labels before "'s"
for q in ("'", RQ):
    for s in ("s", "S"):
        row(f"r4/{ord(q):04x}{s}", f"Kim{q}{s} car", [], [[0, 3, P, BL]], block=[["Kim", "PERSON"]])
row("r4/words-off", "Kim's car", [], [[0, 3, P, BL]], block=[["Kim", "PERSON"]], words=False)
row("r4/phone", "555-0100's", [], [[0, 8, "PHONE", BL]], block=[["555-0100", "PHONE"]])
row("r4/org-no-match", "Acme's shop", [], [], block=[["Acme", "ORG"]])
row("r4/not-a-word-end", "Kim'sy", [], [], block=[["Kim", "PERSON"]])
row("r4/left-unchanged", "O'Kim's", [], [], block=[["Kim", "PERSON"]])
row("r4/over-secret", "Dad's car", [[0, 3, "SECRET", M]], [[0, 5, P, BL]], block=[["Dad", "PERSON"]])
row("r4/over-person", "Kim's car", [[0, 3, P, M]], [[0, 3, P, BL]], block=[["Kim", "PERSON"]])
row("r4/existing-block-merged", "Lee Kim's", [[0, 7, P, M]], [[0, 9, P, BL]], block=[["Lee", "PERSON"]])
row("r4/entry-with-clitic", "Kim's car", [], [[0, 5, P, BL]], block=[["Kim's", "PERSON"]])
# allow: the final filter sees the R2 span; an entry with the clitic no longer drops the shorter span
row("allow/final", "Kim's car", [[0, 3, P, M]], [], allow=[["Kim", None]])
row("allow/entry-with-clitic", "Kim's car", [[0, 3, P, M]], [[0, 3, P, M]], allow=[["Kim's", None]])
row("allow/label-family", "Kim's car", [[0, 3, P, M]], [], allow=[["Kim", "PERSON"]])
# table mode: R5 (the pre-vote allow stage keeps the 1.7.2 candidate), cells, quoted cells, the non-table fallback
cells = "name\n" + "\n".join(["Anderson's"] * 5)
starts = [5 + 11 * i for i in range(5)]
row("r5/vote-on", cells, [[s, s + 8, P, M] for s in starts[:4]], [[s, s + 10, P, TB] for s in starts], allow=[["Anderson", None]],
    plain=False, delimiter=",", vote=True)
row("r5/vote-off", cells, [[s, s + 8, P, M] for s in starts[:4]], [], allow=[["Anderson", None]], plain=False, delimiter=",",
    vote=False)
row("table/cell", "name,n\nKim's,1\nLee's,2", [[7, 10, P, M], [15, 18, P, M]], [[7, 10, P, M], [15, 18, P, M]], plain=False,
    delimiter=",", vote=False)
row("table/quoted-cell", 'name,n\n"Kim\'s",1\n"Lee\'s",2', [[8, 11, P, M], [18, 21, P, M]], [[8, 11, P, M], [18, 21, P, M]],
    plain=False, delimiter=",", vote=False)
row("table/clitic-past-cell", "name,n\nKim,'s\nLee,'s", [[7, 10, P, M]], [[7, 10, P, M]], plain=False, delimiter=",", vote=False)
row("table/not-a-table", "Kim's car", [[0, 3, P, M]], [[0, 3, P, M]], plain=False)

ids = [r["id"] for r in rows]
assert len(ids) == len(set(ids))
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "snap_cases.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump({"about": "Snapping cases of criterion 3 of the span-edge note of issue #5 (C core and JS "
               "port), written by native/core/tests/gen_snap_cases.py. Offsets in code points; source as pii.h bits.",
               "rows": rows}, f, ensure_ascii=True, indent=1)
    f.write("\n")
print(f"{len(rows)} rows -> {out}")
