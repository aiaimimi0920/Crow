from hashlib import sha256

import pytest

from scripts.analysis.city_wuhan_district_source import BASE, extract, public_day
from scripts.analysis.city_wuhan_source import DISTRICTS, NOTE, reconcile


def test_later_of_reissue_and_notice():
    assert public_day("202001/t20200109_715432.shtml", "2017-10-18") == "2020-01-09"
    assert public_day("202001/t20200109_715432.shtml", "2020-01-10") == "2020-01-10"
    with pytest.raises(ValueError, match="invalid bulletin"):
        public_day("202003/t20200109_715432.shtml", "2017-10-18")


def test_two_residential_columns_only():
    rows = [
        ["区域", "商品住房", "写字楼", "商业", "其他", "合计"],
        ["成交套数", "成交面积"] * 5,
    ]
    for name in DISTRICTS:
        rows.append([name, "1", "80.11", "2", "20", "0", "0", "0", "0", "3", "100.11"])
    rows.extend(
        [
            ["合计", "15", "1201.65", "30", "300", "0", "0", "0", "0", "45", "1501.65"],
            ["面积单位：平方米"],
            [NOTE],
        ]
    )
    raw = (
        "<table>"
        + "".join("<tr><td>" + "</td><td>".join(row) + "</td></tr>" for row in rows)
        + "</table>"
    ).encode()
    sale = dict(
        snapshot_sha256=sha256(raw).hexdigest(),
        observation_month="2017-09",
        published_at="2017-10-18",
        source_url=BASE + "202001/t20200109_715432.shtml",
        **reconcile(rows, "2017-09"),
    )
    r = extract(raw, sale)
    assert r["by"] == "2020-01-09" and r["values"] == {k: [1, 8011] for k in DISTRICTS}
    with pytest.raises(ValueError, match="changed district"):
        extract(raw + b" ", sale)
    with pytest.raises(ValueError, match="totals"):
        extract(raw, dict(sale, usable=False))
