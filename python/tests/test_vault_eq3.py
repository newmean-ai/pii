"""EQ3 of the 1.7.3 release standard (section 3.2), in this package: the differential cases of eq3_cases.py (the same
cases as js/test/eq3-cases.ts, checked by their digest), check (b) on every case (no plant left, every control byte for
byte, every placeholder held and restored to the value planted at its place), and check (a) on the fixed public
subset: what the plain vault API and the LangChain middleware return and send, the vault afterwards and what it
restores are those of BASE172, recorded in vault_eq3_base172.json. Check (a) on every case runs in the full run against
a BASE172 tree (training/scripts/sdk_checks/eq3_record.py)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

pytest.importorskip("langchain")

import newmean_pii  # noqa: E402
import newmean_pii.langchain  # noqa: E402,F401
from eq3_cases import cases, digest, subset  # noqa: E402
from eq3_run import check, run  # noqa: E402

BASE = json.loads(Path(__file__).with_name("vault_eq3_base172.json").read_text("utf-8"))
ALL = cases()


def test_the_cases_are_those_of_the_npm_generator():
    assert len(ALL) >= 20_000
    assert len(ALL) == BASE["cases"]
    assert digest(ALL) == BASE["digest"]
    assert digest(subset(ALL)) == BASE["subset_digest"]


def test_check_b_on_every_case():
    problems = []
    for c in ALL:
        outputs, vault, _ = run(c, newmean_pii)
        bad = check(c, outputs, vault)
        if bad:
            problems.append("%s (%s): %s" % (c["id"], c["entry"], bad))
    assert problems[:10] == []
    assert len(problems) == 0


def test_the_search_index_and_the_search_value_by_value_agree_on_every_case():
    # Vault.find searches through its index or, for few values and a long text, value by value (_vault._GRAM_VALUES,
    # _INDEX_VALUES): forced to one way and then the other, every case gives the same record
    from newmean_pii import _vault

    kept = (_vault._GRAM_VALUES, _vault._INDEX_VALUES)
    try:
        _vault._GRAM_VALUES, _vault._INDEX_VALUES = 0, 0
        indexed = [run(c, newmean_pii)[2] for c in ALL]
        _vault._GRAM_VALUES, _vault._INDEX_VALUES = 10**9, 10**9
        each = [run(c, newmean_pii)[2] for c in ALL]
    finally:
        _vault._GRAM_VALUES, _vault._INDEX_VALUES = kept
    differ = [c["id"] for c, a, b in zip(ALL, indexed, each) if a != b]
    assert differ[:10] == []


def test_check_a_on_the_fixed_subset():
    chosen = subset(ALL)
    assert len(chosen) == len(BASE["python"])
    differ = []
    for c, want in zip(chosen, BASE["python"]):
        _, _, record = run(c, newmean_pii)
        record["vault"] = hashlib.sha256(record["vault"].encode("utf-8")).hexdigest()
        if record != want:
            differ.append(c["id"])
    assert differ[:10] == []
