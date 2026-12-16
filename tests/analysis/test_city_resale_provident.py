import json
import os
from datetime import date
from pathlib import Path

import pytest

from scripts.analysis.city_resale_provident import decide, indicator, sources
from scripts.analysis.city_resale_provident_source import (
    ROOT,
    SHEET,
    extract,
    fuzhou,
    xiamen,
)


def test_balances_and_month_boundary():
    s = (
        "截至2015年5月31日厦门市住房公积金归集余额为1000万元住房公积金贷款余额为900万元"
        "公转商贷款余额50万元住房公积金贷款使用率为95%。"
    )
    assert xiamen(s)[0]["eligible"]
    assert not xiamen(s.replace("31日", "30日"))[0]["eligible"]
    assert not xiamen(s.replace("95%", "90%"))[0]["matches"]
    included = s.replace("公转商", "(含公转商").replace("50万元", "50万元)")
    assert xiamen(included.replace("95%", "90%"))[0]["eligible"]
    with pytest.raises(ValueError):
        xiamen(s.replace("1000万元", "1000元"))


def test_no_imputation_from_coefficient():
    assert fuzhou("住房公积金贷款流动性调节系数α为1.2") == []
    with pytest.raises(ValueError):
        fuzhou("福州住房公积金中心2025年1月、2月个人住房贷款使用率分别为73.73%。")


def test_no_early_use_or_backfill():
    issue = date(2020, 5, 12)
    book = {}
    for m, bp in (
        ("2019-01", 9000),
        ("2019-04", 9000),
        ("2020-01", 8999),
        ("2020-04", 9000),
    ):
        book[date.fromisoformat(m + "-01")] = {
            "posted": issue if m == "2020-04" else date(2020, 2, 1),
            "month": m,
            "rate_bp": bp,
            "eligible": True,
        }
    assert indicator(book, issue, issue, 0) is None
    assert indicator(book, issue, date(2020, 5, 19), 7) is None
    result = indicator(book, issue, date(2020, 5, 20), 7)
    assert result["votes"] == {"P": 1, "B": 1, "C": -1}
    signs = {"厦门": -1, "福州": 1, "宜昌": -1, "武汉": 0}
    assert decide(signs, {"厦门": result, "福州": result}) == {
        "厦门": {"actions": "PB"},
        "福州": {"actions": "C"},
        "宜昌": {"actions": "D"},
    }
    book[date(2020, 3, 1)] = dict(book[date(2020, 1, 1)], mode="included")
    assert indicator(book, issue, date(2020, 5, 20), 7) is None


def test_pinned_exclusions():
    data, _ = sources({"sources": {}})
    assert len(data["福州"]) == 12
    assert len(data["厦门"]) == 155
    assert [v["month"] for v in data["厦门"].values() if not v["eligible"]] == [
        "2019-12",
        "2015-05",
        "2014-05",
    ]


@pytest.mark.skipif(not os.getenv("CROW_FUND_CACHE"), reason="requires original pages")
def test_original_bulletins():
    assert extract(Path(os.environ["CROW_FUND_CACHE"])) == json.loads(
        (ROOT / SHEET).read_bytes()
    )
