"""Publication and content boundaries for the early-credit diagnostic."""

import json
import os
import re
from hashlib import sha256
from pathlib import Path

import pytest

from scripts.analysis.city_resale_sectorearly import flags, parse, schedule
from scripts.analysis.run_city_resale_sectorearly import EARLY, EARLY_SHA
from tests.analysis.test_city_resale_sectorwatch_replay import HOME, table

RAW = (HOME / EARLY).read_bytes()


def test_inputs_and_scenarios():
    assert sha256(RAW).hexdigest() == EARLY_SHA
    data = parse(RAW)
    assert data["2012-12"]["below"] is data["2013-01"]["below"] is None
    assert data["2013-02"]["below"] is False
    assert flags(None, True, 530) is None
    assert flags(False, None, 530) is None
    assert flags(False, True, 500) == ""
    assert flags(True, True, 501) == "W"
    assert flags(False, True, 501) == "PW"
    for bad in (b"empty", b"qualitative", b"2017-06,", b"+08:00", b"53.0,"):
        with pytest.raises(ValueError):
            parse(RAW.replace(bad, b"bad", 1))


def test_same_day_rejected_and_shared_assumptions():
    book = parse(RAW)
    turns = {
        "2012Q4": ["2013-02-12", "2013-03-12"],
        "2017Q1": [],
        "2019Q3": [],
        "2021Q1": [],
    }
    tape = [(t, t, {}) for t in turns["2012Q4"]]
    a, b = schedule(tape, turns, book).values()
    assert a["actions"] == {"observed": None, "00": "", "01": "PW", "10": "", "11": "W"}
    assert b["actions"] == {"observed": None, "00": "", "01": "", "10": "", "11": ""}
    book["2013-01"]["paired"] = "2013-02-12"
    with pytest.raises(ValueError, match="clock"):
        schedule(tape, turns, book)


@pytest.mark.skipif(
    not os.getenv("CROW_SECTOR_EARLY"), reason="requires early releases"
)
def test_original_sections():
    from lxml import html

    cache = Path(os.environ["CROW_SECTOR_EARLY"])
    for row in table(EARLY):
        m = row["period"]
        f = cache / (m + ".html")
        raw = f.read_bytes()
        meta = json.loads(f.with_suffix(".json").read_bytes())
        assert row["url"] == meta["url"] and row["retrieved"] == meta["taken_at"]
        assert sha256(raw).hexdigest() == row["sha256"] == meta["sha256"]
        dom = html.fromstring(raw.decode("utf8"))
        title = f"{m[:4]}年{int(m[5:])}月中国非制造业商务活动指数为"
        assert dom.findtext(".//title").startswith(title)
        ps = ["".join(p.text_content().split()) for p in dom.xpath("//p")]
        assert ps[0].startswith(row["published"].replace("-", "/"))
        if row["activity"] == "empty":
            assert "无内容" in ps and "服务业" not in dom.text_content()
            continue
        (activity,) = {p for p in ps if "服务业商务活动指数为" in p}
        (orders,) = set(re.findall(r"服务业新订单指数为(\d+\.\d)%", "".join(ps)))
        assert orders == row["orders"]
        if row["activity"] == "unlisted":
            assert "房地产" not in activity
            assert any("房地产" in p and "新订单" in p for p in ps)
        elif row["activity"] == "qualitative":
            assert "房地产业、居民服务及修理业等行业企业业务总量比上月减少" in activity
        else:
            assert re.search("房地产业[^。；，]*(低于临界点|临界点以下)", activity)
