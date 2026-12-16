from collections import Counter
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_dipcap_replay import LAST as PARENT
from tests.analysis.test_city_resale_dipcap_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-bearvintage-20261216-v1.json"
SHA = "81168d1e71d277857bd0da6f3aad9781f97cd11a3ae7e221945256acf3cc3ae2"


KEYS = ("primary", "other48", "market16")


def runs(g, stage, fs):
    series = {}
    out = {}
    for w in g["windows"]:
        t = w["origin"]
        for k in w["cities"]:
            series[ix(t), k] = fs[stage, t, k]["R"]
            n = 0
            while series.get((ix(t) - n, k), 0) < 0:
                n += 1
            if n:
                out[ix(t), k] = n
    return out


def ballots(r, g, j, spans, prices, dates, fs, stage):
    t, k = r["origin"], r["city"]
    m = ix(t) - (2 if stage == "initial" else 1)

    def value(city):
        return prod(prices[u][city] for u in range(m - 2, m + 1))

    assert value(k) == r["quarter"]
    assert spans[ix(t), k] == r["span"]
    if j < 22:
        assert not r["actions"] and "matched" not in r
        return
    before = g["windows"][j - 3]["issued_on"]
    assert before < dates[m - 2] <= dates[m] <= r["issued"] < dates[m + 1]
    enabled = set("PBCD")
    for i, name in enumerate(("joint", "market16")):
        all_down = [
            city
            for city in g["groups"][name]
            if city != k and (ix(t) - 3, city) in spans
        ]
        keep = [
            city for city in all_down if (spans[ix(t) - 3, city] < 6) == (r["span"] < 6)
        ]
        a = sum(value(city) > 10**9 for city in keep)
        b = sum(fs[stage, t, city]["R"] > 0 for city in keep)
        c = sum(value(city) > 10**9 for city in all_down)
        assert r["matched"][i] == [len(keep), a, b]
        assert r["total"][i] == [len(all_down), c]
        if len(keep) < 3 or a <= len(keep) // 2:
            enabled -= set("PC")
        if len(keep) < 3 or b <= len(keep) // 2:
            enabled.discard("B")
        if len(all_down) < 3 or c <= len(all_down) // 2:
            enabled.discard("D")
    if value(k) <= 10**9:
        enabled.discard("C")
    assert set(r["actions"]) == enabled


def check_scores(q, keys, windows, fs, stage, truth, rows):
    cells = [(t, k) for t in windows for k in keys]
    assert len(cells) == q["n"]
    for a in "PBCD":
        s = q["scores"][a]
        data = []
        for t, k in cells:
            f = fs[stage, t, k]["R"]
            if a in rows.get((t, k), {}).get("actions", ""):
                f /= -2
            data.append((f, truth[t, k]))
        assert s["hits"] == sum(sign(f) == sign(y) for f, y in data)
        assert s["coverage"] == sum(bool(sign(f)) for f, y in data)
        assert s["mae"] == pytest.approx(
            fsum(abs(f - y) for f, y in data) / len(data), abs=1e-10
        )


def check_segment(rows, q):
    up = [r for r in rows if r["net"] == 1]
    assert q["n"] == len(rows)
    assert q["up"] == len(up)
    assert q["robust"] == sum(r["adverse"] == 1 for r in up)
    assert q["months"] == Counter(r["origin"][:7] for r in up)
    assert q["cities"] == len({r["city"] for r in up})
    assert q["early"] == sum(r["origin"] < "2025-12" for r in up)
    assert q["outside_2015"] == sum(r["origin"][:4] != "2015" for r in up)
    indices = [ix(r["origin"]) for r in up]
    assert q["outside_six"] == len(up) - max(
        (sum(i <= j < i + 6 for j in indices) for i in indices), default=0
    )
    for a in "PBCD":
        picked = [r for r in rows if a in r["actions"]]
        s = q["audit"][a]
        assert s["n"] == len(picked) and s["net"] == sum(r["net"] for r in picked)
        assert s["adverse"] == sum(r["adverse"] for r in picked)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_bearvintage():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for stage, g in panel.items():
        truth = outcomes(stage, g, prices, dates)
        spans = runs(g, stage, fs)
        for group in KEYS:
            keys = g["groups"][group]
            z = doc["publication_proxy"][stage][group]
            rows = {(r["origin"], r["city"]): r for r in z["ledger"]}
            assert len(rows) == len(z["ledger"])
            assert {(ix(t), k) for t, k in rows} == {
                (i, k) for i, k in spans if k in keys
            }
            for (t, k), r in rows.items():
                ballots(r, g, ix(t) - ix("2011-10"), spans, prices, dates, fs, stage)
                assert r["net"] == sign(truth[t, k])
                assert r["adverse"] == sign(
                    prod(2 * prices[ix(t) + j][k] - 1 for j in range(1, 7)) - 2000**6
                )
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                check_scores(z[tag], keys, batch, fs, stage, truth, rows)
                assert z[tag]["always_down"] == sum(
                    truth[t, k] < 0 for t in batch for k in keys
                )
                for name in ("long", "short"):
                    selected = [
                        r
                        for (t, k), r in rows.items()
                        if t >= batch[0] and (r["span"] >= 6) == (name == "long")
                    ]
                    check_segment(selected, z[tag]["strata"][name])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
