"""Check date shifts and leave-one-fold-out votes from the sealed basket membership."""

from collections import defaultdict
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine
from tests.analysis.test_city_resale_bearvintage_replay import check_scores
from tests.analysis.test_city_resale_synthgap_replay import LAST as PARENT
from tests.analysis.test_city_resale_synthgap_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_synthgap_replay import outside
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
)

LAST = "city-resale-synthturn-20261216-v1.json"
SHA = "3208589f69469e63a839dc8bc9239d3dd14a944417d4ab32fe210c9cef863bf5"


def check(r, a, s, fs, prev, dates, prices):
    for j in (
        "city",
        "origin",
        "stage",
        "issued",
        "month",
        "R",
        "h",
        "net",
        "half",
        "delta",
        "adverse",
    ):
        assert r[j] == a[j]
    k = r["city"]
    m = ix(r["month"])
    assert all(dates[j] <= r["issued"] for j in range(m - 3, m + 1))
    assert fs[s, prev, k]["R"] == r["old"]
    turn = r["old"] * r["R"] < 0
    assert turn == r["turn"]
    d = r["h"]
    v = {}

    def quarter(j, lag):
        return prod(prices[n][j] for n in range(m - 2 - lag, m + 1 - lag))

    for name, z in a["folds"].items():
        gap = [
            sum(
                w * (quarter(k, lag) - quarter(j, lag)) for j, w in z["weights"].items()
            )
            for lag in (0, 1)
        ]
        assert r["changes"][name] == gap[0] - gap[1]
        v[name] = z["near"][0] * d > 0 > z["near"][3] * d
    local = all(v.values())
    enabled = set()
    if local:
        enabled.add("P" if turn else "B")
        if turn and max(d * x for x in r["changes"].values()) < 0:
            enabled.add("C")
    if turn and "P" in a["actions"]:
        enabled.add("D")
    assert set(r["actions"]) == enabled
    single = [j for j in v if turn and not local and all(v[u] for u in v if u != j)]
    assert single == ([] if r["extra"] is None else [r["extra"]])


def counts(q, rows, batch):
    for a, parts in q["detail"].items():
        active = [
            r
            for r in rows
            if (r["extra"] is not None if a == "extra" else a in r["actions"])
        ]
        for k, d in (("up", 1), ("down", -1)):
            keep = [r for r in active if r["h"] == d]
            stat = parts[k]
            assert stat["n"] == len(keep)
            for name in ("net", "adverse", "half", "flip"):
                assert stat[name] == pytest.approx(
                    fsum(r["delta" if name == "flip" else name] for r in keep)
                )
        if a == "extra":
            continue
        v = q["audit"][a]
        assert v["net"] == sum(r["net"] for r in active)
        assert v["n"] == len(active)
        assert v["adverse"] == sum(r["adverse"] for r in active)
        assert v["early"] == sum(r["net"] for r in active if r["origin"] < batch[-5])
        assert v["drop_city"] == min(
            [v["net"]]
            + [
                sum(r["net"] for r in active if r["city"] != j)
                for j in {r["city"] for r in active}
            ]
        )
        assert v["drop_six"] == min(
            [v["net"]]
            + [
                sum(
                    r["net"] for r in active if not start <= ix(r["origin"]) < start + 6
                )
                for start in range(ix(batch[0]) - 5, ix(batch[-1]) + 1)
            ]
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_synthturn():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    previous = load(PARENT, PARENT_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        seq = [w["origin"] for w in g["windows"]]
        for group in GROUPS:
            keys = g["groups"][group]
            q = results[s][group]
            old = previous[s][group]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            assert len(rows) == len(q["ledger"])
            for r, a in zip(q["ledger"], old["ledger"], strict=True):
                check(r, a, s, fs, seq[seq.index(r["origin"]) - 1], dates, prices)
            pairs[group].extend(rows.values())
            whole = seq if group == "primary" else seq[19:]
            check_scores(
                q["outside"], keys, [t for t in whole if outside(t)], fs, s, truth, rows
            )
            check_scores(
                q["other"], [k for k in keys if k != "北京"], whole, fs, s, truth, rows
            )
            for tag, batch in (
                ("all", whole),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                assert q[tag]["original"] == old[tag]["scores"]["P"]
                check_scores(q[tag], keys, batch, fs, s, truth, rows)
                counts(
                    q[tag], [r for (t, k), r in rows.items() if t >= batch[0]], batch
                )
    for group, z in pairs.items():
        for g in results.values():
            assert g[group]["paired"] == combine(z)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
