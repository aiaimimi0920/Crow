"""Recount both directions from all cities, not only the corrective actions."""

from collections import defaultdict
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_labor_replay import (
    BASE,
    GROUPS,
    LAYER,
    MIRROR,
    ROOT,
    SPAN,
    cap_values,
    check_scores,
    combine,
    context,
    dataset,
    ix,
    load,
    outcomes,
    plans,
    references,
    sign,
    timeline,
    verify_timing,
)
from tests.analysis.test_city_resale_labor_replay import (
    LAST as PARENT,
)
from tests.analysis.test_city_resale_labor_replay import (
    SHA as PARENT_SHA,
)

LAST = "city-resale-labordown-20261216-v1.json"
SHA = "6b150e83fbc3d9ea9883b60d8c00a804b9554756532078588487bc16eeea8c6b"

# Post-hoc diagnosis: (missed rallies, already positive monthly tick, job support,
# robust to six half ticks, misses ending before the last six origins).
MISSES = {
    "initial": {
        "primary": (0, 0, 0, 0, 0),
        "other48": (12, 0, 1, 9, 2),
        "market16": (6, 0, 0, 3, 2),
    },
    "revision": {
        "primary": (1, 1, 0, 0, 0),
        "other48": (14, 5, 2, 11, 3),
        "market16": (6, 1, 0, 3, 2),
    },
}


def missed_rallies(s, events, values, truth, prices):
    missed = [
        (t, k)
        for (t, k), v in values.items()
        if t in events and v["cap"] < 0 < truth[t, k]
    ]
    lag = 2 if s == "initial" else 1
    return (
        len(missed),
        sum(prices[ix(t) - lag][k] > 1000 for t, k in missed),
        sum("P" in events[t]["actions"] for t, _ in missed),
        sum(
            prod(2 * prices[j][k] - 1 for j in range(ix(t) + 1, ix(t) + 7)) > 2000**6
            for t, k in missed
        ),
        sum(ix(t) + 6 <= ix(max(events)) for t, _ in missed),
    )


def compare(q, times, keys, seq, values, s, issued, truth, prices):
    rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
    expected = set()
    matrix = [[0] * 3 for _ in range(3)]
    for t, info in times.items():
        for k in keys:
            v = values[t, k]
            h = sign(v["cap"])
            actual = sign(truth[t, k])
            matrix[h + 1][actual + 1] += 1
            if h != 1:
                continue
            expected.add((t, k))
            r = rows[t, k]
            assert ix(r["month"]) == ix(t) - (2 if s == "initial" else 1)
            assert r["issued"] == issued[t] and r["stage"] == s
            assert r["cap"] == v["cap"] and r["R"] == v["R"]
            assert r["value"] == -v["cap"] / 2 and r["net"] == -actual and r["h"] == 1
            assert r["y"] == pytest.approx(truth[t, k], abs=1e-10)
            upper = prod(2 * prices[m][k] + 1 for m in range(ix(t) + 1, ix(t) + 7))
            assert r["adverse"] == sign(2000**6 - upper)
            assert r["actions"] == info["actions"]
            for a in r["actions"]:
                v[a] = -v["cap"] / 2
    assert expected == rows.keys() and len(q["ledger"]) == len(expected)
    assert q["opportunity"] == {
        "n": len(keys) * len(times),
        "confusion": matrix,
        "hits": sum(matrix[i][i] for i in range(3)),
        "down": sum(row[0] for row in matrix),
    }
    verify_timing(q["timing"], times, list(rows.values()))
    check_scores(q, seq, keys, values, truth, rows)
    for tag, series in (("all", seq), ("recent", seq[-70:]), ("late", seq[-52:])):
        for a in "PBCD":
            loss = fsum(
                abs((v["cap"] / 2 if v[a] != v["cap"] else v["cap"]) - truth[t, k])
                for (t, k), v in values.items()
                if t >= series[0]
            )
            assert q[tag]["shrink"][a] == pytest.approx(
                loss / (len(keys) * len(series)), abs=1e-10
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_labordown():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    base, mirror, span = map(read, (BASE, MIRROR, SPAN))
    data = [dict(r, archive=max(r["published"], r["stamped"])) for r in dataset()]
    results = doc["publication_proxy"]
    pairs = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        assert not timeline(data, g, "retrieved")
        for clock in ("archive", "published"):
            events = timeline(data, g, clock)
            up = {t: dict(v) for t, v in events.items()}
            for v in events.values():
                x, y = sorted([v["large"], v["migrant"]])
                v["actions"] = (
                    "B" if y <= 0 else "BC" if x < 0 else "PBC" if x == 0 else "PBCD"
                )
            assert results[s][clock]["timeline"] == events
            for group in GROUPS:
                keys = g["groups"][group]
                seq = list(issued) if group == "primary" else list(issued)[19:]
                values = cap_values(keys, seq, s, group, fs, mirror, span)
                if clock == "archive":
                    assert (
                        missed_rallies(s, up, values, truth, prices) == MISSES[s][group]
                    )
                references(values, base[s][group], {"fold": "D"})
                q = results[s][clock][group]
                compare(q, events, keys, seq, values, s, issued, truth, prices)
                pairs[clock, group].extend(q["ledger"])
    for (clock, group), rows in pairs.items():
        for z in results.values():
            assert z[clock][group]["paired"] == combine(rows)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
