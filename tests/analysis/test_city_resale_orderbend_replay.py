"""Compare independent fractional growth rates and rebuild same-origin choices."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod

import pytest

from tests.analysis.test_city_resale_devpulse_replay import KEYS, compare, totals
from tests.analysis.test_city_resale_devpulse_replay import LAST as PARENT
from tests.analysis.test_city_resale_devpulse_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_devquote_replay import verify_metrics, verify_pairs
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_landorders_replay import series
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-orderbend-20261216-v1.json"
SHA = "2b8cb0879f6bb554b9cf1d6c3fd15167ada5d07514b49ea23d02b7c8abe06960"


def signals(w, books):
    t = ix(w["origin"])
    issued = w["issued_on"]
    firms = {}
    for name, book in books.items():
        available = {m for m, (d, _, _) in book.items() if d < issued}
        months = [t - year - lag for year in [0, 12, 24] for lag in range(1, 7)]
        if not set(months[:12]) <= available:
            continue
        data = [book[m] for m in (months if set(months) <= available else months[:12])]
        pairs = []
        for j in range(0, len(data), 6):
            sums = [
                [sum(amounts[i] for _, amounts, _ in data[x : x + 3]) for i in range(2)]
                for x in (j, j + 3)
            ]
            pairs.append(sums)
        changes = [
            [
                Fraction(pairs[0][0][i], base[0][i])
                > Fraction(pairs[0][1][i], base[1][i])
                for i in range(2)
            ]
            for base in pairs[1:]
        ]
        firms[name] = {
            "blocks": pairs,
            "last": max(v[0] for v in data[:12]),
            "clean": not any(v[2] for v in data[:12]),
            "accelerates": all(changes[0]),
            "positive": min(
                Fraction(x, y) for x, y in zip(pairs[0][0], pairs[1][0], strict=True)
            )
            > 1,
            "both": len(data) == 18 and all(map(all, changes)),
        }

    def agreed(group, item="accelerates"):
        return sum(v[item] for v in group) == len(group) >= 2

    all_firms = list(firms.values())
    late = [
        v
        for v in all_firms
        if (date.fromisoformat(issued) - date.fromisoformat(v["last"])).days >= 8
    ]
    flags = [
        agreed(all_firms),
        agreed(all_firms, "positive"),
        agreed(late),
        agreed([v for v in all_firms if len(v["blocks"]) == 3], "both"),
    ]
    return {
        "firms": firms,
        "ready": len(firms) > 1,
        "clean": agreed([v for v in all_firms if v["clean"]]),
        "actions": "".join(a for a, flag in zip("PBCD", flags, strict=True) if flag),
    }


def candidates(g, stage, fs, truth, states, group):
    table = []
    windows = g["windows"]
    for i, w in enumerate(windows[20:], 20):
        t = w["origin"]
        u = windows[i - 1]["origin"]
        pool = []
        for k in g["groups"][group]:
            if max(fs[stage, t, k]["R"], fs[stage, u, k]["R"]) >= 0:
                continue
            for a in ("joint", "market16"):
                votes = [fs[stage, t, j]["R"] < 0 for j in g["groups"][a] if j != k]
                if votes.count(True) <= votes.count(False):
                    break
            else:
                pool.append(k)
        if len(pool) < 3:
            continue
        first, second = sorted(pool, key=lambda k: abs(fs[stage, t, k]["R"]))[:2]
        k = first if fs[stage, t, first]["R"] != fs[stage, t, second]["R"] else None
        now = "P" in states[t]["actions"]
        before = "P" in states[u]["actions"]
        table.append(
            {
                "origin": t,
                "keys": sorted(pool),
                "city": k,
                "ready": states[t]["ready"],
                "clean": states[t]["clean"],
                "pulse": now,
                "same": now and not before and states[u]["ready"],
                "lagged": before,
                "best": max(sign(truth[t, j]) for j in pool),
                "net": sign(truth[t, k]) if k else 0,
            }
        )
    return table


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_orderbend():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    books = series(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    groups = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        z = doc["publication_proxy"][s]
        windows = {w["origin"]: w for w in g["windows"]}
        states = {t: signals(w, books) for t, w in windows.items()}
        assert states == z["states"]
        for group in KEYS:
            keys = g["groups"][group]
            seq = [t for t, w in windows.items() if keys[0] in w["cities"]]
            table = candidates(g, s, fs, truth, states, group)
            timing = z["timing"][group]
            compare(timing, table)
            assert timing["quiet"] == totals(
                [v for v in table if v["ready"] and not v["pulse"]]
            )
            assert timing["missing"] == totals([v for v in table if not v["ready"]])
            assert timing["clean"] == totals([v for v in table if v["clean"]])
            q = z[group]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            assert len(rows) == len(q["ledger"])
            assert rows.keys() == {(r["origin"], r["city"]) for r in table if r["city"]}
            for (t, k), r in rows.items():
                assert r["actions"] == states[t]["actions"]
                assert (
                    r["issued"] == windows[t]["issued_on"]
                    and r["month"] == windows[t]["reference_month"]
                )
                assert r["stage"] == s and r["net"] == sign(truth[t, k])
                d = (
                    prod(2 * prices[j][k] - 1 for j in range(ix(t) + 1, ix(t) + 7))
                    - 2000**6
                )
                assert r["adverse"] == (d > 0) - (d < 0)
            verify_metrics(q, s, seq, keys, rows, fs, truth)
            groups[group].extend(rows.values())
    verify_pairs(groups, doc["publication_proxy"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
