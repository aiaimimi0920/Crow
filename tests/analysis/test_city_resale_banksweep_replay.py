"""Independent rank sweep, overlap removal, stress totals and pooled dual proofs."""

from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_bankfade_replay import LAST as FADE
from tests.analysis.test_city_resale_banklimit_replay import LAST as PARENT
from tests.analysis.test_city_resale_banklimit_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-banksweep-20261216-v1.json"
SHA = "f04772dfd63d6d7cb64948fcd15b0631effe4e155c7a23b7321edfbaef120f8c"


def decisions(match, cells):
    result = {}
    for k, others in match.items():
        if not others:
            continue
        f = cells[k]["forecast_pct"]["A"]
        prices = [cells[j]["forecast_pct"]["A"] for j in others]
        mixed = min(prices) <= f < max(prices)
        highs = sum(rank == "LH" and not smaller for rank, smaller in others.values())
        lows = sum(rank == "LH" and smaller for rank, smaller in others.values())
        full = len(others) == len(match) - 1
        sweep = highs + lows == len(others)
        opposite = all(rank == "HL" for rank, _ in others.values())
        actions = (
            ("P" if mixed and sweep else "")
            + ("B" if sweep else "")
            + ("C" if sweep and mixed and full else "")
            + ("D" if mixed and opposite else "")
        )
        result[k] = {
            "actions": actions,
            "up": 27720 * highs // len(others),
            "weak": 27720 * lows // len(others),
            "ties": len(match) - 1 - len(others),
            "price_ties": prices.count(f),
        }
    return result


def proof(q, rows, tag):
    def above(i, j):
        return rows[i]["up"] <= rows[j]["up"] and rows[i]["weak"] <= rows[j]["weak"]

    links = q["pairs"]
    assert len({i for edge in links for i in edge}) == 2 * len(links)
    for i, j in links:
        assert rows[i][tag] == 1 and rows[j][tag] == -1 and above(i, j)
    picked = set(q["selected"])
    others = set(range(len(rows))) - picked
    assert not any(above(i, j) for i in picked for j in others)
    assert (
        q["max_net"]
        == sum(r[tag] == 1 for r in rows) - len(links)
        == sum(rows[i][tag] for i in picked)
    )


def validate(stats, rows):
    known = {ix("2018-08"), ix("2021-06")}
    for name, radius in (("all", -1), ("excluded", 0), ("separate", 5)):
        banned = {i + j for i in known for j in range(-radius, radius + 1)}
        sub = [r for r in rows if ix(r["origin"]) not in banned]
        section = stats[name]
        assert len(sub) == section["n"]
        for tag in ("net", "adverse"):
            proof(section["bounds"][tag], sub, tag)
        for a in "PBCD":
            used = [r for r in sub if a in r["actions"]]
            ref = section["arms"][a]
            assert len(used) == ref["n"]
            for field in ("net", "adverse", "delta"):
                assert abs(fsum(r[field] for r in used) - ref[field]) < 1e-9
    if "years" in stats:
        assert stats["years"].keys() == {r["origin"][:4] for r in rows}
        for y, q in stats["years"].items():
            proof(q, [r for r in rows if r["origin"][:4] != y], "net")


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_sweep():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(FADE)["publication_proxy"]
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        labels = {}
        moves = {}
        book = {}
        for w in g["windows"]:
            t = w["origin"]
            flags = decisions(prior[stage]["match"][t], w["cities"])
            if flags:
                moves[t] = flags
            for k, c in w["cities"].items():
                ticks = [prices[ix(t) + d][k] for d in range(1, 7)]
                y = labels[t, k] = (prod(ticks) - 10**18) / 10**16
                if k in flags:
                    f = c["forecast_pct"]["A"]
                    book[t, k] = {
                        **flags[k],
                        "origin": t,
                        "net": -sign(y),
                        "adverse": -sign(prod(2 * v + 1 for v in ticks) - 2000**6),
                        "delta": abs(y + f / 2) - abs(y - f),
                    }
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        combined = []
        for group in ("primary", "other48", "market16"):
            keys = [(r["origin"], r["city"]) for r in z["audit"][group]["ledger"]]
            assert len(keys) == len(set(keys))
            assert set(keys) == {(t, k) for t, k in book if k in g["groups"][group]}
            rows = [book[key] for key in keys]
            validate(z["signal"][group]["stress"], rows)
            combined.extend(rows)
        validate(z["pooled"], combined)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
