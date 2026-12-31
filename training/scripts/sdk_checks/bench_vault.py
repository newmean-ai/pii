#!/usr/bin/env python3
"""Time of the Python vault middleware (LangChain pii_middleware.wrap_model_call) on the workloads of
bench_workloads.json: vault work only, a detector that finds nothing (or a stand-in that finds the row names, for the
"learned" workloads). Release standard 1.7.1, gate 7 (the 200-row workload and the historical workloads are recorded)
and D4 (at most 1.5x fda47ab on matched workloads and hardware, the same script on the same machine; the private
release gate runs both trees).

    <venv with langchain>/bin/python training/scripts/sdk_checks/bench_vault.py [--root <checkout>] [--runs 3]
        [--only id-or-group,...] [--scale 1] [--json <file>]

--root   the source tree to time (default: this repository); <root>/python/src is put first on sys.path, and its
         newmean_pii/_core extension must be built there (copied or `python setup.py build_ext --inplace`)
--runs   timed calls per workload (after one untimed warm-up call on the 200-row workload); the median is reported
--only   workload ids or groups (gate7, record, shapes)
--scale  multiplies rows and bytes (0.125 for a quick check that the script works; 1 for the gate)
Each call gets a new vault and a new middleware (not timed). Inputs are built from fixed lists (no randomness) and are
the same as bench_vault.mjs's: compare the printed hashes. "names left" counts the known names of the input still in
what the handler receives, in any of the forms the input writes them (plain, %20, %2520, +, a Unicode escape); a tree
that is faster because it masks less shows there. "record s" is the record's time at fda47ab, where it has one.
Without --only every group runs but b1; a workload with min_runs (b10, B10 of the 1.7.3 standard) gets at least that
many calls.

Release standard 1.7.3, section 3.4 (B1 to B5, B9, B10; the private release gate runs the protocol of B3 and B4 with these):

    <python> bench_vault.py --root <tree> --b3 <b2 workload> [--calls 5] [--warmup 1] [--cold 3] [--bytes N] [--known K]
        [--json <file>]
    python3 bench_vault.py --describe | --verify [--only ...]

--b3     one b2 workload (groups b1 and b10): --warmup untimed calls on it, then --calls timed calls of
         pii_middleware.wrap_model_call with a made-up request and a handler that does nothing, each with a new vault
         that holds the values and a new middleware, both made outside the clock. Every call's output is checked: values
         left in a form the shape writes, the controls byte for byte (in order, each value replaced by something short),
         and the sha256 of what is sent (the private release gate compares it with BASE172's).
--cold   B9: this many cold calls instead (a new vault, its tag calls and the first call of a new middleware, timed
         together), no warm-up
--bytes, --known  the size and the number of values instead of the workload's (B5 a)
--describe  each b2 workload's sha256 (64 characters), bytes, occurrences of known values and controls; bench_vault.mjs
         --describe prints the same lines
--verify    --describe, and the rules of B2: VM has 2,000 distinct values, at least four labels and four scripts, a
         quarter or more with digits, none part of another (also after NFKC and case folding; VN the same); each b1
         workload has every value at least once and 4,000 occurrences or more, and every value stands in the text exactly
         as often as it was put in (no control holds one)
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import inspect
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BS = chr(92)


def load_workloads() -> dict:
    return json.loads((HERE / "bench_workloads.json").read_text(encoding="utf-8"))


W = load_workloads()
NAMES = [f"{W['first'][i % len(W['first'])]} {W['last'][i // len(W['first'])]}" for i in range(len(W["first"]) * len(W["last"]))]


def fill(t: str, name: str = "", d: object = "", r: object = "", n: object = "") -> str:
    return t.replace("{name}", name).replace("{d}", str(d)).replace("{r}", str(r)).replace("{n}", str(n))


def make_rows(n: int, k: int) -> list:
    return [{"id": 100000 + i, "note": fill(W["notes"][i % len(W["notes"])], n=5000 + (i * 7919) % 10007), "name": NAMES[i % k]} for i in range(n)]


def make_prose(size: int, k: int) -> str:
    out, length, j = [], -1, 0
    while length < size:
        m = {"name": NAMES[(j * 31) % k], "d": (j % 28) + 1, "r": 100 + (j % 400)}
        s = fill(W["prose"][(j // 3) % len(W["prose"])], **m) if j % 3 == 0 else fill(W["plain"][j % len(W["plain"])], **m)
        out.append(s)
        length += len(s) + 1
        j += 1
    return " ".join(out)


def make_nested(size: int, k: int) -> str:
    q = '"'
    out, length, j = [], -1, 0
    while length < size:
        name = NAMES[(j * 17) % k]
        kind = j % 6
        if kind == 0:
            s = f"GET /search?q={name.replace(' ', '%20')}&page={j}"
        elif kind == 1:
            s = f"ref={name.replace(' ', '%2520')}"
        elif kind == 2:
            s = f"form who={name.replace(' ', '+')}&n={j}"
        elif kind == 3:
            s = "{" + q + "payload" + q + ":" + q + "{" + BS + q + "who" + BS + q + ":" + BS + q + name + BS + q + "}" + q + "}"
        elif kind == 4:
            s = "note " + name.replace(" ", BS + "u0020")
        else:
            s = "path C:" + BS + "Users" + BS + "data" + BS + "n" + str(j) + " q=a+b"
        out.append(s)
        length += len(s) + 1
        j += 1
    return "\n".join(out)


def forms(name: str) -> list:
    """The ways the inputs write a name."""
    return [name, name.replace(" ", "%20"), name.replace(" ", "%2520"), name.replace(" ", "+"), name.replace(" ", BS + "u0020")]


# ---- B2 (release standard 1.7.3, section 3.4): six shapes built to an exact size, the same rules as bench_vault.mjs ----
#
# A document is a list of parts that alternate control text and value occurrences: [c0, v1, c1, v2, ..., cn] (always odd
# in length; a control may be empty only at the ends). Joined, the parts are the text (for data: its compact JSON). The
# controls are what must stay byte for byte; "controls" counts the non-empty ones. A unit (a sentence, a line, an
# object) is added while it fits; the rest is filled with ASCII: for text the last control string gets the filler cut
# to length, for data the last object's control leaf (a row's note, an object's ref) is lengthened.

B2_SHAPES = ("prose", "logs", "jsontext", "jsondata", "nested", "keys")
B2_DATA = ("jsondata", "keys")


def b2_values(values: str, known: int) -> list:
    """(label, value) pairs: VN, the first `known` names of 1.7.2's numbers, or VM, the first `known` mixed values."""
    if values == "VN":
        return [("PERSON", v) for v in NAMES[:known]]
    if values == "VM":
        return [(x["label"], x["value"]) for x in W["vm"][:known]]
    raise ValueError(f"value set {values!r}")


def blen(s: str) -> int:
    return len(s.encode("utf-8"))


def js(s: str) -> str:
    """A JSON string, as JSON.stringify writes it."""
    return json.dumps(s, ensure_ascii=False)


def b2_fill(t: str, m: dict) -> str:
    for k, v in m.items():
        t = t.replace("{" + k + "}", str(v))
    return t


def join_parts(parts: list, piece: list) -> None:
    parts[-1] += piece[0]
    parts.extend(piece[1:])


def text_doc(unit, sep: str, size: int) -> list:
    parts, total, j = [""], 0, 0
    while True:
        u = unit(j)
        ub = sum(blen(p) for p in u) + (len(sep) if j else 0)
        if total + ub > size:
            break
        if j:
            parts[-1] += sep
        join_parts(parts, u)
        total += ub
        j += 1
    d = size - total
    if d:
        filler = W["b2"]["filler"]
        parts[-1] += ((sep if j else "") + filler * (d // len(filler) + 2))[:d]
    return parts


def data_doc(obj, size: int) -> tuple:
    """obj(j, pad) -> (pieces, object); returns (parts, objects)."""
    pieces, objs, total, j = [], [], 2, 0
    while True:
        p, o = obj(j, "")
        ub = sum(blen(x) for x in p) + (1 if j else 0)
        if total + ub > size:
            break
        pieces.append(p)
        objs.append(o)
        total += ub
        j += 1
    if not objs:
        raise ValueError(f"{size} bytes hold no object")
    d = size - total
    if d:
        filler = W["b2"]["filler"]
        p, o = obj(j - 1, (filler * (d // len(filler) + 2))[:d])
        pieces[-1], objs[-1] = p, o
    parts = ["["]
    for i, p in enumerate(pieces):
        if i:
            parts[-1] += ","
        join_parts(parts, p)
    parts[-1] += "]"
    return parts, objs


def b2_build(shape: str, vals: list, size: int) -> dict:
    """One B2 workload: {"parts", "text", "data" (data shapes), "occurrences", "controls", "forms"}."""
    V = [v for _, v in vals]
    k = len(V)
    B = W["b2"]
    q = '"'
    data = None
    if shape == "prose":
        def unit(j):
            m = {"name": "", "d": (j % 28) + 1, "r": 100 + (j % 400)}
            if j % 3 == 0:
                a, b = W["prose"][(j // 3) % len(W["prose"])].split("{name}")
                return [fill(a, **m), V[(j * 31) % k], fill(b, **m)]
            return [fill(W["plain"][j % len(W["plain"])], **m)]
        parts = text_doc(unit, " ", size)
    elif shape == "logs":
        def unit(j):
            t = 8 * 3600 + j * 7
            ts = f"2026-11-{1 + t // 86400:02d}T{(t // 3600) % 24:02d}:{(t // 60) % 60:02d}:{t % 60:02d}.{(j * 137) % 1000:03d}Z"
            m = {"ts": ts, "level": B["levels"][j % len(B["levels"])], "svc": B["services"][j % len(B["services"])],
                 "req": f"{(j * 2654435761) % 4294967296:08x}", "n": 5000 + (j * 7919) % 10007, "p": 1 + j % 40, "ms": (j * 31) % 500}
            if j % 2 == 0:
                a, b = B["log_value"].split("{v}")
                qq = q if (j // 2) % 2 == 0 else ""
                return [b2_fill(a, m) + qq, V[((j // 2) * 7) % k], qq + b2_fill(b, m)]
            return [b2_fill(B["log_plain"], m)]
        parts = text_doc(unit, "\n", size)
    elif shape in ("jsontext", "jsondata"):
        def obj(i, pad):
            note = fill(W["notes"][i % len(W["notes"])], n=5000 + (i * 7919) % 10007) + pad
            v = V[i % k]
            return ['{"id":' + str(100000 + i) + ',"note":' + js(note) + ',"name":"', v, '"}'], {"id": 100000 + i, "note": note, "name": v}
        parts, objs = data_doc(obj, size)
        if shape == "jsondata":
            data = objs
    elif shape == "keys":
        def obj(j, pad):
            va, vb = V[(2 * j * 13) % k], V[((2 * j + 1) * 13) % k]
            na = fill(W["notes"][(2 * j) % len(W["notes"])], n=5000 + (2 * j * 7919) % 10007)
            nb = fill(W["notes"][(2 * j + 1) % len(W["notes"])], n=5000 + ((2 * j + 1) * 7919) % 10007)
            ref = f"R-{(j * 7919) % 100000:05d}" + pad
            return ['{"', va, '":' + js(na) + ',"', vb, '":' + js(nb) + ',"ref":' + js(ref) + "}"], {va: na, vb: nb, "ref": ref}
        parts, data = data_doc(obj, size)
    elif shape == "nested":
        def unit(j):
            name = V[(j * 17) % k]
            kind = j % 6
            if kind == 0:
                return ["GET /search?q=", name.replace(" ", "%20"), f"&page={j}"]
            if kind == 1:
                return ["ref=", name.replace(" ", "%2520"), ""]
            if kind == 2:
                return ["form who=", name.replace(" ", "+"), f"&n={j}"]
            if kind == 3:
                return ["{" + q + "payload" + q + ":" + q + "{" + BS + q + "who" + BS + q + ":" + BS + q, name, BS + q + "}" + q + "}"]
            if kind == 4:
                return ["note ", name.replace(" ", BS + "u0020"), ""]
            return ["path C:" + BS + "Users" + BS + "data" + BS + "n" + str(j) + " q=a+b"]
        parts = text_doc(unit, "\n", size)
    else:
        raise ValueError(f"shape {shape!r}")
    text = "".join(parts)
    if data is not None and text != json.dumps(data, ensure_ascii=False, separators=(",", ":")):
        raise AssertionError(f"{shape}: the parts do not join to the compact JSON of the data")
    if blen(text) != size:
        raise AssertionError(f"{shape}: {blen(text)} bytes, not {size}")
    fs = [list(dict.fromkeys(forms(v))) if shape == "nested" else [v] for v in V]
    return {"parts": parts, "text": text, "data": data, "occurrences": (len(parts) - 1) // 2,
            "controls": sum(1 for c in parts[0::2] if c), "forms": fs}


def b2_gap_limit(v: str) -> int:
    return max(48, 3 * len(v))


def check_fragments(out: str, parts: list) -> str:
    """'' when every control of `parts` stands in `out` byte for byte and in order, each value replaced by something
    short (a placeholder); otherwise where it first fails."""
    c0 = parts[0]
    if not out.startswith(c0):
        return "control 0 changed"
    pos = len(c0)
    n = len(parts)
    for i in range(1, n, 2):
        v, c = parts[i], parts[i + 1]
        lim = b2_gap_limit(v)
        if i + 2 >= n:  # the last control ends the text
            if not out.endswith(c) or len(out) - len(c) < pos + 1 or len(out) - len(c) - pos > lim:
                return f"last control (after occurrence {i // 2 + 1}) changed"
            return ""
        idx = out.find(c, pos + 1, pos + lim + len(c))
        if idx < 0:
            return f"control {i // 2 + 1} (after occurrence {i // 2 + 1}) not found: {c[:40]!r}"
        pos = idx + len(c)
    return "" if pos == len(out) else "text after the last control"


def b2_left(blob: str, fs: list) -> int:
    """How many values still stand in `blob` in a form the shape writes."""
    return sum(1 for f in fs if any(x in blob for x in f))


def strings(x, out: list) -> list:
    """Every string in what was sent: values and keys, through lists and dicts."""
    if isinstance(x, str):
        out.append(x)
    elif isinstance(x, dict):
        for k, v in x.items():
            strings(k, out)
            strings(v, out)
    elif isinstance(x, (list, tuple)):
        for v in x:
            strings(v, out)
    return out


def cpu_name() -> str:
    if platform.system() == "Darwin":
        try:
            return subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], stdout=subprocess.PIPE, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            pass
    return platform.processor() or platform.machine()


def script_of(ch: str) -> str:
    import unicodedata

    name = unicodedata.name(ch, "")
    for s in ("LATIN", "HANGUL", "CJK", "HIRAGANA", "KATAKANA", "CYRILLIC", "GREEK", "ARABIC", "HEBREW", "DEVANAGARI", "THAI"):
        if name.startswith(s):
            return "Han or kana" if s in ("CJK", "HIRAGANA", "KATAKANA") else s.title()
    return ""


def b2_workloads(only: list) -> list:
    return [w for w in W["workloads"] if w["kind"] == "b2" and (not only or w["id"] in only or w["group"] in only)]


def describe(only: list, verify: bool) -> int:
    """The input of every b2 workload, line for line the same as bench_vault.mjs --describe prints."""
    import unicodedata

    bad = 0
    if verify:
        vm = [(x["label"], x["value"]) for x in W["vm"]]
        labels = sorted({lab for lab, _ in vm})
        scripts = sorted({script_of(c) for _, v in vm for c in v if c.isalpha()} - {""})
        digits = sum(1 for _, v in vm if any(c.isdigit() for c in v))
        fold = [unicodedata.normalize("NFKC", v).casefold() for _, v in vm]
        inside = [(a, b) for i, a in enumerate(fold) for j, b in enumerate(fold) if i != j and a in b]
        vn = NAMES[:2000]
        vn_inside = [(a, b) for i, a in enumerate(vn) for j, b in enumerate(vn) if i != j and a in b]
        print(f"# VM: {len(vm)} values, {len(set(v for _, v in vm))} distinct, labels {labels}, scripts {scripts}, {digits} with digits, "
              f"{len(inside)} part of another; VN: {len(set(vn))} distinct, {len(vn_inside)} part of another")
        if len(vm) != 2000 or len(set(v for _, v in vm)) != 2000 or len(labels) < 4 or len(scripts) < 4 or digits * 4 < 2000 or inside or vn_inside:
            print("VERIFY FAIL: the value lists break B2's rules")
            bad += 1
    for w in b2_workloads(only):
        vals = b2_values(w["values"], w["known"])
        doc = b2_build(w["shape"], vals, w["bytes"])
        digest = hashlib.sha256(doc["text"].encode("utf-8")).hexdigest()
        print(f"{w['id']} sha256={digest} bytes={blen(doc['text'])} occurrences={doc['occurrences']} controls={doc['controls']} values={len(vals)}", flush=True)
        if verify:
            ins: dict = {}
            for v in doc["parts"][1::2]:
                ins[v] = ins.get(v, 0) + 1
            text = doc["text"]
            miss = [v for v in (x for _, x in vals) if not any(ins.get(f) for f in dict.fromkeys(forms(v)))]
            wrong = []
            for (_, v), fs in zip(vals, doc["forms"]):
                put = sum(ins.get(f, 0) for f in fs)
                if sum(text.count(f) for f in fs) != put:
                    wrong.append(v)
            full = w["group"] == "b1"
            if (full and (miss or doc["occurrences"] < 4000)) or wrong:
                print(f"VERIFY FAIL {w['id']}: {len(miss)} values never occur, {doc['occurrences']} occurrences, {len(wrong)} values counted in the text "
                      f"other than inserted (e.g. {wrong[:3]})")
                bad += 1
    if verify:
        print("verify: ok" if not bad else f"verify: {bad} failures")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(REPO))
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--only", default="")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--json", default="")
    ap.add_argument("--b3", default="", help="one b2 workload by the protocol of B3 (a fresh process per workload and entry)")
    ap.add_argument("--calls", type=int, default=5, help="--b3: timed calls")
    ap.add_argument("--warmup", type=int, default=1, help="--b3: untimed calls on the workload first")
    ap.add_argument("--memory", action="store_true", help="--b3: B5 (e), one call in this process: its peak resident memory over the resident memory before it, and what the vault holds")
    ap.add_argument("--cold", type=int, default=0, help="--b3: B9, this many cold calls (a new vault, its tag calls and the first call of a new middleware, timed together), no warm-up")
    ap.add_argument("--bytes", type=int, default=0, help="--b3: the size instead of the workload's (B5 a)")
    ap.add_argument("--known", type=int, default=0, help="--b3: the number of values instead of the workload's (B5 a)")
    ap.add_argument("--describe", action="store_true", help="print each b2 workload's sha256, bytes, occurrences and controls")
    ap.add_argument("--verify", action="store_true", help="--describe and check the rules of B2 on the lists and the texts")
    args = ap.parse_args()
    only = [x for x in args.only.split(",") if x]
    if args.describe or args.verify:
        return describe(only, args.verify)
    root = Path(args.root).resolve()
    sys.path.insert(0, str(root / "python" / "src"))
    import newmean_pii
    from langchain.agents.middleware import ModelRequest
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from newmean_pii import Span, Vault
    from newmean_pii.langchain import pii_middleware

    if not str(Path(newmean_pii.__file__).resolve()).startswith(str(root)):
        print(f"newmean_pii was imported from {newmean_pii.__file__}, not from {root}/python/src", file=sys.stderr)
        return 2
    runs = max(1, args.runs)

    class Nothing:
        def detect(self, text):
            return []

    class Finder:
        """A stand-in detector that finds the given names (the "learned" workloads); the same in both trees."""

        def __init__(self, names):
            self.names = names

        def detect(self, text):
            spans = []
            for v in self.names:
                i = text.find(v)
                while i >= 0:
                    spans.append(Span(i, i + len(v), "PERSON", "model"))
                    i = text.find(v, i + len(v))
            return sorted(spans, key=lambda s: s.start)

    accepted = set(inspect.signature(ModelRequest).parameters)

    def request(messages):
        fields = dict(model=None, messages=messages, system_message=None, system_prompt=None, tool_choice=None, tools=[], response_format=None,
                      state={"messages": messages}, runtime=None, model_settings={})
        return ModelRequest(**{k: v for k, v in fields.items() if k in accepted})

    def b2_messages(shape, doc):
        """The messages of one call, made new (a user message for prose, a tool result otherwise)."""
        if shape == "prose":
            return [HumanMessage(doc["text"])]
        content = copy.deepcopy(doc["data"]) if shape in B2_DATA else doc["text"]
        return [HumanMessage("Read the tool result."), AIMessage(content="", tool_calls=[{"id": "c1", "name": "tool", "args": {}}]),
                ToolMessage(content=content, tool_call_id="c1")]

    def build(w):
        k = w["known"]
        if w["kind"] == "b2":
            vals = b2_values(w["values"], k)
            doc = b2_build(w["shape"], vals, round(w["bytes"] * args.scale))
            return {"messages": b2_messages(w["shape"], doc), "hashed": doc["text"], "size": blen(doc["text"]), "names": [v for _, v in vals], "vals": vals}
        if w["kind"] == "rows":
            rows = make_rows(max(1, round(w["rows"] * args.scale)), k)
            text = json.dumps(rows, separators=(",", ":"), ensure_ascii=False)
            content = rows if w["shape"] == "data" else text
            msgs = [HumanMessage("Look up the customers."), AIMessage(content="", tool_calls=[{"id": "c1", "name": "crm", "args": {}}]),
                    ToolMessage(content=content, tool_call_id="c1")]
            return {"messages": msgs, "hashed": text, "size": len(text.encode("utf-8")), "names": NAMES[: min(k, len(rows))]}
        if w["kind"] == "prose":
            text = make_prose(round(w["bytes"] * args.scale), k)
            return {"messages": [HumanMessage(text)], "hashed": text, "size": len(text.encode("utf-8")), "names": NAMES[:k]}
        text = make_nested(round(w["bytes"] * args.scale), k)
        msgs = [HumanMessage("Read the log."), AIMessage(content="", tool_calls=[{"id": "c1", "name": "log", "args": {}}]),
                ToolMessage(content=text, tool_call_id="c1")]
        return {"messages": msgs, "hashed": text, "size": len(text.encode("utf-8")), "names": NAMES[:k]}

    def sent_strings(messages) -> str:
        sent = []
        for m in messages:
            strings(m.content, sent)
            strings(getattr(m, "tool_calls", None) or [], sent)
        return "\n".join(sent)

    def once(w, inp, check):
        vault = Vault()
        if not w.get("learn"):
            for label, v in inp.get("vals") or [("PERSON", v) for v in NAMES[: w["known"]]]:
                vault.tag(label, v)
        mw = pii_middleware(Finder(inp["names"]) if w.get("learn") else Nothing(), vault=vault)
        req = request(copy.deepcopy(inp["messages"]))
        got = {}

        def handler(r):
            got["messages"] = r.messages
            return AIMessage("ok")

        t0 = time.perf_counter()
        mw.wrap_model_call(req, handler)
        s = time.perf_counter() - t0
        left = None
        if check:
            blob = sent_strings(got["messages"])
            left = sum(1 for v in inp["names"] if any(f in blob for f in forms(v)))
        return s, left

    try:
        sha = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], stdout=subprocess.PIPE, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        # a tree copied by `git archive` (another machine) names its commit in .bench-sha
        marker = root / ".bench-sha"
        sha = marker.read_text(encoding="utf-8").strip()[:7] if marker.exists() else "unknown"
    from importlib.metadata import version as pkg_version

    meta = {"lang": "python", "root": str(root), "sha": sha, "version": newmean_pii.__version__, "python": sys.version.split()[0],
            "langchain": pkg_version("langchain"), "langchain_core": pkg_version("langchain-core"), "platform": f"{platform.system()} {platform.release()}",
            "cpu": f"{cpu_name()} x{os.cpu_count()}", "loadavg_start": [round(x, 2) for x in os.getloadavg()],
            "runs": runs, "scale": args.scale}

    if args.b3:
        return b3_main(args, meta, Vault, pii_middleware, Nothing, request, b2_messages, sent_strings, AIMessage)

    print(f"# bench_vault.py: {root} at {sha} (newmean-pii {meta['version']}), python {meta['python']}, langchain {meta['langchain']}, "
          f"{meta['cpu']}, load {' '.join(map(str, meta['loadavg_start']))}, runs {runs}, scale {args.scale}", flush=True)
    warm = next(x for x in W["workloads"] if x["id"] == "rows200-data")
    once(warm, build(warm), False)
    results = []
    print("| workload | input | known | median s | min s | max s | runs | record s | names left | input sha256 |")
    print("|---|---|---|---|---|---|---|---|---|---|", flush=True)
    for w in W["workloads"]:
        if only and w["id"] not in only and w.get("group") not in only:
            continue
        if not only and w.get("group") == "b1":  # the B1 workloads run by the B3 protocol (the release gate), or by name
            continue
        inp = build(w)
        digest = hashlib.sha256(inp["hashed"].encode("utf-8")).hexdigest()[:12]
        times, left = [], None
        n = max(runs, int(w.get("min_runs", 0)))
        for r in range(n):
            s, lf = once(w, inp, r == 0)
            times.append(s)
            if r == 0:
                left = lf
        rec = (w.get("record") or {}).get("python")
        res = {"id": w["id"], "group": w.get("group"), "bytes": inp["size"], "known": w["known"], "learn": bool(w.get("learn")), "times": times,
               "median": statistics.median(times), "min": min(times), "max": max(times), "record": rec, "left": left, "hash": digest}
        results.append(res)
        print(f"| {w['id']} | {inp['size'] / 1024:.0f} KB | {w['known']}{' (learned)' if w.get('learn') else ''} | {res['median']:.3f} | "
              f"{res['min']:.3f} | {res['max']:.3f} | {n} | {rec if rec is not None and args.scale == 1 else '-'} | {left} | {digest} |", flush=True)
    meta["loadavg_end"] = [round(x, 2) for x in os.getloadavg()]
    print(f"# load at the end {' '.join(map(str, meta['loadavg_end']))}")
    if args.json:
        Path(args.json).write_text(json.dumps({"meta": meta, "results": results}, indent=1) + "\n", encoding="utf-8")
    return 0


def b3_main(args, meta, Vault, pii_middleware, Nothing, request, b2_messages, sent_strings, AIMessage) -> int:
    """One b2 workload in this process (B3): `--warmup` untimed calls, then `--calls` timed calls, each with a new vault
    that holds the values and a new middleware, both made outside the clock; or, with --cold, B9's cold calls. Every
    call's output is checked (B4): values left in a form the shape writes, the controls byte for byte, and the sha256 of
    what is sent (compared with BASE172's by the private release gate)."""
    w = next((x for x in W["workloads"] if x["id"] == args.b3), None)
    if w is None or w["kind"] != "b2":
        print(f"--b3 {args.b3}: no b2 workload of that id", file=sys.stderr)
        return 2
    size = args.bytes or w["bytes"]
    known = args.known or w["known"]
    vals = b2_values(w["values"], known)
    doc = b2_build(w["shape"], vals, size)
    digest = hashlib.sha256(doc["text"].encode("utf-8")).hexdigest()
    shape = w["shape"]

    def handler_for(got):
        def handler(r):
            got["messages"] = r.messages
            return AIMessage("ok")
        return handler

    def check(messages) -> dict:
        part = messages[0].content if shape == "prose" else messages[2].content
        out = part if isinstance(part, str) else json.dumps(part, ensure_ascii=False, separators=(",", ":"))
        sent = json.dumps([[m.type, m.content, getattr(m, "tool_calls", None) or [], getattr(m, "tool_call_id", None)] for m in messages],
                          ensure_ascii=False, separators=(",", ":"), default=str)
        return {"left": b2_left(sent_strings(messages), doc["forms"]), "fragments": check_fragments(out, doc["parts"]),
                "sent_sha256": hashlib.sha256(sent.encode("utf-8")).hexdigest(), "out_bytes": blen(out)}

    def call(cold: bool) -> dict:
        got: dict = {}
        req = request(b2_messages(shape, doc))  # the messages are made outside the clock in both modes
        t0 = time.perf_counter()
        vault = Vault()
        for label, v in vals:
            vault.tag(label, v)
        mw = pii_middleware(Nothing(), vault=vault)
        if not cold:
            t0 = time.perf_counter()
        mw.wrap_model_call(req, handler_for(got))
        s = time.perf_counter() - t0
        return {"s": s, **check(got["messages"])}

    if args.memory:
        # B5 (e) of the 1.7.3 standard, in a process of its own and not timed: the peak resident memory after one call
        # minus the resident memory before it, against the input's bytes (ru_maxrss is in bytes on macOS, KiB on Linux;
        # the resident memory before is read with ps, in KiB); and what the vault of the workload's values holds
        # (tracemalloc's count of what tagging them allocated and kept)
        import gc
        import resource
        import subprocess
        import tracemalloc

        tracemalloc.start()
        vault = Vault()
        for label, v in vals:
            vault.tag(label, v)
        vault_bytes = tracemalloc.get_traced_memory()[0]
        tracemalloc.stop()
        req = request(b2_messages(shape, doc))
        mw = pii_middleware(Nothing(), vault=vault)
        gc.collect()
        before = int(subprocess.run(["ps", "-o", "rss=", "-p", str(os.getpid())], capture_output=True, text=True).stdout.strip()) * 1024
        got: dict = {}
        mw.wrap_model_call(req, handler_for(got))
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        n = blen(doc["text"])
        out = {"meta": meta, "mode": "memory", "entry": "py", "workload": {"id": w["id"], "shape": shape, "values": w["values"], "bytes": size, "known": known},
               "input_bytes": n, "rss_before": before, "peak_after": peak, "call_bytes": peak - before, "times_input": (peak - before) / n, "vault_bytes": vault_bytes}
        print(f"memory py {w['id']} bytes={n}: call {peak - before} bytes ({(peak - before) / n:.1f} times the input), vault {vault_bytes} bytes", flush=True)
        if args.json:
            Path(args.json).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        return 0
    mode = "cold" if args.cold else "b3"
    print(f"# bench_vault.py {mode}: {w['id']} ({shape}, {w['values']}, {size} bytes, {known} values) python {meta['python']}, langchain "
          f"{meta['langchain']}, {meta['root']} at {meta['sha']}, load {' '.join(map(str, meta['loadavg_start']))}", flush=True)
    print(f"# input sha256={digest} bytes={blen(doc['text'])} occurrences={doc['occurrences']} controls={doc['controls']}", flush=True)
    warm, calls = [], []
    if args.cold:
        for i in range(args.cold):
            r = call(True)
            calls.append(r)
            print(f"cold {i + 1}: {r['s']:.4f} s left={r['left']} fragments={r['fragments'] or 'ok'}", flush=True)
    else:
        for i in range(args.warmup):
            r = call(False)
            warm.append(r)
            print(f"warm-up {i + 1}: {r['s']:.4f} s left={r['left']} fragments={r['fragments'] or 'ok'}", flush=True)
        for i in range(args.calls):
            r = call(False)
            calls.append(r)
            print(f"call {i + 1}: {r['s']:.4f} s left={r['left']} fragments={r['fragments'] or 'ok'} sent={r['sent_sha256'][:12]}", flush=True)
    meta["loadavg_end"] = [round(x, 2) for x in os.getloadavg()]
    out = {"meta": meta, "mode": mode, "entry": "py",
           "workload": {"id": w["id"], "group": w["group"], "shape": shape, "values": w["values"], "bytes": size, "known": known},
           "input": {"sha256": digest, "bytes": blen(doc["text"]), "occurrences": doc["occurrences"], "controls": doc["controls"]},
           "warmup": warm, "calls": calls}
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
