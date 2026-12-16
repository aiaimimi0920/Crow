import pytest

from scripts.analysis.city_resale_gapseed import CASES, UNKNOWN, decide, scenarios
from scripts.analysis.city_resale_gapseed_source import TITLE, completed
from scripts.analysis.city_revision_newhome_source import CITIES


def test_partial_pair_discarded_even_when_first_city_readable():
    def row(cells):
        return "<tr>" + "".join("<td>" + v + "</td>" for v in cells) + "</tr>"

    names = list(CITIES[:22]) + [str(i) for i in range(12)]
    html = "2012-03-19 14:42:06" + TITLE + "<table>"
    html += row(["城市", "新建商品住宅价格指数"] * 2) + row(
        ["环比", "同比", "定基"] * 2
    )
    for a, b in zip(names[::2], names[1::2], strict=True):
        html += row([a, "99.9", "100", "100", b, "100", "100", "100"])
    html += "<tr><td>" + CITIES[-1] + "</td><td>98.8</td>"
    assert list(completed(html.encode())) == names[:22]
    with pytest.raises(ValueError, match="different table"):
        completed(html.replace("环比", "同比").encode())
    with pytest.raises(ValueError, match="unexpected page"):
        completed(html.replace(TITLE, "新建住宅价格指数").encode())


def test_each_possible_missing_vote_is_fixed_and_original_unmodified():
    old = [{"origin": "2011-10-12", "events": [[k, 1, None, 1] for k in UNKNOWN]}]
    initial = {}
    new = {}
    for m, k in [(4, "无锡"), (6, "北京")]:
        t = f"2012-0{m}-12"
        old.append({"origin": t, "events": [[k, -1, None, 1]]})
        initial[t] = {"reference_month": f"2012-0{m - 2}", "issued_on": t}
    for m in ["2011-12", "2012-01", "2012-02", "2012-03", "2012-04"]:
        new[m] = ("2012-03-19", {"无锡": 999, "北京": 1002})
    cases = scenarios(old, initial, new)
    assert all(e[2] is None for w in cases["D"] for e in w["events"])
    assert [w["events"][0][2] for w in cases["B"]] == [None, True, False]
    for a in CASES:
        assert [e[2] for e in cases[a][0]["events"]] == [v == "1" for v in a[1:]]
    with pytest.raises(ValueError, match="different gaps"):
        scenarios(old[1:], initial, new)


def test_recovered_case_can_displace_a_previous_success():
    good = [("g", 1, True, 1)]
    bad = [("g", -1, True, -1)]
    data = {"B": [(-14, good), (-13, bad), (-7, good)], "D": [(-14, good), (-7, good)]}
    selected, held = decide(data, [(0, good)], "other", True)
    assert held == ["D"]
    assert [t for t, _, _ in selected["B"]] == [0, -7, -13]
    assert not decide(data, [(0, good)], "g", True)[1]
