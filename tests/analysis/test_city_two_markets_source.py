from copy import deepcopy

import pytest

from scripts.analysis.city_two_markets_source import (
    COMMERCIAL,
    EN,
    UNIVERSE,
    extract,
    reconcile,
)
from src.analysis.six_month.city_reference import Tables
from src.analysis.six_month.contracts import HOLDOUT_CITIES


def fixture(english=False):
    p = Tables()
    cities = list(UNIVERSE)
    if english:
        reverse = {v: k for k, v in EN.items()}
        cities = [reverse[k] for k in cities]
        p.feed("CitiesinMay2017 ChainIndex:previousmonth=100")
        header = [
            [
                "SalesPriceIndicesofCommercialResidentialBuildingsin70LargeandMedium-SizedCities"
            ],
            ["TableIII"],
            ["Cities", COMMERCIAL] * 2,
            ["M/M", "Y/Y", "FixedBase"] * 2,
            [""] * 8,
        ]
    else:
        header = [
            ["表1：2026年10月70个大中城市新建商品住宅销售价格指数"],
            ["城市", "环比", "同比", "累计"] * 2,
            ["上月=100", "上年同月=100", "上年同期=100"] * 2,
        ]
    body = [
        [a, "99.5", "88", "70", b, "100.1", "99", "90"]
        for a, b in zip(cities[::2], cities[1::2], strict=True)
    ]
    p.tables.append(("", header + body))
    return p


def test_original_column_only_and_no_holdout_values():
    p = fixture()
    p.tables[0][1].append([next(iter(HOLDOUT_CITIES)), "not read", "", ""] * 2)
    p.tables.append(deepcopy(p.tables[0]))
    d = extract(p, "2026-10")
    assert len(d) == 48 and d[UNIVERSE[0]] == 99.5 and d[UNIVERSE[1]] == 100.1
    p.tables[-1][1][3][1] = "99.4"
    with pytest.raises(ValueError, match="conflicting"):
        extract(p, "2026-10")


def test_commercial_only_and_units():
    p = fixture(True)
    assert set(extract(p, "2017-05")) == set(UNIVERSE)
    with pytest.raises(ValueError, match="English"):
        extract(p, "2017-06")
    p.tables[0][1][3][0] = "Y/Y"
    with pytest.raises(ValueError, match="English"):
        extract(p, "2017-05")
    p = fixture()
    p.tables[0][1][0][0] = p.tables[0][1][0][0].replace("商品", "")
    with pytest.raises(ValueError, match="missing"):
        extract(p, "2026-10")


def test_asterisk_is_not_a_generic_city_alias():
    p = fixture()
    body = p.tables[0][1][3:]
    for row in body:
        if "北京" in row:
            row[row.index("北京")] = "北京*"
    with pytest.raises(ValueError, match="missing"):
        extract(p, "2026-10")
    p.feed("环比以上月价格为100")
    p.tables[0] = (
        "表2：2013年6月70个大中城市新建商品住宅价格指数",
        [
            ["城市", "新建商品住宅价格指数"] * 2,
            ["环比", "同比", "定基"] * 2,
            *body,
        ],
    )
    assert "北京" in extract(p, "2013-06")


def test_reprint_and_prior_anchor_must_agree():
    ref = {
        "observation_month": "2026-10",
        "market_pages": {"a": "x", "b": "y"},
        "public_by_day": "2026-11-16",
    }
    p = fixture()
    p.tables[0][1][3][1] = "99.6"
    with pytest.raises(ValueError, match="copies"):
        reconcile(ref, [p, fixture()], None)
    anchor = {**ref, "snapshot_sha256": "a", "city_indices": {}}
    with pytest.raises(ValueError, match="anchor"):
        reconcile(ref, [p, p], anchor)
    p.tables[0][1].append(p.tables[0][1][3])
    with pytest.raises(ValueError, match="duplicate"):
        extract(p, "2026-10")
