"""Independent city-pair and settlement audit. No calls to the research implementation."""

from collections import Counter
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_landentry_replay import check_stats
from tests.analysis.test_city_resale_landorders_replay import LAST as PARENT
from tests.analysis.test_city_resale_landorders_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-landrelative-20261216-v1.json"
SHA = "74a95ddc0c3198cd34282927ad4f59391fa0cb75740cd5feaed01d477c803bc7"


def check_pairs(data, labels, record, exclude):
    near = {}
    switch = {}
    for t, batch in data.items():
        for k, (local, j, x) in batch.items():
            if k in exclude or not local:
                continue
            candidates = sorted(
                (abs(z - x), c)
                for c, (v, h, z) in batch.items()
                if not v and h == j and c not in exclude
            )
            if not candidates:
                continue
            b = candidates[0][1]
            near[t, k] = (b, sign(labels[t, k]) - sign(labels[t, b]))
            pairs = {}
            for _, b in candidates:
                options = [
                    u
                    for u, q in data.items()
                    if ix(u) + 6 <= ix(t)
                    and k in q
                    and b in q
                    and q[k][1] == q[b][1]
                    and q[b][0]
                    and not q[k][0]
                ]
                if options:
                    u = max(options)
                    pairs[b] = (
                        u,
                        (
                            sign(labels[t, k])
                            - sign(labels[t, b])
                            + sign(labels[u, b])
                            - sign(labels[u, k])
                        )
                        / 2,
                    )
            if pairs:
                switch[t, k] = pairs
    a, b = record["near"], record["switch"]
    assert len(near) == a["n"] == len(a["rows"])
    assert near == {(t, k): (c, v) for t, k, c, v in a["rows"]}
    assert sum(v for _, v in near.values()) == a["edge"]
    assert len(switch) == b["n"] == len(b["rows"])
    total = []
    for t, k, rows, v in b["rows"]:
        pairs = switch.pop((t, k))
        assert pairs == {c: (u, y) for c, u, y in rows}
        assert len(rows) == len(pairs)
        expected = sum(y for u, y in pairs.values()) / len(pairs)
        assert v == pytest.approx(expected)
        total.append(expected)
    assert b["edge"] == pytest.approx(fsum(total))


def verify(stage, windows, keys, forecasts, labels, prices, info, r):
    rows = {(x["origin"], x["city"]): x for x in r["ledger"]}
    assert len(rows) == len(r["ledger"])
    cases = {"joint": {}, "other": {}}
    shrink = []
    by_city = Counter()
    for w in windows:
        t = w["origin"]
        state = info[t]
        if len(state["firms"]) < 2:
            continue
        joint = all(x["both"] for x in state["firms"].values())
        batch = cases["joint" if joint else "other"][t] = {}
        m = ix(t) - (2 if stage == "initial" else 1)
        for k in keys:
            f = forecasts[stage, t, k]
            x = f["R"]
            if sign(x) != -1:
                continue
            local = k in state["local"]
            batch[k] = (local, sign(f["J"]), x)
            history = [prices.get(i, {}).get(k, 0) for i in range(m - 5, m + 1)]
            up = prod(history) > 10**18
            flags = {
                "P": up and joint and local,
                "B": up and joint,
                "C": up and local and not joint,
                "D": joint and local,
            }
            if not any(flags.values()):
                continue
            row = rows.pop((t, k))
            assert row["actions"] == "".join(a for a, on in flags.items() if on)
            assert row["issued"] == w["issued_on"] and row["forecast"] == x
            y = labels[t, k]
            assert sign(y) == row["net"]
            assert (
                sign(
                    prod(2 * prices[m][k] - 1 for m in range(ix(t) + 1, ix(t) + 7))
                    - 2000**6
                )
                == row["adverse"]
            )
            assert row["delta"] == pytest.approx(abs(y + x / 2) - abs(y - x), abs=1e-8)
            if flags["P"]:
                by_city[k] += sign(y)
            if flags["D"]:
                shrink.append((t, abs(y - x / 2) - abs(y - x)))
    assert not rows
    assert dict(by_city) == r["by_city"]
    assert sum(by_city.values()) - max([0, *by_city.values()]) == r["drop_city"]
    for tag, data in cases.items():
        check_pairs(data, labels, r[tag], set())
        if "北京" in keys:
            check_pairs(data, labels, r[tag + "_exclude"], {"北京"})
    for a in "PBCD":
        selected = [x for x in r["ledger"] if a in x["actions"]]
        check_stats(selected, r["audit"][a])
        for tag, i in (("all", 0), ("recent", -70)):
            v = r[tag]
            start = windows[i]["origin"]
            n = len(windows[i:]) * len(keys)
            assert n == v["n"]
            delta = fsum(x for t, x in shrink if t >= start) / n
            assert v["shrink_delta_pp"] == pytest.approx(delta, abs=1e-9)
            subset = [x for x in selected if x["origin"] >= start]
            s = v["scores"]
            assert s[a]["hits"] - s["R"]["hits"] == sum(x["net"] for x in subset)
            assert s[a]["coverage"] == s["R"]["coverage"]
            assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(
                fsum(x["delta"] for x in subset) / n, abs=1e-9
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_landrelative():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    orders = load(PARENT, PARENT_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    _, forecasts = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        for mode in ("0", "clean", "7"):
            source = orders[stage][mode]
            for name, r in doc["publication_proxy"][stage][mode].items():
                windows = g["windows"][0 if name == "primary" else 19 :]
                verify(
                    stage,
                    windows,
                    g["groups"][name],
                    forecasts,
                    labels,
                    prices,
                    source["states"],
                    r,
                )
                for tag in ("all", "recent"):
                    assert (
                        r[tag]["scores"]["D"]
                        == source["groups"][name][tag]["scores"]["D"]
                    )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
