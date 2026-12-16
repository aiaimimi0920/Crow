"""Guard early Chinese, split and English table variants."""

from hashlib import sha256

import pytest

from scripts.analysis.city_precision_source import BANDS, EN_TITLE, NAMES, extract
from src.analysis.six_month.contracts import TRAIN_CITIES


def table(rows):
    return (
        "<table>"
        + "".join(
            "<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>" for row in rows
        )
        + "</table>"
    )


def panel(names):
    return [
        [c, "101.1", "105", "106", "99", "110", "120", "100", "120", "130"]
        for c in names
    ]


def page():
    header = [
        ["城市", *BANDS],
        ["环比", "同比", "定基"] * 3,
        ["上月=100", "去年同月=100", "2010年=100"] * 3,
    ]
    return "".join(
        table(
            [
                [f"表5：2014年7月70个大中城市二手住宅分类价格指数（{key}）"],
                *header,
                *panel(TRAIN_CITIES[i : i + 2]),
            ]
        )
        for i, key in [(0, "一"), (2, "二")]
    )


def read(text, month="2014-07"):
    raw = text.encode()
    return extract(raw, month, sha256(raw).hexdigest())


def test_split_and_repeated_pages_require_complete_exact_training_cities():
    result = read(page() * 2)
    for k, n in zip(BANDS, (101.1, 99, 100), strict=True):
        assert result[k] == dict.fromkeys(TRAIN_CITIES, n)
    with pytest.raises(ValueError, match="conflicting"):
        read(page() + page().replace("101.1", "101.2"))


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("表5", "表3"),
        ("2014年7月", "2014年8月"),
        ("二手住宅", "新建商品住宅"),
        ("去年同月=100", "错误"),
        ("90-144m2", "90-140m2"),
        ("环比", "同比"),
        ("101.1", "nan"),
        ("99", "0"),
        ("北京", "温州"),
    ],
)
def test_bad_tables(before, after):
    with pytest.raises(ValueError):
        read(page().replace(before, after, 1))


def test_2013_pre_header_unit_note():
    body = "表5：2013年7月70个大中城市二手住宅分类价格指数" + table(
        [["城市", *BANDS], ["环比", "同比", "定基"] * 3, *panel(TRAIN_CITIES)]
    )
    with pytest.raises(ValueError, match="basis"):
        read(body, "2013-07")
    assert read(body + "注：环比以上月价格为100", "2013-07")[BANDS[1]]["北京"] == 99


def test_english_requires_resale_title_mom_basis_and_expected_month():
    body = "CitiesinOctober2017ChainIndex:previousmonth=100" + table(
        [
            [EN_TITLE],
            ["TableVI"],
            ["Cities", "90m2andBelow", "90-144m2", "Above144m2"],
            ["M/M", "Y/Y", "FixedBase"] * 3,
            [""] * 10,
            *panel(NAMES),
        ]
    )
    assert read(body, "2017-10")[BANDS[0]]["武汉"] == 101.1
    for old in ("M/M", "October", "ChainIndex:previousmonth=100", "Second-Hand"):
        with pytest.raises(ValueError):
            read(body.replace(old, ""), "2017-10")
    with pytest.raises(ValueError, match="changed"):
        extract(body.encode(), "2017-10", "0" * 64)
