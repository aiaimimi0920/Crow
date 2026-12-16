"""Rebuild next-month eligibility and compare both targets to seven raw indices."""

from collections import Counter
from math import prod

import pytest

from tests.analysis.test_city_resale_dipbalance_replay import LAST as PARENT
from tests.analysis.test_city_resale_dipbalance_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_dipquant_replay import check
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_landentry_replay import check_stats
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-dipcarry-20261216-v3.json"
SHA = "7b7820f7367ab4f144bed531b8da807dbcd08dfb69147a110ea1b3fc7608e11c"
KEYS = ("primary", "other48", "market16")


def controls(g, prior, prices, fs):
    events = {
        (r["origin"], r["city"]): "P" in r["actions"]
        for key in KEYS
        for r in prior[key]["ledger"]
    }
    by_city = {k: key for key in KEYS for k in g["groups"][key]}
    actions = {}
    matches = {}
    for (t, k), selected in events.items():
        actions[t, k] = "PB" if selected else "B"
        if not selected:
            continue
        v = fs["revision", t, k]["R"]
        choices = []
        for j, key in by_city.items():
            f = fs.get(("revision", t, j))
            if not f or f["R"] >= 0 or prices[ix(t) - 1][j] >= 999 or (t, j) in events:
                continue
            choices.append((abs(v - f["R"]), j))
            if key == by_city[k]:
                actions.setdefault((t, j), "C")
        same = [pair for pair in choices if by_city[pair[1]] == by_city[k]]
        if same:
            actions[t, min(same)[1]] = "CD"
        matches[t, k] = {
            name: min(rows)[1] if rows else None
            for name, rows in (("nearest", same), ("cross", choices))
        }
    return actions, matches


def verify(rows, v, labels, matches):
    for a in "PBCD":
        selected = sorted(
            [r for r in rows if a in r["actions"]], key=lambda r: r["origin"]
        )
        check_stats(selected, v["audit"][a])
        if "all" in v:
            for tag in ("all", "recent"):
                part = [
                    r for r in selected if tag == "all" or r["origin"][:7] >= "2020-07"
                ]
                s = v[tag]["scores"]
                assert s[a]["hits"] - s["R"]["hits"] == sum(r["net"] for r in part)
                assert s[a]["coverage"] == s["R"]["coverage"]
                assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(
                    sum(r["delta"] for r in part) / v[tag]["n"], abs=1e-9
                )
    active = [r for r in rows if "P" in r["actions"]]
    check(
        [
            r
            for r in active
            if all(
                abs(ix(r["origin"]) - ix(cut)) >= 6 for cut in ("2020-12", "2022-12")
            )
        ],
        v["outside"],
    )
    for mode, c in v.get("comparisons", {}).items():
        pairs = []
        for r in active:
            t, k = r["origin"], r["city"]
            j = matches[t, k][mode]
            if j:
                pairs.append([t, k, j, r["net"], sign(labels[t, j])])
        assert sorted(c["pairs"]) == sorted(pairs)
        assert c["own"] == sum(p[3] for p in pairs)
        assert c["other"] == sum(p[4] for p in pairs)
        assert c["unmatched"] == len(active) - len(pairs)


def compare(v, rows, prices, fs, months):
    data = []
    for r in rows:
        if "P" not in r["actions"]:
            continue
        t, k = r["origin"], r["city"]
        u = months.get(ix(t) + 1)
        item = {"origin": t, "city": k, "next": u}
        if u:
            ticks = [prices[ix(t) + j][k] for j in range(1, 8)]
            a, b = [sign(prod(ticks[j : j + 6]) - 1000**6) for j in range(2)]
            item.update(
                kept=fs["initial", u, k]["R"] < 0,
                ticks=ticks,
                first=a,
                second=b,
                shared=sign(prod(2 * q - 1 for q in ticks[1:6]) - 2000**5),
            )
        data.append(item)
    assert v["details"] == data
    actual = [r for r in data if r["next"]]
    assert v["missing"] == len(data) - len(actual)
    assert v["not_down"] == sum(not q["kept"] for q in actual)
    assert v["shared"] == sum(q["shared"] for q in actual)
    assert v["pairs"] == Counter(
        "".join("+" if r[k] > 0 else "-" for k in ("first", "second")) for r in actual
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_dipcarry():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = load(PARENT, PARENT_SHA)
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    actions, matches = controls(
        panel["revision"], source["publication_proxy"]["revision"], prices, fs
    )
    for stage, g in panel.items():
        months = {ix(w["origin"]): w["origin"] for w in g["windows"]}
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        expected = {}
        for (t, k), a in actions.items():
            u = t if stage == "revision" else months.get(ix(t) + 1)
            if u and fs[stage, u, k]["R"] < 0:
                expected[u, k] = t, a
        pooled = []
        for key in KEYS:
            rows = z[key]["ledger"]
            for r in rows:
                t, k = r["origin"], r["city"]
                assert k in g["groups"][key]
                assert expected.pop((t, k)) == (r["source"], r["actions"])
                assert (
                    dates[ix(r["source"]) - 1] <= r["issued"] < dates[ix(r["source"])]
                )
                f = fs[stage, t, k]["R"]
                y = labels[t, k]
                assert r["net"] == sign(y) and sign(f) == -1 and sign(-f / 2) == 1
                assert r["delta"] == pytest.approx(
                    abs(y + f / 2) - abs(y - f), abs=1e-8
                )
                assert r["adverse"] == sign(
                    prod(2 * prices[ix(t) + j][k] - 1 for j in range(1, 7)) - 2000**6
                )
            verify(rows, z[key], labels, matches)
            if stage == "revision":
                compare(z[key]["overlap"], rows, prices, fs, months)
            pooled.extend(rows)
        assert not expected
        verify(pooled, z["pooled"], labels, matches)
        if stage == "revision":
            rows = sorted(pooled, key=lambda r: r["origin"])

            def keyfn(r):
                return r["origin"], r["city"]

            info = z["pooled"]["overlap"]
            compare(
                dict(info, details=sorted(info["details"], key=keyfn)),
                sorted(rows, key=keyfn),
                prices,
                fs,
                months,
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
