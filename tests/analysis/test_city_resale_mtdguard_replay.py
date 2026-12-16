"""Replay eligibility, cross-city peer changes, direct actions and pressure scores."""

from collections import defaultdict
from datetime import date, timedelta
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_arrival_replay import ballots, rebuild, sources
from tests.analysis.test_city_resale_mtdpace_replay import (
    ROOT,
    choose,
    extend,
    ix,
    load,
    reports,
    sign,
    tables,
)
from tests.analysis.test_city_resale_mtdpace_replay import (
    checks as validate,
)
from tests.analysis.test_city_resale_mtdturn_replay import LAST as PARENT
from tests.analysis.test_city_resale_mtdturn_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-mtdguard-20261216-v1.json"
SHA = "23608181f34d4ca519250c96d9f6af5153672dda0a7533f86d6cdfa5bcb2c2f9"


def eligibility(index):
    checks = validate(index)
    allowed = {}
    for code, batch in checks.items():
        end = date.fromisoformat(index[code][0])
        values = allowed[code] = {}
        for k, r in batch.items():
            prior = r["prev"]
            arms = "B"
            if not r["reject"]:
                arms += "C"
                if not r["extra"]:
                    arms += "D"
                    if (
                        prior
                        and date.fromisoformat(index[prior][0])
                        == end - timedelta(days=7)
                        and not checks[prior][k]["reject"]
                    ):
                        arms = "P" + arms
            values[k] = arms
    return allowed


def arrival(panel, stage, base, index, allowed, original):
    out = {}
    for arm in "PBCD":
        recs = base.copy()
        for code, (_, _, _, items) in index.items():
            valid = {
                k: [v[1][0], v[2]] for k, v in items.items() if arm in allowed[code][k]
            }
            recs[code] = (*base[code][:4], ballots(valid))
        rows, _ = rebuild(panel, stage, recs)
        if arm == "B":
            assert rows == original
        for t, batch in rows.items():
            for k, r in batch.items():
                if "P" in r["actions"]:
                    out.setdefault(t, {}).setdefault(k, {"actions": ""})["actions"] += (
                        arm
                    )
    return out


def direct(g, index, allowed, original, turn):
    out = {}
    for w in g["windows"]:
        t = w["origin"]
        pair = choose(index, t, w["issued_on"])
        for k, r in original.get(t, {}).items():
            valid = set("PBCD")
            for code in pair:
                valid.intersection_update(allowed.get(code, {}).get(k, ""))
            if turn and r["policy"]:
                valid = set("PBCD")
            elif not (r["volume"] if turn else "P" in r["actions"]):
                valid.clear()
            assert ("B" in valid) == ("P" in r["actions"])
            if valid or turn:
                out.setdefault(t, {})[k] = {
                    "actions": "".join(a for a in "PBCD" if a in valid)
                }
    return out


def pressure(g, z, prices, labels, moves):
    scores = defaultdict(list)
    for w in g["windows"]:
        t = w["origin"]
        for k, r in moves.get(t, {}).items():
            if "P" not in r["actions"]:
                continue
            f = w["cities"][k]["forecast_pct"]["A"]
            h = sign(f)
            y = labels[t, k]
            ticks = [prices[ix(t) + d][k] for d in range(1, 7)]
            adverse = -h * sign(prod(2 * v + h for v in ticks) - 2000**6)
            for name in z["signal"]:
                if k not in g["groups"][name]:
                    continue
                for part, use in (
                    ("no_2022", t[:4] != "2022"),
                    ("no_2024", t[:4] != "2024"),
                    ("others", k != "北京"),
                    (
                        "clean",
                        all(
                            abs(ix(t) - ix(j)) > 5
                            for j in ("2022-06", "2022-07", "2022-12", "2026-04")
                        ),
                    ),
                ):
                    if use:
                        scores[name, part].append(
                            (-h * sign(y), adverse, abs(y + f / 2) - abs(y - f))
                        )
    for name, q in z["signal"].items():
        for part in ("no_2022", "no_2024", "others", "clean"):
            values = scores[name, part]
            ref = q["pressure"][part]
            assert len(values) == ref["n"]
            for i, key in enumerate(("net", "adverse", "delta")):
                assert abs(fsum(row[i] for row in values) - ref[key]) < 1e-9


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_filters_and_peer_effects():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    index = reports(doc, read)
    allowed = eligibility(index)
    assert doc["allowed"] == allowed
    dates, prices = tables(read)
    extend(doc, dates, prices)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read("city-resale-arrival-20261216-v1.json")
    base = sources(prior, read)
    pace = read("city-resale-mtdpace-20261216-v1.json")["publication_proxy"]
    turn = read(PARENT)["publication_proxy"]
    for stage, g in panel.items():
        labels = {}
        for w in g["windows"]:
            t = w["origin"]
            assert w["issued_on"] == (t if stage == "initial" else dates[ix(t) - 1])
            for k in w["cities"]:
                labels[t, k] = (
                    prod(prices[ix(t) + d][k] for d in range(1, 7)) - 10**18
                ) / 10**16
        runs = doc["publication_proxy"][stage]["runs"]
        original = prior["publication_proxy"][stage]["rows"]
        assert runs["turn"]["control"] == direct(
            g, index, allowed, turn[stage]["control"], True
        )
        for name, moves in (
            ("arrival", arrival(panel, stage, base, index, allowed, original)),
            ("pace", direct(g, index, allowed, pace[stage]["rows"], False)),
            ("turn", direct(g, index, allowed, turn[stage]["rows"], True)),
        ):
            z = runs[name]
            assert moves == z["rows"]
            verify_stats(z, g, labels, moves)
            pressure(g, z, prices, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
