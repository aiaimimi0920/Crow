"""A missing day cannot be interpreted as reopening or as zero pressure."""

import pytest

from scripts.analysis.city_resale_opening import compare, decide
from scripts.analysis.city_resale_opening_source import fields


def test_complete_days_and_contradiction():
    v = compare(["010", "200"], ["000"] * 4 + ["222"] * 3)
    assert v["pressure"] and v["ease"]
    assert decide({"actions": "P"}, v)["actions"] == "PBCD"
    assert decide({"actions": ""}, v)["actions"] == "C"
    raised = compare(["200"], ["010"] * 7)
    assert not raised["ease"]
    assert decide({"actions": "P"}, raised)["actions"] == "BD"


def test_no_backfill_or_zero_imputation():
    assert compare(["222"], ["000"] * 6 + ["00-"]) is None
    assert compare(["2-2"], ["000"] * 7) is None
    assert decide({"actions": "P"}, None)["actions"] == "D"
    assert fields(["2.00", "", "0"]) == "2-0"
    with pytest.raises(ValueError):
        fields(["0", "3.00", "0"])
    with pytest.raises(ValueError):
        compare(["000"], ["000"] * 6)
