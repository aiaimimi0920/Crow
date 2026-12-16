import os
from hashlib import sha256
from pathlib import Path

import pytest

from scripts.analysis.city_resale_fundmap import REPORTS, local, matched
from tests.analysis.test_city_resale_bjfunding_source import sources as old
from tests.analysis.test_city_resale_fundtext_source import sources


def test_cross_city_panel():
    cities = {c for _, _, s, _ in REPORTS for c in s.split()}
    items = {**old(), **sources()}
    records = local(items, cities)
    assert len(records) == 9
    assert sum(map(len, records.values())) == 17
    with pytest.raises(ValueError, match="unmatched"):
        local(items, cities - {"武汉"})


def test_matched_does_not_borrow_beijing_or_opposite_calls():
    w = {
        "cities": {
            k: {"forecast_sign": {"A": h}, "observed_sign": y}
            for k, h, y in (("北京", 1, 1), ("甲", 1, 1), ("乙", 1, -1), ("丙", -1, -1))
        },
        "rows": {"甲": {"actions": "PB"}},
    }
    assert matched([w, w], set(w["cities"])) == {"-2": 1, "0": 2, "2": 1}


@pytest.mark.skipif(
    not os.environ.get("CROW_BJFUNDING_CACHE"), reason="requires newspaper cache"
)
def test_local_witnesses():
    from bs4 import BeautifulSoup

    cache = Path(os.environ["CROW_BJFUNDING_CACHE"])
    items = {**old(), **sources()}
    for k, _, _, marker in REPORTS:
        raw = (cache / ("4-8-" + k + ".article")).read_bytes()
        assert sha256(raw).hexdigest() == items[k]["sha256"]
        html = BeautifulSoup(raw.decode("utf8", errors="replace"), "html.parser")
        (body,) = html.select(".left_zw")
        assert any(marker in "".join(p.get_text().split()) for p in body.select("p")), k
