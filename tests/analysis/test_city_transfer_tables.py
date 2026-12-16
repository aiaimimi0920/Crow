from hashlib import sha256

import pytest

from scripts.analysis import city_transfer_tables as src
from scripts.analysis.run_city_transfer_source import load, pages, verified
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import HOLDOUT_CITIES, TRAIN_CITIES


def raw_table():
    markets = [["城市", "环比", "同比"] * 2, ["上月=100", "上年同月=100"] * 2]
    detail = [
        ["城市", *src.BANDS],
        ["环比", "同比"] * 3,
        ["上月=100", "上年同月=100"] * 3,
    ]
    for k in src.CITIES:
        markets.append([k, "102.1", "110", "未选城市", "invalid", "xx"])
        detail.append([k, "98", "107", "102", "109", "101", "123"])

    def body(rows):
        return (
            "<table>"
            + "".join(
                "<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>" for row in rows
            )
            + "</table>"
        )

    return (
        "表2：2025年1月70个大中城市二手住宅销售价格指数"
        + body(markets)
        + "表4：2025年1月70个大中城市二手住宅销售价格分类指数（一）"
        + body(detail[:11])
        + "表4：2025年1月70个大中城市二手住宅销售价格分类指数（二）"
        + body(detail[:3] + detail[11:])
    )


def parsed(text):
    raw = text.encode()
    return src.read_page(raw, sha256(raw).hexdigest())


def test_only_declared_non_holdout_markets_and_correct_columns():
    page = parsed(raw_table())
    assert not set(src.EXTERNAL) & set(TRAIN_CITIES + HOLDOUT_CITIES)
    assert len(set(src.EXTERNAL)) == 12
    rows = src.market(page, "2025-01")
    assert set(rows) == set(src.CITIES)
    assert rows["成都"] == 102.1
    sizes = src.sizes(page, "2025-01")
    assert [sizes[b]["长沙"] for b in src.BANDS] == [98, 102, 101]
    out = verified([rows, rows.copy()], dict.fromkeys(TRAIN_CITIES, 102.1))
    assert set(out) == set(src.EXTERNAL)


@pytest.mark.parametrize(
    "before,after,fn",
    [
        ("天津", "济南", src.market),
        ("上月=100", "上年=100", src.market),
        ("表2", "表1", src.market),
        ("二手住宅", "新建商品住宅", src.market),
        ("（二）", "（一）", src.sizes),
        ("98", "-98", src.sizes),
        ("90-144m2", "90-145m2", src.sizes),
    ],
)
def test_ambiguous_or_different_series(before, after, fn):
    with pytest.raises(ValueError):
        fn(parsed(raw_table().replace(before, after)), "2025-01")


def test_agreement_applies_beyond_training_cities():
    first = dict.fromkeys(src.CITIES, 100)
    with pytest.raises(ValueError, match="disagree"):
        verified([first, {**first, "长沙": 101}], dict.fromkeys(TRAIN_CITIES, 100))
    with pytest.raises(ValueError, match="control"):
        verified([first], dict.fromkeys(TRAIN_CITIES, 101))


def test_reject_ambiguous_clock_and_unmatched_cache(tmp_path):
    with pytest.raises(ValueError, match="release"):
        pages(
            {
                "public_by_day": "2017-03-18",
                "evidence": [
                    {"public_by_day": "2017-03-20", "url": "x", "sha256": "x"}
                ],
            }
        )
    with pytest.raises(ValueError, match="cache entry"):
        load(tmp_path, "../other.html", "")
    with pytest.raises(ValueError, match="changed"):
        src.read_page(b"changed", "previous")


def test_english_requires_both_resale_heading_and_units():
    page = Tables()
    page.text = "CitiesinMay2017ChainIndex:previousmonth=100"
    label = "PriceIndicesofSecond-HandResidentialBuildings"
    page.tables = [
        (
            "",
            [
                ["Sales" + label + "in70LargeandMedium-SizedCities"],
                ["TableIV"],
                ["Cities", label] * 2,
                ["M/M", "Y/Y", "FixedBase"] * 2,
                [""] * 8,
                *[
                    [name, "101", "99", "110", "Other", "N/A", "", ""]
                    for name in src.EN_NAMES
                ],
            ],
        )
    ]
    assert src.market(page, "2017-05")["西安"] == 101
    page.text = "CitiesinMay2017"
    with pytest.raises(ValueError, match="unit"):
        src.market(page, "2017-05")
