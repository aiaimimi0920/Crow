"""Only same-month new commercial homes, never subsidized or secondary substitutes."""

from hashlib import sha256

import pytest

from scripts.analysis.city_confirm_source import COMMERCIAL, extract

TITLE = "表1：2026年10月70个大中城市新建商品住宅销售价格指数"
NAMES = ["北京", "武汉", "温州", "宜昌"]
ROWS = [
    ["城市", "环比", "同比", "累计"] * 2,
    ["上月=100", "上年同月=100", "上年同期=100"] * 2,
]
DATA = [
    [NAMES[i], str(99 + i), "95", "94", NAMES[i + 2], str(101 + i), "99", "98"]
    for i in range(2)
]


def table(title=TITLE, rows=None):
    if rows is None:
        rows = ROWS + DATA
    return (
        title
        + "<table>"
        + "".join(
            "<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>" for row in rows
        )
        + "</table>"
    )


def read(s, month="2026-10"):
    raw = s.encode()
    return extract(raw, month, sha256(raw).hexdigest())


def test_both_panels_and_exact_copies_only():
    assert read(table(TITLE.replace("商品", "")) + table() * 2) == dict(
        zip(NAMES, range(99, 103), strict=True)
    )
    with pytest.raises(ValueError, match="conflicting"):
        read(table() + table().replace(">101<", ">102<"))


def test_old_inline_and_note():
    rows = [
        ["表2：2013年7月70个大中城市新建商品住宅价格指数"],
        ["城市", "新建商品住宅价格指数"] * 2,
        ["环比", "同比", "定基"] * 2,
    ]
    s = table("", rows + DATA)
    assert read(s + "环比以上月价格为100", "2013-07")["宜昌"] == 102
    with pytest.raises(ValueError, match="basis"):
        read(s, "2013-07")


def test_english_needs_commercial_and_month_and_basis():
    s = (
        table(
            "CitiesinOctober2017",
            [
                [
                    "SalesPriceIndicesofCommercialResidentialBuildingsin70LargeandMedium-SizedCities"
                ],
                ["TableIII"],
                ["Cities", COMMERCIAL] * 2,
                ["M/M", "Y/Y", "FixedBase"] * 2,
                [""] * 8,
                *DATA,
            ],
        )
        + "ChainIndex:previousmonth=100"
    )
    for cn, en in zip(NAMES, ("Beijing", "Wuhan", "Wenzhou", "Yichang"), strict=True):
        s = s.replace(cn, en)
    assert read(s, "2017-10")["武汉"] == 100
    assert read(s.replace("Beijing", "Beijing*"), "2017-10")["北京"] == 99
    for key in ("October", "previousmonth", "Commercial", "M/M"):
        with pytest.raises(ValueError):
            read(s.replace(key, ""), "2017-10")


@pytest.mark.parametrize(
    "old,new",
    [
        ("2026年10月", "2026年9月"),
        ("新建商品", "新建"),
        ("新建商品", "二手"),
        ("上月=100", "同比=100"),
        ("环比", "同比"),
        ("北京", "武汉"),
        ("北京", "缺"),
        (">99<", ">NaN<"),
        (">99<", ">0<"),
        ("70个", "15个"),
    ],
)
def test_reject_other_series_and_invalid_values(old, new):
    with pytest.raises(ValueError):
        read(table().replace(old, new))


def test_changed_raw_fails_closed():
    with pytest.raises(ValueError, match="changed"):
        extract(table().encode(), "2026-10", "0" * 64)
