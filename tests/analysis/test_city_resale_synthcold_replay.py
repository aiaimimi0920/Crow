"""Reconstruct simplified forecasts directly from monthly tick products and counts."""

from collections import defaultdict
from math import fsum

import pytest

from tests.analysis.test_city_resale_synthflow_replay import (
    BASE,
    MIRROR,
    SPAN,
    TWIN,
    cap_values,
    check_route,
    check_scores,
    combine,
    references,
    verify_flow,
)
from tests.analysis.test_city_resale_synthflow_replay import (
    LAST as FLOW,
)
from tests.analysis.test_city_resale_synthflow_replay import (
    SHA as FLOW_SHA,
)
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)

LAST = "city-resale-synthcold-20261216-v1.json"
SHA = "b58280470d5c6e50bf21216da973b9e92242155b9398fc3c05a2f2258abe7d7d"
ANCHOR = "city-resale-shockproof-20261215-v2.json"


def calculate(prices, m, k, pool, others):
    a, b, c = [prices[i][k] for i in (m - 2, m - 1, m)]
    change = a * b * c - 10**9
    base = change / 10**7 if (c - 1000) * change >= 0 else -change / (2 * 10**7)

    def price(keys):
        votes = [sign(prices[m][j] - 1000) for j in keys]
        threshold = {16: 11, 52: 35, 67: 45}[len(keys)]
        assert k not in keys
        return -base / 2 if base and votes.count(-sign(base)) >= threshold else base

    return {
        "last": sign(c - 1000),
        "three": sign(change),
        "cold": base,
        "market": price(pool),
        "all_other": price(others),
    }


def rebuild(s, g, twins, report, prices, dates, truth):
    small = set(g["groups"]["market16"])
    large = set(g["groups"]["other48"]) | set(g["groups"]["primary"])
    table = {}
    for name, keys, pool in (("market52", large, small), ("market16", small, large)):
        ledger = {}
        vals = []
        for w in twins[19:]:
            t = w["origin"]
            m = ix(t) - (2 if s == "initial" else 1)
            assert all(dates[j] <= w["issued_on"] for j in (m - 2, m - 1, m))
            for k in keys:
                x = table[t, k] = calculate(prices, m, k, pool, (small | large) - {k})
                n = x["market"]
                l = w["cities"][k]["forecast_pct"]["T"]
                if sign(n) != sign(l):
                    ledger[t, k] = (n, l)
                vals.append((n, truth[t, k]))
        old = report[name]
        assert ledger == {
            (r["origin"], r["city"]): (r["N"], r["L"]) for r in old["ledger"]
        }
        for tag, v in (("all", vals), ("recent", vals[-70 * len(keys) :])):
            a = old[tag]["scores"]["N"]
            assert a["hits"] == sum(sign(n) == sign(y) for n, y in v)
            assert a["directional_n"] == sum(bool(sign(n)) for n, _ in v)
            assert a["mae_pp"] == pytest.approx(
                fsum(abs(n - y) for n, y in v) / len(v), abs=1e-10
            )
    assert len(table) == 68 * 156
    return table


def verify_parts(q, rows):
    verify_flow(q["all"], rows)
    yes = [r for r in rows if r["win"]]
    verify_flow(q["win"], yes)
    verify_flow(q["held"], [r for r in yes if r["cap"] > 0])
    rest = [r for r in yes if r["cap"] < 0]
    verify_flow(q["remaining"], rest)
    verify_flow(
        q["changed_pool"],
        [r for r in rest if r["trace"][-1]["market"] * r["trace"][-1]["all_other"] < 0],
    )


def verify_event(r, x, y, v, old):
    assert r["trace"] == [x, y]
    why = "cumulative"
    if y["three"] > 0 and y["last"] < 0:
        why = "last"
    if y["cold"] > 0:
        why = "market"
    if y["market"] >= 0:
        why = "later"
    assert r["mechanism"] == why
    assert r["release"] == (
        x["cold"] < 0 < x["market"] and not y["cold"] < 0 < y["market"]
    )
    local = why == "last" and x["cold"] > 0 and v["cap"] < 0
    vote = "P" in old["actions"]
    mask = {
        (False, False): "",
        (True, False): "C",
        (True, True): "PBC",
        (False, True): "BD",
    }[local, vote]
    assert r["actions"] == mask
    assert r["value"] == (min(abs(v["R"]) / 2, -v["cap"]) if mask else v["cap"])
    for a in mask:
        v[a] = r["value"]
    for a in (
        "origin",
        "city",
        "stage",
        "month",
        "issued",
        "R",
        "prior",
        "pair",
        "cap",
        "path",
        "votes",
        "win",
        "net",
        "adverse",
        "y",
    ):
        assert r[a] == old[a]


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_synthcold():
    doc = load(LAST, SHA)
    assert doc["inputs"][FLOW] == FLOW_SHA

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    prior, anchor, paired, base, mirror, span = map(
        read, (FLOW, ANCHOR, TWIN, BASE, MIRROR, SPAN)
    )
    allrows = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        twins = paired[s]["windows"]
        table = rebuild(s, g, twins, anchor[s]["results"], prices, dates, truth)
        origins = [w["origin"] for w in g["windows"]]
        peers = sorted(g["groups"]["other48"])
        for group in GROUPS:
            q = results[s][group]
            keys = g["groups"][group]
            seq = origins if group == "primary" else origins[19:]
            values = cap_values(keys, seq, s, group, fs, mirror, span)
            references(values, base[s][group], {"fold": "D"})
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            old = {(r["origin"], r["city"]): r for r in prior[s][group]["ledger"]}
            expected = {
                (t, k)
                for i, t in enumerate(origins[22:], 22)
                for k in keys
                if twins[i - 1]["cities"][k]["forecast_pct"]["T"]
                > 0
                > twins[i]["cities"][k]["forecast_pct"]["T"]
            }
            assert old.keys() == rows.keys() == expected and len(rows) == len(
                q["ledger"]
            )
            for j, r in rows.items():
                t, k = j
                i = origins.index(t)
                check_route(
                    old[j],
                    i,
                    fs,
                    s,
                    prices,
                    origins,
                    values[j].copy(),
                    truth,
                    peers,
                    twins,
                )
                verify_event(r, table[origins[i - 1], k], table[j], values[j], old[j])
            for why in ("later", "market", "last", "cumulative"):
                verify_parts(
                    q["causes"][why],
                    [r for r in rows.values() if r["mechanism"] == why],
                )
            verify_parts(q["release"], [r for r in rows.values() if r["release"]])
            check_scores(q, seq, keys, values, truth, rows)
            allrows[group].extend(rows.values())
    for group, rows in allrows.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
