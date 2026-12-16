"""Independently join dated activity and successive R decisions across both editions."""

from calendar import monthrange
from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_fundsign_replay import registrations
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_landentry_replay import check_stats, sheet
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER
from tests.analysis.test_city_resale_whreach_replay import LAST as PARENT
from tests.analysis.test_city_resale_whreach_replay import SHA as PARENT_SHA

LAST = "city-resale-volhold-20261216-v1.json"
SHA = "a6f2b89f38c6c4f5d823f02fe1ac733b96630e0d84065975a6ea68ed27f7021c"


def days(q):
    m = date.fromisoformat(q + "-01")
    return monthrange(m.year, m.month)[1]


def verify_sources(doc):
    def read(name):
        return load(name, doc["inputs"][name])

    d = read(PARENT)["publication_proxy"]["initial"]["0"]["states"]
    bj = registrations(read("city-resale-fundsign-20261216-v1.json"))
    sz = read("city-resale-demandline-20261215-v1.json")["publication_proxy"][
        "initial"
    ]["windows"]
    monthly = read("city-resale-monthly-20261214-v1.json")["monthly"]
    weekly = sheet(
        doc, "docs/analysis/six-month/CITY_RESALE_PULSE_SOURCES_20261214.json"
    )["reports"]
    result = {}
    for w in sz:
        t = w["origin"]
        votes = defaultdict(dict)
        for k, r in d[t].items():
            if r["source"] == "used":
                votes[k]["district"] = r["up"]
        if bj[t]["daily"]:
            votes["北京"]["registration"] = bj[t]["daily"][0] > 0
        if "深圳" in w["cities"]:
            a, b = w["cities"]["深圳"]["volume"]["volumes"][:2]
            if a and b:
                assert (
                    a["last"] < t
                    and b["last"] < t
                    and ix(a["month"]) + 1 == ix(b["month"]) + 2 == ix(t)
                )
                votes["深圳"]["contract"] = Fraction(
                    a["low"], days(a["month"])
                ) > Fraction(b["high"], days(b["month"]))
        eligible = []
        for r in weekly:
            if r["status"] == "candidate" and r["date"][:7] == t[:7]:
                by = max(
                    r[k]
                    for k in (
                        "date",
                        "issued",
                        "linked",
                        "visible",
                        "created",
                        "modified",
                    )
                )
                assert by < t
                eligible.append(
                    ((int(t[5:7]) == r["month"], r["issued"], by, r["id"]), r)
                )
        if eligible:
            for k, (w0, _, m, v, _) in max(eligible)[-1]["rows"].items():
                if min(w0, m) > 0 and v is not None:
                    votes[k]["weekly"] = v > 0
        for m, r in monthly.items():
            if ix(t) == ix(m) + 2 and r["ready"] < t and r["complete"]:
                for k, v in r["cities"].items():
                    votes[k]["monthly"] = v["mom"] > 0
        result[t] = dict(votes)
    assert result == doc["volumes"]
    return result


def verify_stats(r):
    options = defaultdict(list)
    for row in r["ledger"]:
        if row["votes"] and row["j"] > 0:
            options[row["origin"]].append(row)
    averages = []
    count = 0
    for v in options.values():
        n = sum("P" in x["actions"] for x in v)
        count += 0 < n < len(v)
        averages.append(Fraction(n * sum(x["net"] for x in v), len(v)))
    assert r["matched"]["switchable"] == count
    assert r["matched"]["expected"] == pytest.approx(float(sum(averages)))
    for a in "PBCD":
        rows = [x for x in r["ledger"] if a in x["actions"]]
        check_stats(rows, r["audit"][a])
        if a == "P":
            cuts = [
                ix(t) for t in ("2020-12", "2021-01", "2022-01", "2026-01", "2026-02")
            ]
            check_stats(
                [x for x in rows if min(abs(ix(x["origin"]) - m) for m in cuts) >= 6],
                r["outside"],
            )
            check_stats(
                [x for x in rows if x["city"] not in ("武汉", "广州")], r["unseen_city"]
            )
        if a == "B":
            check_stats([x for x in rows if not x["votes"]], r["missing"])
        for tag, i in (("all", 0), ("recent", 1)):
            data = [x for x in rows if not i or x["origin"][:7] >= "2020-07"]
            s = r[tag]["scores"]
            assert s[a]["hits"] - s["R"]["hits"] == sum(x["net"] for x in data)
            assert s[a]["coverage"] == s["R"]["coverage"]
            assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(
                fsum(x["delta"] for x in data) / r[tag]["n"], abs=1e-9
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_volhold():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = verify_sources(doc)
    panel, dates, prices = context(doc)
    _, forecasts = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        for mode in ("all", "units", "area"):
            for name, r in doc["publication_proxy"][stage][mode].items():
                rows = {(x["origin"], x["city"]): x for x in r["ledger"]}
                assert len(rows) == len(r["ledger"])
                for i, w in enumerate(g["windows"]):
                    if i < 1 or (i < 19 and name != "primary"):
                        continue
                    t = w["origin"]
                    prev = g["windows"][i - 1]["origin"]
                    for k in g["groups"][name]:
                        f = forecasts[stage, t, k]
                        older = forecasts.get(("revision", prev, k))
                        early = forecasts.get(
                            ("initial", prev if stage == "initial" else t, k)
                        )
                        if (
                            f["R"] >= 0
                            or not older
                            or not early
                            or min(older["R"], early["R"]) <= 0
                        ):
                            continue
                        q = rows.pop((t, k))
                        votes = {
                            a: v
                            for a, v in source[t].get(k, {}).items()
                            if mode == "all"
                            or (mode == "units")
                            == (a in ("district", "contract", "registration"))
                        }
                        assert q["votes"] == votes and q["j"] == sign(f["J"])
                        arm = "B" if f["J"] > 0 else ""
                        if votes and False not in votes.values():
                            arm = "PBD" if arm else "D"
                        elif votes and arm:
                            arm = "BC"
                        assert q["actions"] == arm
                        y = labels[t, k]
                        assert q["net"] == sign(y)
                        assert q["adverse"] == sign(
                            prod(2 * prices[ix(t) + j][k] - 1 for j in range(1, 7))
                            - 2000**6
                        )
                        assert q["delta"] == pytest.approx(
                            abs(y + f["R"] / 2) - abs(y - f["R"]), abs=1e-8
                        )
                assert not rows
                verify_stats(r)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
