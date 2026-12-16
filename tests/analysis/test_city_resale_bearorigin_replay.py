import pytest

from tests.analysis.test_city_resale_bearexit_replay import LAST as PARENT
from tests.analysis.test_city_resale_bearexit_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gtv_replay import ROOT, context, ix, load, outcomes
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-bearorigin-20261216-v1.json"
SHA = "2da4f13c690aeaacabba393ae5ebb5898f5fed431de3c6d93109b44e4e93099e"


from tests.analysis.test_city_resale_bearvintage_replay import check_scores
from tests.analysis.test_city_resale_origin_replay import paths

KEYS = ("primary", "other48", "market16")


def verify(q, rows, keys, seq, fs, s, truth):
    for tag, batch in (("all", seq), ("recent", seq[-70:]), ("late", seq[-52:])):
        v = q[tag]
        check_scores(v, keys, batch, fs, s, truth, rows)
        data = [r for (t, k), r in rows.items() if t >= batch[0]]
        selected = [r for r in data if "P" in r["actions"]]
        for a in "PBCD":
            hits = [r for r in data if a in r["actions"]]
            assert v["audit"][a]["n"] == len(hits)
            assert v["audit"][a]["net"] == sum(r["net"] for r in hits)
            assert v["audit"][a]["adverse"] == sum(r["adverse"] for r in hits)
        peers = [
            r
            for r in data
            if "P" not in r["actions"]
            and any(x["origin"] == r["origin"] for x in selected)
        ]
        assert v["switchable"] == len({r["origin"] for r in peers})
        assert v["same_month"] == [len(peers), sum(r["net"] for r in peers)]
        for label, excluded in (
            ("outside", {"2014", "2021"}),
            ("no2015", {"2015"}),
            ("without_bs", {"北京", "深圳"}),
        ):
            kept = [
                r["net"]
                for r in selected
                if not {r["city"], r["origin"][:4]} & excluded
            ]
            assert v[label] == [len(kept), sum(kept)]
        for name, (n, net) in v["paths"].items():
            f, layer = name.split(":")
            actual = [
                r["net"] for r in data if r["signs"][0] == int(f) and r["last"] == layer
            ]
            assert (n, net) == (len(actual), sum(actual))
        assert sum(x[0] for x in v["paths"].values()) == len(data)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_bearorigin():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    before = load(PARENT, PARENT_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])

    def read(name):
        return load(name, doc["inputs"][name])

    path = paths(read, panel)
    sales = read("city-resale-selldown-20261215-v1.json")["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        book = {
            (r["origin"], r["city"]): r
            for j in ("joint", "market16")
            for r in sales[s]["results"][j]["ledger"]
        }
        for group in KEYS:
            keys = g["groups"][group]
            z = doc["publication_proxy"][s][group]
            base = {
                (r["origin"], r["city"]): r
                for r in before[s][group]["ledger"]
                if r["source"] == r["origin"]
            }
            rows = {(r["origin"], r["city"]): r for r in z["ledger"]}
            assert rows.keys() == base.keys() and len(rows) == len(z["ledger"])
            for (t, k), r in rows.items():
                ref = base[t, k]
                assert all(
                    ref[j] == r[j]
                    for j in (
                        "source",
                        "forecast",
                        "net",
                        "delta",
                        "adverse",
                        "counts",
                        "span",
                    )
                )
                prior = path[s, ix(t) - 1, k][0]
                v = [*path[s, ix(t), k], 1]
                assert v == r["signs"] and prior == r["prior"]
                start = len(v) - 1
                while start and v[start - 1] == 1:
                    start -= 1
                layer = "NUXZBLJAR"[start]
                assert layer == r["last"]
                if start == 4:
                    sale = book[t, k]
                    volume = sale["volume"]
                    assert sale["issued"] == r["issued"]
                    if volume:
                        assert volume["published"] < r["issued"]
                    assert r["sale"] == {
                        "credit": sale["credit"],
                        "cut": sale["cut"],
                        "volume": [volume["type"], volume["published"]]
                        if volume
                        else None,
                    }
                else:
                    assert r["sale"] is None
                acts = set()
                if all(n >= 3 and a > n / 2 and b > n / 2 for n, a, b in r["counts"]):
                    acts.add("C")
                    if start != 4:
                        acts.add("B")
                    if v[0] == 1:
                        acts.add("P")
                        if prior == -1:
                            acts.add("D")
                assert set(r["actions"]) == acts
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            for name in ("long", "short"):
                data = {
                    j: r
                    for j, r in rows.items()
                    if (r["span"] >= 6) == (name == "long")
                }
                verify(z[name], data, keys, seq, fs, s, truth)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
