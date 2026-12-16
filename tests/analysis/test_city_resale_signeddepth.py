from datetime import date

import pytest

from scripts.analysis import city_resale_signeddepth as model
from scripts.analysis import run_city_resale_signeddepth as run


def test_later_identifier_not_a_publication_claim():
    prefix = "https://www.szfzx.org/article/"
    assert run.minted(prefix + "7C5EF419D8A511EFB86F20040FEAF840") == date(2025, 1, 22)
    with pytest.raises(ValueError):
        run.minted(prefix + "AAAAAAAAAAAA4AAABAAAAAAAAAAAAAAA")
    strict, base, changes, _ = run.history({"sources": {}, "code_sha256": {}})
    assert changes == [["2024-11", "2024-12-03", "2025-01-22"]]
    assert (
        strict["深圳"][date(2024, 11, 1)][0].public
        > base["深圳"][date(2024, 11, 1)][0].public
    )


def test_not_same_pairs():
    seq = [994] * 3 + [996, 995, 997]
    v = {"status": "ok", "net": 1, "pairs": [-1, 1, 1]}
    f = model.evidence(seq, v)
    assert f["P"] and not f["B"]
    v["pairs"] = [1, -1, 1]
    assert model.evidence(seq, v)["H"]
    assert not model.evidence([1000] * 3 + [1002] * 3, v)["B"]


def test_strict_boundary_and_no_roll_back():
    records = {
        date(2024, 11, 1): [
            model.activity.Record(
                date(2024, 11, 1), date(2024, 11, 30), date(2024, 12, 12), 5000
            )
        ]
    }
    info = {"issued_on": "2024-12-12", "reference_month": "2024-11"}
    assert model.aligned(records, info)["status"] == "missing_current"
    assert (
        model.aligned(records, {**info, "issued_on": "2024-12-13"})["status"] == "gap"
    )
    assert (
        model.aligned(
            records, {**info, "issued_on": "2024-12-13", "reference_month": "2024-10"}
        )["status"]
        == "stale"
    )
