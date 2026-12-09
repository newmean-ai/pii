"""Generated cases for the readings of one text searched once for each hit (1.7.3): a vault and one or two calls of
redact_readings, each text built so that the same known value stands at the same place of the text in several readings,
next to plain separators and next to others, alone and under or across other values, as written and in other
spellings, with numbers joined in one reading only, and something that touches a value in one reading only.

    cases(seed, count)  the cases, the same on every Python from 3.9 (random.Random with a seed, the standard library)
    run(case)           what one case gives: per call the text sent, the placeholders and the vault afterwards

test_vault_readings_shared.py compares what the cases give with the digest recorded on BASE172 (the commit public 1.7.2
was built from). Adapted from the independent review of the design (generator gen_cases.py, worker worker.py).
"""
import json
import random
import re
import unicodedata
import urllib.parse

from newmean_pii import Vault
from newmean_pii import _redactor as R
from newmean_pii import _vault as V
from newmean_pii._types import Span

BS = chr(92)
ZWJ = chr(0x200D)
ACUTE = chr(0x301)
IDEO_SPACE = chr(0x3000)
NBSP = chr(0xA0)
WIDE_DOT = chr(0xFF0E)
WIDE_PLUS = chr(0xFF0B)

POOL = [
    ("PERSON", "Kim"), ("PERSON", "Minsu"), ("PERSON", "Kim Minsu"), ("PERSON", "Alex Kim"), ("PERSON", "Kim Lee"),
    ("PERSON", "Lee"), ("PERSON", "Ann"), ("PERSON", "Bob"), ("PERSON", "Ann Bob"), ("PERSON", "Jos" + chr(0xE9) + " Garc" + chr(0xED) + "a"),
    ("PERSON", "Wei" + chr(0xDF)), ("PERSON", "Emine " + chr(0x15E) + "ahin"), ("PERSON", chr(0x395) + chr(0x3BB) + chr(0x3AD) + chr(0x3BD) + chr(0x3B7)),
    ("PERSON", chr(0xAE40) + chr(0xBBFC) + chr(0xC218)), ("PERSON", chr(0xBBFC) + chr(0xC218)), ("PERSON", chr(0xC9C0) + chr(0xC6D0)),
    ("PERSON", chr(0x738B) + chr(0x4F1F)),
    ("PERSON", "O'Neil"), ("PERSON", "Mary-Jane"), ("PERSON", "Will"), ("PERSON", "will"),
    ("EMAIL", "kim@example.com"), ("EMAIL", "Kim.Minsu+tag@example.org"), ("EMAIL", "a_b@example.net"),
    ("USERNAME", "kim_minsu"), ("USERNAME", "minsu.kim"), ("USERNAME", "kim-m"), ("USERNAME", "KimM"),
    ("PHONE", "010-1234-5678"), ("PHONE", "+82 10 1234 5678"), ("PHONE", "(02) 1234-5678"), ("PHONE", "821023456789"),
    ("ID_NUMBER", "4524"), ("ID_NUMBER", "04524"), ("ID_NUMBER", "ZX-88213-K"), ("ID_NUMBER", "42"), ("ID_NUMBER", "0"),
    ("ID_NUMBER", "-4524"), ("ID_NUMBER", "12.5"), ("ID_NUMBER", "1e3"), ("ID_NUMBER", "900101-1234567"),
    ("ID_NUMBER", "AB-12"), ("ID_NUMBER", " AB-12 "), ("ID_NUMBER", "7"), ("ID_NUMBER", "4524.7"), ("ID_NUMBER", "524"),
    ("DATE_OF_BIRTH", "1990-01-02"), ("DATE_OF_BIRTH", "1990.01.02"),
    ("ADDRESS", "12 Main St"), ("ADDRESS", "12 Main St, Seoul"), ("ADDRESS", "12 Main St\nSeoul 04524"), ("ADDRESS", "Seoul"),
    ("ADDRESS", "Main St"), ("ADDRESS", "Seoul 04524"),
    ("URL", "https://Example.com/Path?q=Kim"), ("URL", "example.com/kim"),
    ("SECRET", "p@ss+w0rd!"), ("SECRET", "abc%20def"), ("SECRET", "x" + BS + "y"), ("SECRET", "a+b"),
    ("SECRET", "Kim+Minsu"), ("SECRET", "C:" + BS + "Users" + BS + "kim"), ("SECRET", "Kim%20Minsu"),
    ("ORG", "Tiffany & Co."), ("ORG", "ACME"), ("ORG", "Acme Corp"), ("ORG", "Kim"), ("ORG", "Minsu Lee"),
    ("PERSON", "(Kim)"), ("PERSON", '"Kim"'), ("ID_NUMBER", "#4524"), ("PERSON", "Kim,"), ("PERSON", ":Lee"),
    ("PERSON", chr(0xFF2B) + chr(0xFF49) + chr(0xFF4D)), ("PERSON", "Jos" + chr(0xE9)), ("PERSON", "KIM"), ("PERSON", "kim"),
    ("ORG", "Lee & Kim"), ("PERSON", "Minsu,"), ("PERSON", "Kim Minsu Lee"), ("PERSON", "Lee Ann"),
]
LABELS = ["PERSON", "ORG", "EMAIL", "PHONE", "ID_NUMBER", "ADDRESS", "USERNAME", "SECRET", "URL", "DATE_OF_BIRTH"]
PLAIN = [" ", ", ", ": ", "\n", "\t", '"', "'", "(", ")", "[", "]", "{", "}", "/", "|", "=", "&", "?", "#", ";", "<", ">",
         "!", "@", "*", "~", "^", "$", "`", ",", ":", "  ", " \n", "\r\n", BS]
OTHER = ["_", ".", "+", "-", "e+", "E-", "1e+", "x", "7", chr(0xAC00), chr(0xE9), "", ZWJ, ACUTE, chr(0xB2D8), chr(0xC740),
         WIDE_DOT, WIDE_PLUS, "1.", ".7", "e", "E", IDEO_SPACE, NBSP, "T0", "%", "+e", "-1", "0"]
WORDS = ["the", "order", "for", "note", "user", "said", "id", "ok", "x", "from", "to", "at", "call", "data", "value", "key"]


def wide(s):
    return "".join(chr(ord(c) + 0xFEE0) if 0x21 <= ord(c) <= 0x7E else (IDEO_SPACE if c == " " else c) for c in s)


def spelled(rng, v):
    """v as it is, or in another way a vault matches (or nearly matches)."""
    k = rng.random()
    if k < 0.55:
        return v
    if k < 0.63:
        return v.upper()
    if k < 0.68:
        return v.lower()
    if k < 0.72:
        return v.swapcase()
    if k < 0.76:
        return wide(v)
    if k < 0.80:
        return unicodedata.normalize("NFD", v)
    if k < 0.90 and " " in v:
        return v.replace(" ", rng.choice(["  ", "\n", "\t", ", ", " \n ", "\r\n"]))
    if k < 0.95 and re.fullmatch(r"-?[0-9]+", v):
        n = v.lstrip("-")
        return rng.choice([v + ".0", n[0] + "." + n[1:] + "e%d" % (len(n) - 1) if len(n) > 1 else v, "+" + v, "-" + n, v + "e0", n + "E+0"])
    return v


def escaped_char(rng, c):
    """c written with an escape of some reading."""
    o = ord(c)
    forms = ["%%%02X" % o if o < 128 else urllib.parse.quote(c), BS + "u%04x" % o if o < 0x10000 else c,
             BS + BS + "u%04x" % o if o < 0x10000 else c, "%25" + "%02X" % o if o < 128 else c,
             BS + "x%02x" % o if o < 256 else c, BS + "U%08x" % o]
    if c == " ":
        forms += ["+", "+", "%20", BS + "u0020"]
    short = {"\n": "n", "\t": "t", "\r": "r", '"': '"', "/": "/", "'": "'", BS: BS}
    if c in short:
        forms += [BS + short[c], BS + BS + short[c], BS + short[c]]
    return rng.choice(forms)


def _ascii_repr(t):
    """repr(t) without its quotes, with every character outside ASCII as an escape: the same on every Python (what repr
    counts as printable follows the Unicode version of the Python)."""
    return repr(t)[1:-1].encode("ascii", "backslashreplace").decode("ascii")


def encoded(rng, s):
    """s as a whole through one encoding (or two on top of one another)."""
    def once(t):
        k = rng.randrange(8)
        if k == 0:
            return json.dumps(t)[1:-1]
        if k == 1:
            return json.dumps(t, ensure_ascii=False)[1:-1]
        if k == 2:
            return urllib.parse.quote(t, safe="")
        if k == 3:
            return urllib.parse.quote_plus(t)
        if k == 4:
            return _ascii_repr(t)
        if k == 5:
            return repr(t.encode("utf-8", "surrogatepass"))[2:-1]
        if k == 6:
            return urllib.parse.quote(t, safe="/:@ ")
        return "".join(escaped_char(rng, c) if (not c.isalnum() and rng.random() < 0.6) else c for c in t)

    out = once(s)
    if rng.random() < 0.3:
        out = once(out)
        if rng.random() < 0.2:
            out = once(out)
    return out


def phrase(rng, values, depth=0):
    """A short run of values and separators, sometimes encoded as a whole."""
    parts = []
    for _ in range(rng.randint(1, 5)):
        k = rng.random()
        if k < 0.62 and values:
            parts.append(spelled(rng, rng.choice(values)[1]))
        elif k < 0.72:
            parts.append(rng.choice(WORDS))
        elif k < 0.80:
            parts.append(rng.choice(["4524", "4524.7", "1e+4524", "1.4524", "12", "0", "1e-4524", "45247", "x4524", "4524T0"]))
        elif k < 0.86 and values:
            v = rng.choice(values)[1]
            a = rng.randrange(len(v))
            parts.append(v[a: rng.randint(a + 1, len(v))])
        else:
            parts.append(rng.choice(["[PERSON_1]", "[ID_NUMBER_2]", "{", "}", "http://", "name=", "id:"]))
        k = rng.random()
        if k < 0.50:
            sep = rng.choice(PLAIN)
        elif k < 0.75:
            sep = rng.choice(OTHER)
        elif k < 0.95:
            sep = "".join(escaped_char(rng, c) for c in rng.choice(PLAIN + [".", "+", "-", "_", "e+", "."]))
        else:
            sep = ""
        parts.append(sep)
    s = "".join(parts)
    if depth < 2 and rng.random() < 0.35:
        s = encoded(rng, s)
    return s


def repeat_shape(rng, values):
    """A shape aimed at the places left out: one value at one place of the text in several readings, then something
    that touches it in one reading only."""
    v = rng.choice(values)[1]
    w = rng.choice(values)[1]
    sep = rng.choice(PLAIN)

    def esc(c):
        return escaped_char(rng, c)

    shapes = [
        lambda: v + esc(" ") + w,  # two values, the space escaped
        lambda: v + "+" + w,  # a form field
        lambda: w + esc(".") + v,  # a dot that joins numbers in one reading
        lambda: "1e" + esc("+") + v,  # an exponent in one reading
        lambda: v + esc(".") + "7",
        lambda: "1" + esc(".") + v,
        lambda: v + esc("\n") + w,
        lambda: sep + v + sep + esc(" ") + w + sep,
        lambda: v + esc("_") + w,
        lambda: v + esc("-") + w,
        lambda: esc(v[0]) + v[1:] + sep + v,  # the value's own first character escaped
        lambda: v[:-1] + esc(v[-1]) + sep + w,
        lambda: v + esc(ACUTE) + sep,  # a combining mark after it in one reading
        lambda: v + esc(chr(0xB2D8)) + sep,
        lambda: v + esc("T") + "00:00",
        lambda: wide(v) + esc(" ") + w,
        lambda: v + esc(",") + esc(" ") + w,
        lambda: '{"a":"' + json.dumps(v + " " + w)[1:-1] + '","b":"' + json.dumps(json.dumps({"k": w + "\n" + v}))[1:-1] + '"}',
        lambda: "q=" + urllib.parse.quote_plus(v + " " + w) + "&r=" + urllib.parse.quote(w + "." + v),
    ]
    return rng.choice(shapes)()


def text_of(rng, values):
    parts = []
    for _ in range(rng.randint(1, 6)):
        parts.append(repeat_shape(rng, values) if rng.random() < 0.45 and values else phrase(rng, values))
        parts.append(rng.choice(PLAIN + OTHER + [" "] * 6))
        if rng.random() < 0.15:
            # plain filler between the escapes, longer than a value's reach: several parts
            parts.append(" ".join(rng.choice(WORDS + [v[1] for v in values[:3]]) for _ in range(rng.randint(5, 120))))
            parts.append(rng.choice(PLAIN))
    return "".join(parts)


def spans_in(rng, text):
    """A few detector spans: word-like pieces of the text, in order and apart."""
    out = []
    last = 0
    for m in re.finditer(r"[^\W_]+(?:[ .@+-][^\W_]+){0,2}", text):
        if m.start() >= last and rng.random() < 0.12:
            out.append([m.start(), m.end(), rng.choice(LABELS)])
            last = m.end() + 1
    return out


def case_of(rng):
    values = rng.sample(POOL, rng.randint(1, 10))
    if rng.random() < 0.25:
        # values made of others: a prefix, a suffix, two joined
        a, b = rng.choice(values), rng.choice(values)
        values.append((a[0], a[1] + rng.choice([" ", "-", ".", "+", ", "]) + b[1]))
    entries = [list(v) for v in values]
    # (sixteen values and more: find walks the search index, the path that leaves places out; fewer, find looks for
    # each value on its own and nothing is left out)
    fill = rng.choice([6, 14, 15, 16, 20, 40]) if rng.random() < 0.6 else 0
    for i in range(fill):
        entries.insert(rng.randrange(len(entries) + 1), ["PERSON", "Name%d Last%d" % (i, i)] if i % 3 else ["ID_NUMBER", "Q%05dZ" % i])
    calls = []
    for _ in range(1 if rng.random() < 0.7 else 2):
        text = text_of(rng, values)
        if calls and rng.random() < 0.4:
            text = calls[0]["text"]
        call = {"text": text, "loose": rng.random() < 0.15, "through": rng.random() < 0.85, "found": spans_in(rng, text)}
        if rng.random() < 0.5:
            # (the view's spans are places of the text read through its Unicode escapes; run drops those past its end)
            call["view_found"] = spans_in(rng, text)
        if "[PERSON_1]" in text and rng.random() < 0.5:
            call["keep"] = ["[PERSON_1]"]
        calls.append(call)
    return {"entries": entries, "calls": calls}


def cases(seed, count):
    rng = random.Random(seed)
    return [case_of(rng) for _ in range(count)]


def run(case):
    """Per call: the text sent, the placeholders and the vault's entries afterwards; or the error, when a call fails
    (the same failure in both trees is the same result)."""
    vault = Vault()
    for label, value in case["entries"]:
        vault.tag(label, value)
    steps = []
    try:
        for call in case["calls"]:
            text = call["text"]
            keep = set(call["keep"]) if call.get("keep") else None
            view = V.json_escapes_view(text) if call.get("through") else None
            if view is not None:
                spans = [Span(a, b, label, "model") for a, b, label in call.get("view_found", []) if b <= len(view[0])]
                got = R.redact_readings(text, [], vault, keep=keep, loose=call.get("loose", False), through=(view, spans))
            else:
                spans = [Span(a, b, label, "model") for a, b, label in call.get("found", [])]
                got = R.redact_readings(text, spans, vault, keep=keep, loose=call.get("loose", False))
            steps.append([got[0], got[1], [[e["tag"], e["label"], e["value"]] for e in vault.to_json()["entries"]]])
    except Exception as e:  # noqa: BLE001
        steps.append(["error", type(e).__name__ + ": " + str(e)[:200]])
    return steps


def digest(results):
    import hashlib

    return hashlib.sha256(json.dumps(results, ensure_ascii=True, sort_keys=True).encode("ascii")).hexdigest()
