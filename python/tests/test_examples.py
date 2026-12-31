# The examples in examples/ (agent_tool_results.py, mask_pdf.py) and mask_documents, run with the nano model and a
# scripted chat model instead of a hosted one, and the guide's speaker-label example as written in README.md and
# README.ko.md. Skips without langchain / pypdf / the local model copies.
import importlib.util
import json
import re
from pathlib import Path

import pytest

from conftest import SIZES, has_model, model_dir

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
GUIDES = {"README.md": "**Speaker labels.**", "README.ko.md": "**화자 라벨.**"}


def load(name):
    path = EXAMPLES / f"{name}.py"
    if not path.is_file():
        pytest.skip("examples/ is not next to the tests")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_agent_tool_results_example(nano):
    pytest.importorskip("langchain.agents.middleware")
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langchain_core.outputs import ChatGeneration, ChatResult

    from newmean_pii import Vault

    ex = load("agent_tool_results")
    seen = []

    class Model(GenericFakeChatModel):
        """Turn 1: look the customer up (by whatever the model was shown) and search tickets. Turn 2: answer."""

        def _generate(self, messages, *args, **kwargs):
            seen.append(list(messages))
            if not any(isinstance(m, ToolMessage) for m in messages):
                asked = next(m for m in messages if isinstance(m, HumanMessage)).content
                who = re.search(r"\[PERSON_\d+\]|Kim Minsu", asked).group(0)
                msg = AIMessage("", tool_calls=[
                    {"id": "c1", "name": "lookup_customer", "args": {"name": who}},
                    {"id": "c2", "name": "search_tickets", "args": {"query": "refund"}},
                ])
            else:
                msg = AIMessage(f"{who_of(messages)}'s refund is promised by Friday.")
            return ChatResult(generations=[ChatGeneration(message=msg)])

        def bind_tools(self, tools, **kwargs):
            return self

    def who_of(messages):
        return re.search(r"\[PERSON_\d+\]|Kim Minsu", next(m for m in messages if isinstance(m, HumanMessage)).content).group(0)

    vault = Vault()
    agent = ex.build_agent(Model(messages=iter([])), nano, vault)
    out = agent.invoke({"messages": [{"role": "user", "content": "What happened with Kim Minsu's refund?"}]})

    sent = json.dumps([[m.content for m in call] for call in seen], ensure_ascii=False)
    for value in ["minsu.kim@example.com", "lee.sora@example.com", "2345-6789"]:
        assert value not in sent, f"{value} reached the model"
    tool_results = [m.content for m in out["messages"] if isinstance(m, ToolMessage)]
    assert any("minsu.kim@example.com" in r for r in tool_results)  # the tool itself got the real name
    assert out["messages"][-1].content.endswith("refund is promised by Friday.")
    assert "[PERSON_" not in out["messages"][-1].content  # the answer came back with the name


def test_mask_documents(nano):
    pytest.importorskip("langchain_core.documents")
    from langchain_core.documents import Document

    from newmean_pii import Vault
    from newmean_pii.langchain import mask_documents

    docs = [Document(page_content="Write to kim@example.com.", metadata={"source": "t.txt"}), Document(page_content="")]
    out = mask_documents(docs, nano)
    assert out[0].page_content == nano.redact("Write to kim@example.com.").text and "[EMAIL]" in out[0].page_content
    assert out[0].metadata == {"source": "t.txt"} and out[1].page_content == ""
    assert docs[0].page_content == "Write to kim@example.com."
    vault = Vault()
    numbered = mask_documents(docs[:1], nano, vault=vault)
    assert "[EMAIL_1]" in numbered[0].page_content and vault.restore(numbered[0].page_content) == "Write to kim@example.com."
    with pytest.raises(TypeError):
        mask_documents(docs, nano, size="nano")


def _pdf(text):
    """A one-page PDF with one line of Helvetica text (enough for pypdf's text extraction)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def test_mask_pdf_example(nano, tmp_path):
    pytest.importorskip("pypdf")
    ex = load("mask_pdf")
    path = tmp_path / "t.pdf"
    path.write_bytes(_pdf("Contact: kim@example.com or 010-1234-5678"))
    pages = ex.masked_pages(str(path), nano)
    assert len(pages) == 1 and "kim@example.com" not in pages[0] and "[EMAIL]" in pages[0]


ALL_SIZES = ["nano", "small", "medium", "large"]


def _variant(size):
    """The default variant of create_redactor: q4e for large and medium, q4 for small and nano."""
    variant = "q4e" if size in ("medium", "large") else "q4"
    if SIZES and size not in SIZES:
        pytest.skip(f"PII_SIZES leaves out {size}")
    if not has_model(size, variant):
        pytest.skip(f"no {size} {variant} model copy")
    return variant


def _guide_example(name):
    """The first python block after the guide's speaker-label paragraph, and the output its comments give."""
    path = EXAMPLES.parent / name
    if not path.is_file():
        pytest.skip(f"{name} is not next to the tests")
    doc = path.read_text(encoding="utf-8")
    fence = "```python\n"
    code = doc[doc.index(fence, doc.index(GUIDES[name])) + len(fence) :]
    code = code[: code.index("```")]
    after_print = code[code.index("    print(") :].split("\n")[1:]
    return code, [line[2:] for line in after_print if line.startswith("# ")]


@pytest.mark.parametrize("guide", sorted(GUIDES))
@pytest.mark.parametrize("size", ALL_SIZES)
def test_speaker_label_example(guide, size, monkeypatch, capsys):
    """Python guide, Lists, "Speaker labels" (adapted from a field test by Kyle Oliver, Gnomai Advisory): the code runs
    as written and prints the output its comments give, with every size."""
    import newmean_pii

    variant = _variant(size)
    real = newmean_pii.create_redactor
    monkeypatch.setattr(newmean_pii, "create_redactor",
                        lambda *a, **kw: real(size, variant, *a, model_dir=model_dir(size), **kw))
    code, expected = _guide_example(guide)
    assert len(expected) == 4 and expected[0].startswith("[Speaker 1]: ")
    exec(compile(code, guide, "exec"), {"__name__": "guide_example"})
    # the text ends with a line break and print adds one
    assert capsys.readouterr().out == "\n".join(expected) + "\n\n"


@pytest.mark.parametrize("size", ALL_SIZES)
def test_level1_labels_with_the_full_name_on_the_block_list(size):
    """README, Labels: with LEVEL1_LABELS, a name on the block list in full is masked at every size, also where the
    model reads its surname as PERSON_L2 (medium and large, "Avery Moss"); the ordinary word stays."""
    from newmean_pii import LEVEL1_LABELS, create_redactor

    text = "Avery Moss will take the notes. Keep the moss off the north path."
    with create_redactor(size, _variant(size), model_dir=model_dir(size), labels=LEVEL1_LABELS,
                         block=[("Avery Moss", "PERSON")]) as redactor:
        assert redactor.redact(text).text == "[PERSON] will take the notes. Keep the moss off the north path."
