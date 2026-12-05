"""What the middleware keeps of the detector (1.7.3: G14, OD29; EQ6 b to e and B5 d of the release standard): the results
for the texts of the last call and for at most 256 other texts, per vault generation and detector settings. The detector
here counts its runs; a call is one wrap_model_call (or awrap_model_call)."""
from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("langchain")

from langchain.agents.middleware.types import ModelRequest, ModelResponse  # noqa: E402
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402

from newmean_pii import Span, Vault  # noqa: E402
from newmean_pii.langchain import pii_middleware  # noqa: E402


class Counting:
    """A detector that finds "Kim Minsu" and counts the texts it reads; its settings are the middleware's keys."""

    def __init__(self, vault=None):
        self.runs = 0
        self.sensitivity = 0.5
        self.regex = True
        self.keep_emoji = False
        self.whole_words = False
        self.strict_short_names = False
        self.clearing = vault

    def detect(self, text):
        self.runs += 1
        if self.clearing is not None:
            self.clearing.clear()
        i = text.find("Kim Minsu")
        return [] if i < 0 else [Span(i, i + 9, "PERSON", "model")]


def call(mw, texts, *, async_=False):
    got = []

    def handler(req):
        got.extend(m.content for m in req.messages)
        return ModelResponse(result=[AIMessage("ok")])

    async def ahandler(req):
        return handler(req)

    request = ModelRequest(model=GenericFakeChatModel(messages=iter([])), messages=[HumanMessage(t) for t in texts])
    if async_:
        asyncio.run(mw.awrap_model_call(request, ahandler))
    else:
        mw.wrap_model_call(request, handler)
    return got


def texts(n, start=0):
    return ["message %d: hello" % (start + i) for i in range(n)]


@pytest.mark.parametrize("n", [257, 1024, 4096])
def test_what_is_kept_after_a_call(n):
    mw = pii_middleware(Counting(), vault=Vault())
    call(mw, texts(n))
    assert mw._kept_texts() == n
    call(mw, texts(n, n))
    assert mw._kept_texts() == n + min(n, 256)


def test_a_call_of_10_after_one_of_4096_keeps_at_most_10_and_256():
    mw = pii_middleware(Counting(), vault=Vault())
    call(mw, texts(4096))
    call(mw, texts(10, 5000))
    assert mw._kept_texts() == 10 + 256


def test_clear_drops_everything_kept():
    vault = Vault()
    mw = pii_middleware(Counting(), vault=vault)
    call(mw, texts(300))
    vault.clear()
    assert mw._kept_texts() == 0


@pytest.mark.parametrize("n", [256, 257, 512, 1024, 4096])
@pytest.mark.parametrize("async_", [False, True])
def test_a_conversation_runs_the_detector_once_per_new_text(n, async_):
    d = Counting()
    mw = pii_middleware(d, vault=Vault())
    conversation = texts(n)
    call(mw, conversation, async_=async_)
    assert d.runs == n
    for k in range(3):
        conversation.append("new message %d" % k)
        before = d.runs
        call(mw, conversation, async_=async_)
        assert d.runs - before == 1


@pytest.mark.parametrize("setting, value", [("sensitivity", 0.9), ("regex", False), ("keep_emoji", True), ("whole_words", True), ("strict_short_names", True)])
def test_each_setting_runs_the_detector_again(setting, value):
    d = Counting()
    vault = Vault()
    mw = pii_middleware(d, vault=vault)
    call(mw, ["Kim Minsu wrote"])
    call(mw, ["Kim Minsu wrote"])
    assert d.runs == 1
    setattr(d, setting, value)
    call(mw, ["Kim Minsu wrote"])
    assert d.runs == 2


def test_one_character_a_second_middleware_and_clear_each_run_the_detector_again():
    d = Counting()
    vault = Vault()
    mw = pii_middleware(d, vault=vault)
    call(mw, ["Kim Minsu wrote"])
    call(mw, ["Kim Minsu wrote."])
    assert d.runs == 2
    call(pii_middleware(d, vault=vault), ["Kim Minsu wrote"])
    assert d.runs == 3
    vault.clear()
    call(mw, ["Kim Minsu wrote"])
    assert d.runs == 4


def test_a_value_tagged_after_a_result_was_kept_is_masked_on_the_next_call():
    d = Counting()
    vault = Vault()
    mw = pii_middleware(d, vault=vault)
    assert call(mw, ["Kim Minsu met Lee Jisoo"]) == ["[PERSON_1] met Lee Jisoo"]
    vault.tag("PERSON", "Lee Jisoo")
    assert call(mw, ["Kim Minsu met Lee Jisoo"]) == ["[PERSON_1] met [PERSON_2]"]
    assert d.runs == 1


def test_clear_during_a_call_fails_it_and_nothing_kept_from_it_is_used():
    vault = Vault()
    d = Counting(vault)
    mw = pii_middleware(d, vault=vault)
    with pytest.raises(RuntimeError, match="cleared"):
        call(mw, ["Kim Minsu wrote"])
    d.clearing = None
    assert call(mw, ["Kim Minsu wrote"]) == ["[PERSON_1] wrote"]
    assert d.runs == 2


def test_a_conversation_past_256_texts_with_every_change_between_its_calls():
    d = Counting()
    vault = Vault()
    mw = pii_middleware(d, vault=vault)
    conversation = [t + (" Kim Minsu" if i % 50 == 0 else "") for i, t in enumerate(texts(300))]
    out = call(mw, conversation)
    assert d.runs == 300
    assert sum("[PERSON_1]" in t for t in out) == 6
    conversation.append("and Lee Jisoo")
    call(mw, conversation)
    assert d.runs == 301
    d.sensitivity = 0.7  # every text read again under the new setting
    call(mw, conversation)
    assert d.runs == 602
    vault.tag("PERSON", "Lee Jisoo")  # a value tagged between calls: masked without reading again
    out = call(mw, conversation)
    assert d.runs == 602
    assert out[300] == "and [PERSON_2]"
    vault.clear()  # a new generation: everything read again, numbered from 1
    out = call(mw, conversation)
    assert d.runs == 903
    assert out[0] == "message 0: hello [PERSON_1]"
    assert out[300] == "and Lee Jisoo"
