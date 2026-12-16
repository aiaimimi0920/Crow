from collections import defaultdict
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine, totals
from tests.analysis.test_city_resale_devquote_replay import LAST as PARENT
from tests.analysis.test_city_resale_devquote_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_devquote_replay import (
    data,
    rebuild,
    verify_metrics,
    verify_pairs,
)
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

LAST = "city-resale-devgap-20261216-v1.json"
SHA = "a7bc7ab1ba20914c78f0af511b36316e47610f2ca521d5034494056a4334e622"


KEYS = ("primary", "other48", "market16")


def selection(v, rows):
    table = defaultdict(list)
    for r in rows:
        if "C" in r["actions"]:
            table[r["origin"]].append(r)
    result = []
    for t, batch in sorted(table.items()):
        n = sum("P" in r["actions"] for r in batch)
        if n:
            values = sorted(r["net"] for r in batch)
            result.append(
                [t, n, len(values), sum(values[-n:]), sum(values) * n / len(values)]
            )
    assert v["eligible"] == sum(map(len, table.values()))
    assert v["by_month"] == result
    assert v["expected"] == pytest.approx(fsum(r[-1] for r in result))
    assert v["best"] == sum(r[-2] for r in result)
    assert v["choices"] == sum(0 < r[1] < r[2] for r in result)


def expected(g, s, fs, prices, dates, days, src):
    records = {}
    for i, w in enumerate(g["windows"][20:], 20):
        prev = g["windows"][i - 1]
        t = w["origin"]
        m = ix(t) - (2 if s == "initial" else 1)
        assert (
            dates[m - 1]
            <= prev["issued_on"]
            < dates[m]
            <= w["issued_on"]
            < dates[m + 1]
        )
        q = rebuild(days, src, prev["issued_on"], w["issued_on"])
        levels = {k: prod(prices[j][k] for j in range(m - 3, m)) for k in w["cities"]}
        for k in w["cities"]:
            f = fs[s, prev["origin"], k]["R"]
            if not f or fs[s, t, k]["R"] >= 0:
                continue
            counts = []
            for name in ("joint", "market16"):
                other = [j for j in g["groups"][name] if j != k]
                counts.append(
                    [
                        len(other),
                        sum(fs[s, t, j]["R"] < 0 for j in other),
                        sum(levels[j] < levels[k] for j in other),
                    ]
                )
            if not all(a > n / 2 for n, a, b in counts):
                continue
            strong = all(b > n / 2 for n, a, b in counts)
            peer = q["votes"].get(k, [None, None])[1]
            acts = set()
            if peer is not None:
                if strong:
                    acts.add("C")
                    if peer < 0:
                        acts.add("P")
                    if peer > 0:
                        acts.add("B")
                if peer < 0:
                    acts.add("D")
            records[t, k] = (
                "first" if f > 0 else "repeat",
                counts,
                strong,
                levels[k],
                peer,
                acts,
                w["issued_on"],
                w["reference_month"],
            )
    return records


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_devgap():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    days, src = data(doc)
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    groups = defaultdict(lambda: defaultdict(list))
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        z = doc["publication_proxy"][s]
        records = expected(g, s, fs, prices, dates, days, src)
        for tag in ("first", "repeat"):
            joint = []
            for group in KEYS:
                keys = g["groups"][group]
                seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
                q = z[group][tag]
                rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
                assert rows.keys() == {
                    (t, k) for (t, k), v in records.items() if k in keys and v[0] == tag
                } and len(rows) == len(q["ledger"])
                for (t, k), r in rows.items():
                    assert (
                        r["layer"],
                        r["counts"],
                        r["strong"],
                        r["quarter"],
                        r["peer"],
                        set(r["actions"]),
                        r["issued"],
                        r["month"],
                    ) == records[t, k]
                    assert r["stage"] == s and r["net"] == sign(truth[t, k])
                    d = (
                        prod(2 * prices[j][k] - 1 for j in range(ix(t) + 1, ix(t) + 7))
                        - 2000**6
                    )
                    assert r["adverse"] == (d > 0) - (d < 0)
                verify_metrics(q, s, seq, keys, rows, fs, truth)
                for name, batch in (
                    ("all", seq),
                    ("recent", seq[-70:]),
                    ("late", seq[-52:]),
                ):
                    part = [r for (t, k), r in rows.items() if t >= batch[0]]
                    selection(q[name]["selection"], part)
                    assert q[name]["all_strong"] == totals(
                        [r for r in part if r["strong"]]
                    )
                    assert q[name]["quoted"] == totals(
                        [r for r in part if r["peer"] is not None]
                    )
                groups[tag][group].extend(rows.values())
                joint.extend(rows.values())
            selection(z["joint"][tag], joint)
    for tag, group_rows in groups.items():
        verify_pairs(
            group_rows,
            {
                s: {j: z[j][tag] for j in KEYS}
                for s, z in doc["publication_proxy"].items()
            },
        )
        for z in doc["publication_proxy"].values():
            assert z["joint"][tag]["paired"] == combine(
                [r for rows in group_rows.values() for r in rows]
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
