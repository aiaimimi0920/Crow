"""Settle out-of-city calls from the raw panel with exact fractional errors."""

from fractions import Fraction
from statistics import mean

import pytest

from tests.analysis.test_city_resale_alarmexit_replay import decisions, recreate
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_votepair_replay import LAST as PARENT
from tests.analysis.test_city_resale_votepair_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_votepair_replay import rebuild

LAST = "city-resale-latchtransfer-20261216-v1.json"
SHA = "bd3acdcdaba85d28b31c0bf5ac5fc306c4ec248786882f6d775a5f0fa0a0353a"


def learn(g, raw, labels, dates, w, k, arm):
    values = {}
    end = max(i for i, d in dates.items() if d <= w["issued_on"])
    for t, b in sorted(raw.items()):
        if ix(t) + 6 >= end or any(
            dates[ix(t) + j] >= w["issued_on"] for j in range(1, 7)
        ):
            continue
        if any(ix(t) - ix(m) < 6 for m in values):
            continue
        sample = []
        for c, r in b.items():
            if (
                c == k
                or c not in g["groups"]["donors"]
                or r["full"] != -1
                or r["tick"] < 0
            ):
                continue
            if (arm == "A" and r["L"] <= 0) or r[arm] <= 0:
                continue
            x = Fraction(r[arm])
            y = Fraction(labels[t, c])
            e = abs(y + x / 2)
            sample.append((int(y < 0) - int(y > 0), abs(y - x) - e, abs(y - x / 2) - e))
        if sample:
            values[t[:7]] = {
                "n": len(sample),
                "mean": [float(mean(col)) for col in zip(*sample, strict=True)],
            }
    return values


def vote(groups, strict):
    if not groups:
        return False
    if strict:
        return all(min(v["mean"]) > 0 for v in groups.values())
    return min(sum(v["mean"][i] for v in groups.values()) for i in range(3)) > 0


def check_rows(target, moves):
    assert target["rows"].keys() == moves.keys()
    for t, b in moves.items():
        assert target["rows"][t].keys() == b.keys()
        for k, r in b.items():
            ref = target["rows"][t][k]
            assert ref["actions"] == r["actions"]
            for a, h in r.get("lessons", {}).items():
                assert ref["lessons"][a].keys() == h.keys()
                for m, v in h.items():
                    assert ref["lessons"][a][m]["n"] == v["n"]
                    assert ref["lessons"][a][m]["mean"] == pytest.approx(
                        v["mean"], abs=1e-10
                    )


def roll(g, raw, alerts, labels, dates, strict):
    single = {}
    combined = {}
    for w in g["windows"]:
        t = w["origin"]
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            r = raw.get(t, {}).get(k)
            old = "P" in alerts.get(t, {}).get(k, {}).get("actions", "")
            candidate = (
                r and r["full"] == -1 and r["tick"] >= 0 and min(f["A"], f["L"]) > 0
            )
            simple = k not in g["groups"]["joint"]
            accept = False
            if candidate:
                data = {a: learn(g, raw, labels, dates, w, k, a) for a in "TA"}
                s = vote(data["T"], strict)
                accept = s and simple
                conditions = [
                    accept,
                    accept and len(data["T"]) > 1,
                    s,
                    vote(data["T" if simple else "A"], strict),
                ]
                single.setdefault(t, {})[k] = {
                    "actions": "".join(
                        a for a, b in zip("PBCD", conditions, strict=True) if b
                    ),
                    "lessons": data,
                }
            if old or (candidate and simple):
                flags = (
                    ("P" if old or accept else "")
                    + ("B" if old else "")
                    + ("C" if accept else "")
                    + "D"
                )
                combined.setdefault(t, {})[k] = {"actions": flags}
    return single, combined


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_transfer():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    key = "city-resale-votetwin-20261215-v1.json"
    votes = load(key, doc["inputs"][key])["publication_proxy"]
    panel, dates, prices = context(doc)
    first = {}
    for stage in ("revision", "initial"):
        g = panel[stage]
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        raw, _ = rebuild(g, votes[stage], prices, labels, False)
        prior, _ = decisions(g, dates, prices, 2)
        alerts = recreate(g, dates, prices, prior, "B")
        for strict, target in [(False, z["transfer"]), (True, z["strict"])]:
            single, combined = roll(g, raw, alerts, labels, dates, strict)
            check_rows(target, single)
            verify_stats(target, g, labels, single)
            if not strict:
                check_rows(z, combined)
                verify_stats(z, g, labels, combined)
                verify_loss(z, g, labels, combined)
                for w in g["windows"]:
                    t = w["origin"]
                    for k, r in combined.get(t, {}).items():
                        if "P" in r["actions"]:
                            x = labels[t, k] * w["cities"][k]["forecast_pct"]["A"]
                            first.setdefault(
                                (k, w["reference_month"]), int(x < 0) - int(x > 0)
                            )
    for tag, q in doc["first_print"].items():
        seq = [v for (k, m), v in first.items() if k in g["groups"][tag]]
        assert q["n"] == len(seq) and q["net"] == sum(seq)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
