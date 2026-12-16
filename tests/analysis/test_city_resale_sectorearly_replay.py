"""Separate quarter and per-city reconstruction, without production scoring."""

from collections import Counter
from math import fsum

import pytest

from tests.analysis.test_city_resale_labor_replay import (
    BASE,
    GROUPS,
    LAYER,
    MIRROR,
    ROOT,
    SPAN,
    cap_values,
    context,
    ix,
    load,
    outcomes,
    plans,
    references,
    sign,
)
from tests.analysis.test_city_resale_sectorjoint_replay import LAST as PARENT
from tests.analysis.test_city_resale_sectorjoint_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_sectorrate_replay import curve
from tests.analysis.test_city_resale_sectorwatch_replay import calendar, table

LAST = "city-resale-sectorearly-20261217-v1.json"
SHA = "ef03edc3eab0d90baef8db750a748c67ceae5ba09cb564382b49f39f1fda110c"
EARLY = "docs/analysis/six-month/nbs-sector-early-20261217.csv"


def verify_dates(issued, timeline):
    sources = calendar()
    for r in table(EARLY):
        m = r["period"]
        sources[ix(m)] = (
            m,
            {"below": True, "unlisted": False}.get(r["activity"]),
            int(r["orders"].replace(".", "")) if r["orders"] else None,
            {
                "paired": r["published"],
                "strict": "2023-02-03",
                "retrieved": r["retrieved"][:10],
            },
        )
    periods = {}
    for t, loan in curve(issued).items():
        if not loan or not loan["diff"][0] < 2 <= loan["diff"][1]:
            continue
        periods[t] = loan["quarters"][-1]
        p, a, _, d = sources[ix(t) - 2]
        m, b, n, e = sources[ix(t) - 1]
        day = max(d["paired"], e["paired"])
        assert day < issued[t] <= max(d["strict"], e["strict"])
        assert min(d["retrieved"], e["retrieved"]) > issued[t]
        expected = {}
        for name in ("observed", "00", "01", "10", "11"):
            pair = (
                {}
                if name == "observed"
                else dict(zip(("2012-12", "2013-01"), map(int, name), strict=True))
            )
            u, v = pair.get(p, a), pair.get(m, b)
            action = None
            if u is not None and v is not None:
                action = ""
                if v and n > 500:
                    action = "W" if u else "PW"
            expected[name] = action
        assert timeline[t] == {
            "quarter": periods[t],
            "issued": issued[t],
            "available": day,
            "strict_visible": False,
            "previous": a,
            "current": b,
            "orders": n,
            "actions": expected,
        }
    assert periods.keys() == timeline.keys()
    return periods


def verify_calls(q, periods, truth, values):
    months = {t for t, _ in values if t in periods}
    assert q["months"].keys() == months and q["n"] == len(values)
    for t in months:
        ops = [
            (v["cap"], truth[j])
            for j, v in values.items()
            if j[0] == t and v["cap"] > 0
        ]
        assert q["months"][t] == {
            "changes": len(ops),
            "net": -sum(sign(y) for x, y in ops),
            "loss": pytest.approx(
                fsum(abs(y + x / 2) - abs(x - y) for x, y in ops), abs=1e-9
            ),
        }
    for name, pair in q["cases"].items():
        for arm, r in pair.items():
            # Reconstruct event sets from the dated reports, not the runner's flags.
            dates = {"2021-06-12"}
            if arm == "W":
                dates.update(("2017-06-12", "2017-07-12", "2019-12-12"))
            if name == "01" or (arm == "W" and name == "11"):
                dates.add("2013-02-12")
            assert r["active"] == sorted(dates & months)
            losses, combined = [], []
            gains = Counter({periods[t]: 0 for t in months})
            hits = coverage = changes = joint = 0
            for j, v in values.items():
                x, y = v["cap"], truth[j]
                flip = j[0] in dates and x > 0
                z = -x / 2 if flip else x
                mix = z if x > 0 else v["fold"]
                if flip:
                    changes += 1
                    gains[periods[j[0]]] += int(sign(z) == sign(y)) - int(
                        sign(x) == sign(y)
                    )
                hits += sign(z) == sign(y)
                coverage += sign(z) != 0
                joint += sign(mix) == sign(y)
                losses.append(abs(z - y))
                combined.append(abs(mix - y))
            assert r["by_quarter"] == dict(gains) and gains.total() == r["net"]
            assert (hits, coverage, changes) == (r["hits"], r["coverage"], r["changes"])
            assert r["mae"] == pytest.approx(fsum(losses) / len(losses), abs=1e-10)
            if arm == "P":
                assert joint == r["joint_hits"]
                assert r["joint_mae"] == pytest.approx(
                    fsum(combined) / len(combined), abs=1e-10
                )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_early_turns():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    base, mirror, span = map(read, (BASE, MIRROR, SPAN))
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        result = doc["publication_proxy"][s]
        turns = verify_dates(issued, result["timeline"])
        assert len(turns) == (11 if s == "initial" else 12)
        for group in GROUPS:
            seq = list(issued) if group == "primary" else list(issued)[19:]
            values = cap_values(g["groups"][group], seq, s, group, fs, mirror, span)
            references(values, base[s][group], {"fold": "D"})
            verify_calls(result[group], turns, truth, values)
            assert not result["checks"][group]
    assert (
        not doc["historical_vintage_verified"]
        and doc["verified_forecast_accuracy"] is None
    )
    assert not doc["passed"]
