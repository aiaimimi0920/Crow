"""Only the diagnosed D calendar counts may differ; compare every other field."""

import pytest

from tests.analysis.test_city_resale_gjshift_replay import ROOT, load

PARENT = "city-resale-alarmrank-20261216-v1.json"
PARENT_SHA = "ad1e4e2fa202fe2cba585cb57011aa2d54fc915e85fd2bf00e3ba1d70158031a"
LAST = "city-resale-rankrepair-20261216-v1.json"
SHA = "fcdbf35977ef0f6f7d72b9a9855de29b97bdec5d6362bd85a55ee89d1fa72e32"


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_only_d_calendar_changed():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    before = load(PARENT, PARENT_SHA)
    assert before["first_print"] == doc["first_print"]
    assert not before["passed"] and not doc["passed"]
    changes = doc["corrections"]
    assert len(changes) == 42
    for stage, width, tag, span, arm, old, new in changes:
        assert arm == "D" and new != old
        z = before["publication_proxy"][stage]
        ref = z if width == 36 else z[str(width)]
        r = ref["signal"][tag][span][arm]
        assert r["drop_six"] == old
        r["drop_six"] = new
    assert before["publication_proxy"] == doc["publication_proxy"]
