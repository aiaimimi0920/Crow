from hashlib import sha256
from pathlib import Path

import pytest

from scripts.analysis import city_size_fill_source as src


def table(en=False):
    if en:
        head = [
            [src.EN_TITLE],
            ["TableVI"],
            ["Cities", "90m2andBelow", "90-144m2", "Above144m2"],
            ["M/M", "Y/Y", "FixedBase"] * 3,
            [""] * 10,
        ]
        names = ("Beijing", "Wuhan", "Wenzhou", "Yichang")
        prefix = (
            "SalesPricesofResidentialBuildingsin70MediumandLarge-sizedCitiesinMay2017 "
            "NationalBureauofStatisticsofChina2017-06-19 ChainIndex:previousmonth=100"
        )
    else:
        head = [
            ["表6：2017年3月70个大中城市二手住宅分类价格指数"],
            ["城市", *src.BANDS],
            ["环比", "同比", "定基"] * 3,
            ["上月=100", "上年同月=100", "2015年=100"] * 3,
        ]
        names = src.TRAIN_CITIES
        prefix = "2017.04.18"
    city = dict(zip((0, 20, 45, 56), names, strict=True))
    rows = head + [
        [
            city.get(i, str(i)),
            "98",
            "123",
            "156",
            "99",
            "124",
            "154",
            "102",
            "105",
            "133",
        ]
        for i in range(70)
    ]
    if en:
        rows.append([""] * 10)
    return (
        prefix
        + "<table>"
        + "".join(
            "<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>" for row in rows
        )
        + "</table>"
    )


def decode(text, en=False):
    raw = text.encode()
    return src.decode(
        raw,
        "2017-05" if en else "2017-03",
        "2017-05" if en else "mar_s",
        {
            "sha256": sha256(raw).hexdigest(),
            "public_by_day": "2017-06-19" if en else "2017-04-18",
        },
    )


@pytest.mark.parametrize("en", [True, False])
def test_monthly_columns_only(en):
    got = decode(table(en), en)
    assert got == {
        b: dict.fromkeys(src.TRAIN_CITIES, x)
        for b, x in zip(src.BANDS, [98, 99, 102], strict=True)
    }


@pytest.mark.parametrize(
    "before,after",
    [
        ("上月=100", "上年=100"),
        ("表6", "表5"),
        ("北京", "温州"),
        ("2017.04.18", "2017.04.17"),
        (">98<", ">NaN<"),
        ("<td>123</td>", ""),
    ],
)
def test_reject_changed_copy(before, after):
    with pytest.raises(ValueError):
        decode(table().replace(before, after))


def test_require_matching_reprints(monkeypatch):
    s = {"observation_month": "2017-03", "public_by_day": "2017-04-18", "evidence": []}
    cache = {}
    for name, value in (("mar_s", "97"), ("mar_f", "98")):
        raw = table().replace(">98<", f">{value}<").encode()
        cache[name] = raw
        s["evidence"].insert(
            0,
            {
                "url": name,
                "sha256": sha256(raw).hexdigest(),
                "public_by_day": s["public_by_day"],
            },
        )
    monkeypatch.setattr(src, "_read", lambda url, *args: cache[url])
    with pytest.raises(ValueError, match="disagree"):
        src.collect(s, Path(), Path())
    cache["mar_s"] = cache["mar_f"]
    with pytest.raises(ValueError, match="bytes"):
        src.collect(s, Path(), Path())
