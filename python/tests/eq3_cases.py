"""The EQ3 differential cases of the 1.7.3 release standard (section 3.2): one generator, written the same way in
js/test/eq3-cases.ts, with the same seeded random numbers, so that both packages read the same cases (both test suites
assert the same digest of the cases, the "digest" of vault_eq3_base172.json).

A case is a vault (values tagged in order before the call), the values a stand-in detector reports during the call
(`learn`, the first place of each in the text it is given), and an input made of segments. A segment is
  {"c": text}                    a control: comes back byte for byte;
  {"c": text, "m": out}          a control that the middlewares write as `out` (placeholder-like text, escaped);
  {"p": text, "v": value}        a plant: masked by every entry, its placeholder restores to `value`;
  {"pm": text, "v": value}       a plant of the middlewares only (a spelling only they search: white space, a number
                                 written another way); the plain API leaves it as a control;
  {"n": number, "v": value}      a JSON number that is a known value (data entries only), masked whole.
`fields` are texts (lists of segments); `data` are [key segments, value segments] pairs of one JSON object.

Entries (the runner of each package maps them): hide (vault.hide), hide_value (vault.hideValue / hide_value on each
field), user (one user message per field), tool_text (one tool result, the fields joined by a line break), tool_data
(one tool result that is the JSON object of `data`), tool_json (the same object as JSON text).

Families (EQ3): nested values (a value that is a prefix, a suffix or the middle of another), overlap (two values that
overlap in the text), repeated (a value next to itself), folded (values equal after case, width and Unicode rules),
white space (white space and line-break variants), numbers (number spellings), edges (a value at the first and the
last character), placeholder-like (a value inside placeholder-like text and inside a designated ordinary word),
lengths (one-character and very long values), no-space scripts, leaves (a value split over two neighbouring leaves or
over a key and its value), learned (values learned in the call, in every order).

    from eq3_cases import cases
    all_cases = cases()            # at least 20,000
"""
from __future__ import annotations

import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

VOCAB = json.loads(Path(__file__).with_name("eq3_vocab.json").read_text("utf-8"))
SEED = 1730
PER_FAMILY = 1720
M = 0xFFFFFFFF
NL = chr(10)
TAB = chr(9)
NBSP = chr(0xA0)
EM_SPACE = chr(0x2003)
KEYS = ["note", "memo", "text", "info", "line", "body"]
ALL = ["hide", "hide_value", "user", "tool_text", "tool_data", "tool_json"]
MIDDLEWARE = ["user", "tool_text", "tool_data", "tool_json"]
DATA = ["tool_data", "tool_json"]


class Rng:
    """mulberry32: 32-bit state, the same numbers as the TypeScript generator."""

    def __init__(self, seed: int) -> None:
        self.a = seed & M

    def next(self) -> int:
        self.a = (self.a + 0x6D2B79F5) & M
        t = self.a
        t = ((t ^ (t >> 15)) * (t | 1)) & M
        t = (t ^ ((t + (((t ^ (t >> 7)) * (t | 61)) & M)) & M)) & M
        return (t ^ (t >> 14)) & M

    def below(self, n: int) -> int:
        return self.next() % n

    def pick(self, xs: List[Any]) -> Any:
        return xs[self.below(len(xs))]


def C(s: str, m: Optional[str] = None) -> Dict[str, str]:
    return {"c": s} if m is None else {"c": s, "m": m}


def P(s: str, v: Optional[str] = None) -> Dict[str, str]:
    return {"p": s, "v": s if v is None else v}


def PM(s: str, v: str) -> Dict[str, str]:
    return {"pm": s, "v": v}


def wide(s: str) -> str:
    """Full-width ASCII: U+0021 to U+007E moved by 0xFEE0, a space as U+3000."""
    return "".join(chr(0x3000) if c == " " else chr(ord(c) + 0xFEE0) if 0x21 <= ord(c) <= 0x7E else c for c in s)


class Gen:
    def __init__(self, rng: Rng) -> None:
        self.r = rng

    def words(self, n: int) -> str:
        return " ".join(self.r.pick(VOCAB["words"]) for _ in range(n))

    def name2(self) -> str:
        return self.r.pick(VOCAB["first"]) + " " + self.r.pick(VOCAB["last"])

    def spare(self) -> str:
        return self.r.pick(VOCAB["first"]) + " " + self.r.pick(VOCAB["spare_last"])

    def email(self) -> str:
        return "%s.%d@%s.example" % (self.r.pick(VOCAB["words"]), 100 + self.r.below(900), self.r.pick(VOCAB["domains"]))

    def phone(self) -> str:
        cc = self.r.pick(["1", "44", "49", "81", "82"])
        return "+%s-%d-%d-%d" % (cc, 100 + self.r.below(900), 1000 + self.r.below(9000), 1000 + self.r.below(9000))

    def idnum(self) -> str:
        return "ID-%d-%d" % (100000 + self.r.below(900000), 10 + self.r.below(90))

    def number(self) -> str:
        # nine to twelve digits, no zero in front or at the end
        digits = str(1 + self.r.below(9)) + "".join(str(self.r.below(10)) for _ in range(7 + self.r.below(3))) + str(1 + self.r.below(9))
        return digits

    def address(self) -> str:
        return "%d %s, %s %d" % (100 + self.r.below(900), self.r.pick(VOCAB["streets"]), self.r.pick(VOCAB["cities"]), 10000 + self.r.below(90000))

    def url(self) -> str:
        return "https://%s.example/u/%d" % (self.r.pick(VOCAB["hosts"]), 1000 + self.r.below(9000))

    def value(self) -> List[str]:
        """[label, value] of a value of one of the common kinds."""
        k = self.r.below(6)
        if k == 0:
            return ["EMAIL", self.email()]
        if k == 1:
            return ["PHONE", self.phone()]
        if k == 2:
            return ["ID_NUMBER", self.idnum()]
        if k == 3:
            return ["URL", self.url()]
        return ["PERSON", self.name2()]

    def distractors(self, i: int) -> List[List[str]]:
        """Values the text never holds, sharing first names with the case's names (the index's shared prefixes)."""
        n = [0, 3, 24, 96][i % 4]
        out: List[List[str]] = []
        seen = set()
        while len(out) < n:
            v = self.spare()
            if v not in seen:
                seen.add(v)
                out.append(["PERSON", v])
        return out


def with_distractors(g: Gen, i: int, vault: List[List[str]]) -> List[List[str]]:
    """The case's own values with the distractors put before, between or after them."""
    extra = g.distractors(i)
    if not extra:
        return vault
    cut = g.r.below(len(extra) + 1)
    at = g.r.below(len(vault) + 1)
    return extra[:cut] + vault[:at] + extra[cut:] + vault[at:]


def around(g: Gen, segs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Segments with ordinary words before and after, at word edges."""
    return [C(g.words(1 + g.r.below(3)) + " ")] + segs + [C(" " + g.words(1 + g.r.below(3)))]


def joined(g: Gen, parts: List[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for k, p in enumerate(parts):
        if k:
            out.append(C(" " + g.words(1 + g.r.below(2)) + " "))
        out.extend(p)
    return out


def number_spellings(v: str) -> List[str]:
    """Other spellings of a number (no zero at its end): an exponent, a decimal point, a capital E with a sign."""
    mant = v[0] + "." + v[1:]
    e = len(v) - 1
    return [mant + "e" + str(e), v + ".0", mant + "E+" + str(e), v + ".000"]


# --- the families ---------------------------------------------------------------------------------------------------


def fam_nested(g: Gen, i: int) -> Dict[str, Any]:
    a = g.name2()
    kind = i % 3
    if kind == 0:
        b = a + " " + g.r.pick(VOCAB["last"])
    elif kind == 1:
        b = g.r.pick(VOCAB["first"]) + " " + a
    else:
        b = g.r.pick(VOCAB["first"]) + " " + a + " " + g.r.pick(VOCAB["last"])
    vault = [["PERSON", a], ["PERSON", b]] if g.r.below(2) else [["PERSON", b], ["PERSON", a]]
    fields = [around(g, joined(g, [[P(b)], [P(a)]])), around(g, [P(a)])]
    if i % 2:
        fields.reverse()
    return {"vault": vault, "fields": fields, "entries": ALL}


def fam_overlap(g: Gen, i: int) -> Dict[str, Any]:
    f1, l1, f2 = g.r.pick(VOCAB["first"]), g.r.pick(VOCAB["last"]), g.r.pick(VOCAB["first"])
    a, b = f1 + " " + l1, l1 + " " + f2
    if a == b or f1 == f2:
        f2 = VOCAB["first"][(VOCAB["first"].index(f1) + 1) % len(VOCAB["first"])]
        b = l1 + " " + f2
    region = f1 + " " + l1 + " " + f2
    vault = [["PERSON", a], ["PERSON", b]] if i % 2 == 0 else [["PERSON", b], ["PERSON", a]]
    if i % 3 == 2:
        # a chain of three: a, b and c = f2 + " " + another last name
        l2 = g.r.pick(VOCAB["last"])
        c = f2 + " " + l2
        vault.append(["PERSON", c])
        region = region + " " + l2
    return {"vault": vault, "fields": [around(g, [P(region)])], "entries": ALL}


def fam_repeated(g: Gen, i: int) -> Dict[str, Any]:
    kind = i % 4
    if kind == 3:
        v = g.r.pick(VOCAB["han"] + VOCAB["kana"])
        segs = [C(g.r.pick(VOCAB["han_text"])), P(v), P(v), C(g.r.pick(VOCAB["han_text"]))]
        return {"vault": [["PERSON", v]], "fields": [segs], "entries": ALL}
    label, v = ["PERSON", g.name2()] if kind < 2 else g.value()
    sep = g.r.pick([" ", ", ", " / ", "; ", NL, " - "])
    fields = [around(g, [P(v), C(sep), P(v), C(sep), P(v)])]
    if kind == 1 and label == "PERSON":
        # glued to itself: no word edge between the two, so neither is found
        fields.append(around(g, [C(v + v)]))
    return {"vault": [[label, v]], "fields": fields, "entries": ALL}


def fam_folded(g: Gen, i: int) -> Dict[str, Any]:
    kind = i % 8
    if kind == 0:
        v = g.name2()  # two words: any ASCII case
        s = g.r.pick([v.upper(), v.lower(), v[0].lower() + v[1:].upper()])
        return {"vault": [["PERSON", v]], "fields": [around(g, [P(s, v)])], "entries": ALL}
    if kind == 1:
        v = g.email()
        return {"vault": [["EMAIL", v]], "fields": [around(g, [P(v.upper(), v)]), around(g, [P(wide(v), v)])], "entries": ALL}
    if kind == 2:
        v = g.r.pick(VOCAB["single"])  # one word: its capitals, not its lower case
        return {"vault": [["PERSON", v]], "fields": [around(g, [P(v.upper(), v)]), around(g, [C(v.lower())])], "entries": ALL}
    if kind == 3:
        v = g.r.pick(VOCAB["capitals"])
        ups = [v.upper()]
        if "i" in v:
            ups.append(v.replace("i", chr(0x130)).upper())
        if chr(0xDF) in v:
            ups.append(v.replace(chr(0xDF), chr(0x1E9E)).upper())
        return {"vault": [["PERSON", v]], "fields": [around(g, [P(u, v)]) for u in ups], "entries": ALL}
    if kind == 4:
        v = g.r.pick(VOCAB["accented"] + VOCAB["hangul"])
        return {"vault": [["PERSON", v]], "fields": [around(g, [P(unicodedata.normalize("NFD", v), v)])], "entries": ALL}
    if kind == 5:
        v = g.name2()
        return {"vault": [["PERSON", v]], "fields": [around(g, [P(wide(v), v)])], "entries": ALL}
    # two values that are equal after the rules: the one held first keeps its placeholder
    if kind == 6:
        v = g.name2()
        first, second = (v, v.upper()) if g.r.below(2) else (v.upper(), v)
        written = g.r.pick([v, v.upper()])
        return {"vault": [["PERSON", first], ["PERSON", second]], "fields": [around(g, [P(written, first)])], "entries": ALL}
    v = g.r.pick(VOCAB["single"])
    first, second = (v, v.upper()) if g.r.below(2) else (v.upper(), v)
    # "MORENO" is both values (the capitals of the first): the first held wins; "Moreno" is only the mixed-case one
    fields = [around(g, [P(v.upper(), first)]), around(g, [P(v, v)])]
    return {"vault": [["PERSON", first], ["PERSON", second]], "fields": fields, "entries": ALL}


def fam_white(g: Gen, i: int) -> Dict[str, Any]:
    kind = i % 4
    if kind < 2:
        v = g.name2()
        f, l = v.split(" ")
        ws = g.r.pick([TAB, "  ", NBSP, NL, EM_SPACE, " " + TAB + " "])
        return {"vault": [["PERSON", v]], "fields": [around(g, [PM(f + ws + l, v), C(" and "), P(v)])], "entries": ALL}
    if kind == 2:
        v = g.address()
        head, tail = v.split(", ")
        s = g.r.pick([head + NL + tail, head + " " + tail, head + "," + NL + tail, head + ",  " + tail])
        return {"vault": [["ADDRESS", v]], "fields": [around(g, [PM(s, v), C(" or "), P(v)])], "entries": ALL}
    v = g.address()
    head, tail = v.split(", ")
    held = head + NL + tail
    return {"vault": [["ADDRESS", held]], "fields": [around(g, [PM(v, held), C(" or "), P(held)])], "entries": ALL}


def fam_numbers(g: Gen, i: int) -> Dict[str, Any]:
    v = g.number()
    kind = i % 3
    if kind == 0:
        s = g.r.pick(number_spellings(v))
        return {"vault": [["ID_NUMBER", v]], "fields": [around(g, [PM(s, v), C(" then "), P(v)])], "entries": ALL}
    if kind == 1:
        # joined to a longer number: not that value
        return {"vault": [["ID_NUMBER", v]], "fields": [around(g, [C(v + ".7")]), around(g, [C("1e+" + v)]), around(g, [P(v)])], "entries": ALL}
    data = [[[C("id")], [{"n": int(v), "v": v}]], [[C("note")], around(g, [P(v)])]]
    return {"vault": [["ID_NUMBER", v]], "data": data, "entries": DATA}


def fam_edges(g: Gen, i: int) -> Dict[str, Any]:
    a = g.value()
    b = g.value()
    while b[1] == a[1]:
        b = g.value()
    segs = [P(a[1]), C(" " + g.words(1 + g.r.below(4)) + " "), P(b[1])]
    return {"vault": [a, b], "fields": [segs, [P(b[1])]], "entries": ALL}


def fam_placeholder(g: Gen, i: int) -> Dict[str, Any]:
    v = g.name2()
    kind = i % 3
    if kind == 0:
        segs = [C("see [PERSON_1] and [", "see " + chr(0xFF3B) + "PERSON_1] and ["), P(v), C("] now")]
        return {"vault": [["PERSON", v]], "fields": [segs], "entries": ALL}
    if kind == 1:
        tagish = "[" + v.upper().replace(" ", "_") + "_1]"
        segs = [C(tagish + " ", chr(0xFF3B) + tagish[1:] + " "), P(v)]
        return {"vault": [["PERSON", v]], "fields": [around(g, segs)], "entries": ALL}
    word = g.r.pick(VOCAB["glued"])
    at = g.r.below(len(word) - 3)
    inner = word[at : at + 4]
    return {"vault": [["PERSON", inner], ["PERSON", v]], "fields": [around(g, [C(word + " "), P(v)])], "entries": ALL}


def fam_lengths(g: Gen, i: int) -> Dict[str, Any]:
    kind = i % 4
    if kind == 0:
        v = g.r.pick(VOCAB["short"] + ["Q", "Z", chr(0x738B)])
        # too short to be found in text; a whole value is still masked
        return {"vault": [["PERSON", v]], "fields": [around(g, [C(v)]), [P(v)]], "entries": ["hide_value", "tool_data", "tool_json"]}
    if kind == 1:
        v = " ".join(g.name2() for _ in range(20 + g.r.below(200)))
        return {"vault": [["PERSON", v]], "fields": [around(g, [P(v)])], "entries": ALL}
    if kind == 2:
        v = "".join(g.r.pick(["Ka", "Lo", "Mi", "Nu", "7", "3"]) for _ in range(40 + g.r.below(400)))
        return {"vault": [["ID_NUMBER", v]], "fields": [around(g, [P(v), C(" "), P(v)])], "entries": ALL}
    unit = g.r.pick(["ha ", "Abc ", "Kim Lee "])
    v = (unit * (12 + g.r.below(40))).strip()
    return {"vault": [["PERSON", v]], "fields": [around(g, [P(v)])], "entries": ALL}


def fam_nospace(g: Gen, i: int) -> Dict[str, Any]:
    kind = i % 5
    if kind == 0:
        v = g.r.pick(VOCAB["han"] + VOCAB["kana"])
        segs = [C(g.r.pick(VOCAB["han_text"])), P(v), C(g.r.pick(VOCAB["han_text"]))]
        return {"vault": [["PERSON", v]], "fields": [segs], "entries": ALL}
    if kind == 1:
        v = g.r.pick(VOCAB["hangul"])
        segs = [C(g.words(1) + " "), P(v), C(g.r.pick(VOCAB["ko_tail"]) + " "), C("이" + v)]
        return {"vault": [["PERSON", v]], "fields": [segs], "entries": ALL}
    if kind == 2:
        v = g.r.pick(VOCAB["hangul2"])
        segs = [C(g.words(1) + " "), P(v), C(g.r.pick(VOCAB["ko_tail"]) + " "), C(v + "금")]
        return {"vault": [["PERSON", v]], "fields": [segs], "entries": ALL}
    if kind == 3:
        v = g.r.pick(VOCAB["thai"])
        return {"vault": [["PERSON", v]], "fields": [around(g, [P(v)])], "entries": ALL}
    v = g.r.pick(VOCAB["cyrillic"])
    return {"vault": [["PERSON", v]], "fields": [around(g, [P(v)]), around(g, [P(v.upper(), v)])], "entries": ALL}


def fam_leaves(g: Gen, i: int) -> Dict[str, Any]:
    v = g.name2()
    f, l = v.split(" ")
    kind = i % 2
    if kind == 0:
        data = [[[C(KEYS[0])], [C(f)]], [[C(KEYS[1])], [C(l)]], [[C(KEYS[2])], around(g, [P(v)])]]
    else:
        data = [[[C(f)], [C(l)]], [[P(v)], [C(g.words(2))]], [[C(KEYS[3])], [P(v)]]]
    return {"vault": [["PERSON", v]], "data": data, "entries": DATA}


def fam_learned(g: Gen, i: int) -> Dict[str, Any]:
    n = 1 + i % 3
    learn: List[List[str]] = []
    while len(learn) < n:
        x = g.value()
        if all(x[1] != y[1] for y in learn):
            learn.append(x)
    held = [g.value() for _ in range(i % 2)]
    held = [h for h in held if all(h[1] != y[1] for y in learn)]
    order = list(range(n))
    # every order of the learned values across the fields: the order of the list i // 3 picks
    for k in range(n - 1, 0, -1):
        j = g.r.below(k + 1)
        order[k], order[j] = order[j], order[k]
    fields = [around(g, [P(learn[k][1])] + ([C(" and "), P(learn[order[0]][1])] if k != order[0] else [])) for k in order]
    fields += [around(g, [P(h[1]) for h in held])] if held else []
    entries = MIDDLEWARE
    if i % 4 == 3:
        data = [[[C(KEYS[k % len(KEYS)])], seg] for k, seg in enumerate(fields)]
        return {"vault": held, "learn": learn, "data": data, "entries": DATA}
    return {"vault": held, "learn": learn, "fields": fields, "entries": entries}


FAMILIES = [
    ("nested", fam_nested),
    ("overlap", fam_overlap),
    ("repeated", fam_repeated),
    ("folded", fam_folded),
    ("white-space", fam_white),
    ("numbers", fam_numbers),
    ("edges", fam_edges),
    ("placeholder-like", fam_placeholder),
    ("lengths", fam_lengths),
    ("no-space", fam_nospace),
    ("leaves", fam_leaves),
    ("learned", fam_learned),
]


def cases(seed: int = SEED, per_family: int = PER_FAMILY) -> List[Dict[str, Any]]:
    """Every case, in a fixed order: per family, per_family cases; each takes the next entry its family allows."""
    out: List[Dict[str, Any]] = []
    for f, (name, make) in enumerate(FAMILIES):
        g = Gen(Rng(seed * 1000 + f))
        for i in range(per_family):
            c = make(g, i)
            entries = c.pop("entries")
            c["vault"] = with_distractors(g, i, c["vault"])
            entry = entries[i % len(entries)]
            case = {"id": "eq3-%s-%04d" % (name, i), "family": name, "entry": entry, "vault": c["vault"], "learn": c.get("learn", [])}
            if "data" in c:
                case["data"] = c["data"]
            elif entry in DATA:
                # the fields as the values of one object, under ordinary keys
                case["data"] = [[[C(KEYS[k % len(KEYS)])], f] for k, f in enumerate(c["fields"])]
            else:
                case["fields"] = c["fields"]
            out.append(case)
    return out


def subset(all_cases: List[Dict[str, Any]], n: int = 2000) -> List[Dict[str, Any]]:
    """The fixed public subset: the j-th case of it is case j * k + j % k (k = len // n), so that each family and each
    entry is in it (every k-th case alone would meet only some entries, which go round per family)."""
    step = max(1, len(all_cases) // n)
    return [all_cases[j * step + j % step] for j in range(min(n, len(all_cases) // step)) if j * step + j % step < len(all_cases)]


def digest(all_cases: List[Dict[str, Any]]) -> str:
    """sha256 of the cases as compact JSON (non-ASCII as it is), the same text JSON.stringify writes."""
    text = json.dumps(all_cases, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def text_of(segs: List[Dict[str, Any]]) -> str:
    """The input text of a list of segments."""
    return "".join(s.get("c", s.get("p", s.get("pm", ""))) for s in segs)


if __name__ == "__main__":
    import sys

    cs = cases()
    print(len(cs), digest(cs), digest(subset(cs)))
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(cs, ensure_ascii=False, indent=0), "utf-8")
