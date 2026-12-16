"""A change in either series cannot substitute for a same-story pair."""

import os
from pathlib import Path

import pytest

from scripts.analysis.city_resale_selltape import durations, match


def quote(side, volume, period="W"):
    return {"period": period, "quote": side, "volume": volume, "id": "example"}


def test_partials_and_disagreement():
    closing = {"seller": -1, "volume": -1}
    assert match([quote(1, 1)], closing) == [0, 1, -1, -1]
    assert match([quote(1, 0)], {"seller": 1, "volume": 0}) == [0, 0, 0, 1]
    assert match([quote(1, 1, "L")], None) == [0, 0, 0, 0]
    assert match([quote(-1, -1), quote(1, 0)], None) == [0, 0, 0, 0]
    assert match([quote(-1, -1)], closing) == [-1, -1, -1, -1]


@pytest.mark.skipif(not os.getenv("CROW_DEALTIME_CACHE"), reason="needs local articles")
def test_outside_beijing():
    rows = durations(Path(os.environ["CROW_DEALTIME_CACHE"]))
    assert rows["广州", "2019-01-12"]["volume"] == "0"
    assert match([], rows["北京", "2017-12-12"]) == [0, 0, 0, -1]
