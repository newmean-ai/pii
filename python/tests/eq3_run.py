"""Runs an EQ3 case (eq3_cases.py) through the Python package and checks it (release standard 1.7.3, EQ3).

run(case, lib) gives what the entry returned or sent, and the record that check (a) compares with the tree of BASE172:
the outputs as JSON, the vault afterwards (to_json) and what the vault restores of every placeholder sent. lib is the
newmean_pii module of the tree under test (the recorder imports another tree's). check(case, outputs, vault) is check
(b), without the old tree: every control comes back byte for byte (as the middlewares write placeholder-like text),
every plant is one placeholder that the vault holds after the call and that restores to the planted value, and nothing
else is in the output.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from eq3_cases import KEYS, MIDDLEWARE, NL, text_of

TAG = re.compile(r"\[[A-Z][A-Z0-9_]{0,31}_[0-9]{1,12}\]")
FOREIGN = "[PERSON_999999]"


class FirstPlaces:
    """A stand-in detector: the first place of each learned value in the text it is given."""

    sensitivity = 0.0

    def __init__(self, lib: Any, learn: List[List[str]]) -> None:
        self.span = lib.Span
        self.learn = [(v, label) for label, v in learn]

    def detect(self, text: str) -> List[Any]:
        out = []
        for value, label in self.learn:
            i = text.find(value)
            if i >= 0:
                out.append(self.span(i, i + len(value), label, "model"))
        return sorted(out, key=lambda s: (s.start, -s.end))


def data_of(pairs: List[Any]) -> Dict[str, Any]:
    """The JSON object of a case's data."""
    out: Dict[str, Any] = {}
    for key, value in pairs:
        if len(value) == 1 and "n" in value[0]:
            out[text_of(key)] = value[0]["n"]
        else:
            out[text_of(key)] = text_of(value)
    return out


def text_segments(case: Dict[str, Any]) -> List[List[Dict[str, Any]]]:
    """The segments of each text the entry gives back: one per field, or the fields joined by a line break (tool_text)."""
    fields = case["fields"]
    if case["entry"] == "tool_text":
        joined: List[Dict[str, Any]] = []
        for k, f in enumerate(fields):
            if k:
                joined.append({"c": NL})
            joined.extend(f)
        return [joined]
    return fields


def run(case: Dict[str, Any], lib: Any) -> Tuple[Any, Any, Dict[str, Any]]:
    """(outputs, vault, record) of one case."""
    vault = lib.Vault()
    for label, value in case["vault"]:
        vault.tag(label, value)
    entry = case["entry"]
    if entry == "hide":
        outputs: Any = [vault.hide(text_of(f)) for f in case["fields"]]
    elif entry == "hide_value":
        outputs = [vault.hide_value(text_of(f)) for f in case["fields"]]
    else:
        outputs = _middleware(case, lib, vault)
    sent = json.dumps(outputs, ensure_ascii=False, default=repr)
    tags = sorted(set(TAG.findall(sent)))
    record = {"id": case["id"], "sent": sent, "vault": json.dumps(vault.to_json(), ensure_ascii=False, default=repr),
              "restored": vault.restore(" ".join(tags + [FOREIGN]))}
    return outputs, vault, record


def _middleware(case: Dict[str, Any], lib: Any, vault: Any) -> Any:
    from langchain.agents.middleware.types import ModelRequest, ModelResponse
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    mw = lib.langchain.pii_middleware(FirstPlaces(lib, case["learn"]), vault=vault)
    entry = case["entry"]
    asked = [HumanMessage("Read the tool result."), AIMessage("", tool_calls=[{"id": "c1", "name": "tool", "args": {}}])]
    if entry == "user":
        messages = [HumanMessage(text_of(f)) for f in case["fields"]]
    elif entry == "tool_text":
        messages = asked + [ToolMessage(text_of(text_segments(case)[0]), tool_call_id="c1")]
    elif entry == "tool_data":
        messages = asked + [ToolMessage(content=[data_of(case["data"])], tool_call_id="c1")]
    else:
        messages = asked + [ToolMessage(json.dumps(data_of(case["data"]), ensure_ascii=False), tool_call_id="c1")]
    seen: List[Any] = []

    def handler(req: Any) -> Any:
        seen.append(req)
        return ModelResponse(result=[AIMessage("ok")])

    mw.wrap_model_call(ModelRequest(model=GenericFakeChatModel(messages=iter([])), messages=messages), handler)
    got = seen[0].messages
    if entry == "user":
        return [m.content for m in got]
    content = got[2].content
    if entry == "tool_data":
        return content[0] if isinstance(content, list) and len(content) == 1 else content
    if entry == "tool_json":
        return json.loads(content)
    return [content]


def _text(out: Any, segs: List[Dict[str, Any]], mw: bool, vault: Any) -> Optional[str]:
    """Check (b) of one text: None, or what is wrong."""
    if not isinstance(out, str):
        return "not a string: %r" % (out,)
    pos = 0
    for s in segs:
        if "c" in s or ("pm" in s and not mw):
            want = s.get("m", s["c"]) if "c" in s and mw else s.get("c", s.get("pm"))
            if not out.startswith(want, pos):
                return "control %r not at %d of %r" % (want, pos, out)
            pos += len(want)
            continue
        m = TAG.match(out, pos)
        if m is None:
            return "plant %r not one placeholder at %d of %r" % (s.get("p", s.get("pm")), pos, out)
        held = vault.value(m.group(0))
        if held != s["v"]:
            return "plant %r: %s restores to %r" % (s.get("p", s.get("pm")), m.group(0), held)
        pos = m.end()
    if pos != len(out):
        return "more after %d of %r" % (pos, out)
    return None


def check(case: Dict[str, Any], outputs: Any, vault: Any) -> Optional[str]:
    """Check (b) of a case: None, or the first problem."""
    entry = case["entry"]
    mw = entry in MIDDLEWARE
    if "fields" in case:
        texts = text_segments(case)
        if len(outputs) != len(texts):
            return "%d outputs for %d texts" % (len(outputs), len(texts))
        for out, segs in zip(outputs, texts):
            bad = _text(out, segs, mw, vault)
            if bad:
                return bad
        return None
    if not isinstance(outputs, dict):
        return "not an object: %r" % (outputs,)
    items = list(outputs.items())
    if len(items) != len(case["data"]):
        return "%d fields for %d" % (len(items), len(case["data"]))
    for (k, v), (ksegs, vsegs) in zip(items, case["data"]):
        bad = _text(k, ksegs, mw, vault)
        if bad:
            return "key: " + bad
        if len(vsegs) == 1 and "n" in vsegs[0]:
            bad = _text(v, [{"p": str(vsegs[0]["n"]), "v": vsegs[0]["v"]}], mw, vault)
        else:
            bad = _text(v, vsegs, mw, vault)
        if bad:
            return "value: " + bad
    return None


__all__ = ["run", "check", "data_of", "text_segments", "KEYS"]
