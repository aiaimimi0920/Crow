from hashlib import sha256

import pytest

from scripts.analysis.city_bridge_source import BANDS, JUNE_HOSTS, collect, decode


def _html(month, part, cities):
    def row(values):
        return "<tr>" + "".join(f"<td>{x}</td>" for x in values) + "</tr>"

    heading = f"表5：2013年{month}月70个大中城市二手住宅分类价格指数"
    title = row([heading + "（" + part + "）"]) if part else ""
    body = row(["城市", *BANDS]) + row(["环比", "同比", "定基"] * 3)
    for city in cities:
        body += row([city, 99.8, 120, 110, 100.1, 130, 125, 101, 105, 106])
    return (
        "环比以上月价格为100"
        + ("" if part else heading)
        + "<table>"
        + title
        + body
        + "</table>"
    )


def _split():
    return _html(1, "一", ["北京", "武汉"]) + _html(1, "二", ["温州", "宜昌"])


def _jan(text):
    raw = text.encode()
    return decode(raw, "2013-01", "www.stats.gov.cn", sha256(raw).hexdigest())


def test_split_excludes_yoy_and_accepts_identical_copy():
    result = _jan(_split() * 2)
    assert [b["宜昌"] for b in result.values()] == [99.8, 100.1, 101]
    assert set(result[BANDS[0]]) == {"北京", "武汉", "温州", "宜昌"}


@pytest.mark.parametrize(
    "old,new",
    [
        ("环比以", "同比以"),
        ("表5", "表4"),
        ("（二）", ""),
        ("温州", "北京"),
        ("武汉", ""),
        ("99.8", "NaN"),
        ("定基", "同比"),
        ("144m2以上", "144m2以下"),
    ],
)
def test_bad_layout_or_value_rejected(old, new):
    with pytest.raises(ValueError):
        _jan(_split().replace(old, new))


def test_changed_copy_or_raw_digest_rejected():
    with pytest.raises(ValueError, match="conflicting"):
        _jan(_split() + _split().replace("99.8", "100.0"))
    with pytest.raises(ValueError, match="bytes"):
        decode(_split().encode(), "2013-01", "www.stats.gov.cn", "0" * 64)


def _june(tmp_path, other="99.8"):
    text = _html(6, "", ["北京", "武汉", "温州", "宜昌"])
    refs = []
    for i, host in enumerate(JUNE_HOSTS):
        raw = text.encode() if i == 0 else text.replace("99.8", other).encode("gb18030")
        (tmp_path / f"2013-06-{i}.html").write_bytes(raw)
        refs.append(
            {
                "url": f"https://{host}/",
                "sha256": sha256(raw).hexdigest(),
                "public_by_day": f"2013-07-{18 + i}",
            }
        )
    return {
        "observation_month": "2013-06",
        "public_by_day": "2013-07-19",
        "kind": "cross_checked_reprints",
        "evidence": refs,
    }


def test_two_encodings_and_later_day(tmp_path):
    ref = _june(tmp_path)
    assert collect(ref, tmp_path)["bands"][BANDS[-1]]["武汉"] == 101
    with pytest.raises(ValueError, match="premature"):
        collect({**ref, "public_by_day": "2013-07-18"}, tmp_path)
    with pytest.raises(ValueError, match="pinned pages"):
        collect({**ref, "evidence": ref["evidence"][:1]}, tmp_path)


def test_disagreement_fails_closed(tmp_path):
    with pytest.raises(ValueError, match="disagree"):
        collect(_june(tmp_path, "99.9"), tmp_path)
