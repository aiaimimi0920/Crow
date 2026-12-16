"""Only supported resale size tables may contribute to the study."""

from hashlib import sha256

import pytest

from scripts.analysis.city_breadth_source import BANDS, extract
from src.analysis.six_month.contracts import TRAIN_CITIES


def page(suffix=None):
    rows = []
    for i, part in enumerate(("一", "二")):
        rows.append(
            f"表4：2025年2月70个大中城市二手住宅销售价格分类指数（{part}）<table>"
        )
        headers = ["环比", "同比"]
        units = ["上月=100", "上年同月=100"]
        extra = []
        if suffix:
            headers.append(suffix[0])
            units.append(suffix[1])
            extra.append("106")
        grid = [["城市", *BANDS], headers * 3, units * 3]
        for city in (*TRAIN_CITIES[2 * i : 2 * i + 2], "其他"):
            grid.append(
                [
                    city,
                    *[
                        x
                        for val in ("99.4", "101.2", "100.0")
                        for x in (val, "110", *extra)
                    ],
                ]
            )
        for row in grid:
            rows.append("<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>")
        rows.append("</table>")
    return "".join(rows).encode()


def ref(raw):
    return {
        "observation_month": "2025-02",
        "source_url": "https://www.stats.gov.cn/sj/zxfb/202503/t20250315_1234567.html",
        "snapshot_sha256": sha256(raw).hexdigest(),
    }


@pytest.mark.parametrize(
    "suffix", [None, ("定基", "2020年=100"), ("1-2月平均", "上年同期=100")]
)
def test_compact_fixed_and_average_layouts(suffix):
    raw = page(suffix)
    found = extract(raw, ref(raw))
    for k, expected in zip(BANDS, (99.4, 101.2, 100.0), strict=True):
        assert found[k] == dict.fromkeys(TRAIN_CITIES, expected)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("二手住宅", "新建商品住宅"),
        ("2025年2月", "2025年1月"),
        ("（一）", "（二）"),
        ("上月=100", "上年=100"),
        ("环比", "同比"),
        ("90-144m2", "90-120m2"),
        ("北京", "宜昌"),
        ("武汉", "其他"),
        ("99.4", "nan"),
        ("99.4", "0"),
    ],
)
def test_reject_ambiguous_size_series(before, after):
    raw = page().replace(before.encode(), after.encode(), 1)
    with pytest.raises(ValueError):
        extract(raw, ref(raw))


def test_block_changed_source_even_if_structure_still_matches():
    raw = page()
    with pytest.raises(ValueError, match="pinned"):
        extract(raw + b" ", ref(raw))


def test_identical_repeated_tables_only():
    raw = page(("累计", "上年同期=100"))
    assert extract(raw * 2, ref(raw * 2)) == extract(raw, ref(raw))
    changed = raw + raw.replace(b"99.4", b"99.5", 1)
    with pytest.raises(ValueError, match="conflicting"):
        extract(changed, ref(changed))
