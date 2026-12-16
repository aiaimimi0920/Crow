"""Verify the frozen coverage placebo by scanning earlier records for each turn."""

from math import fsum

import pytest

from tests.analysis.test_city_resale_gtv_replay import ROOT, context, ix, load
from tests.analysis.test_city_resale_landentry_replay import check_stats
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER
from tests.analysis.test_city_resale_volhold_replay import LAST as VOLUME
from tests.analysis.test_city_resale_volnull_replay import LAST as PARENT
from tests.analysis.test_city_resale_volnull_replay import SHA as PARENT_SHA

LAST = "city-resale-volpresence-20261216-v1.json"
SHA = "790efd0f6523a23e801aba97428aa639228a73f427e99717f44d4e8dcecab11d"


def check_matches(rows, matched):
    for mode, record in matched.items():
        pairs = []
        for r in rows:
            if mode == "prior" and "B" not in r["actions"]:
                continue
            if mode != "prior" and not r["votes"]:
                continue
            candidates = []
            for x in rows:
                if x["votes"]:
                    continue
                gap = ix(r["origin"]) - ix(x["origin"])
                if mode == "city":
                    if gap >= 6 and x["city"] == r["city"]:
                        candidates.append((gap, x["city"], x))
                elif (
                    not gap
                    and x["j"] == r["j"]
                    and (mode != "prior" or x["last"] is None)
                ):
                    candidates.append(
                        (abs(x["forecast"] - r["forecast"]), x["city"], x)
                    )
            if candidates:
                peer = min(candidates)[-1]
                pairs.append(
                    [
                        r["origin"],
                        r["city"],
                        peer["origin"],
                        peer["city"],
                        r["net"],
                        peer["net"],
                    ]
                )
        assert record["pairs"] == pairs and record["n"] == len(pairs)
        assert record["own"] == sum(p[4] for p in pairs)
        assert record["peer"] == sum(p[5] for p in pairs)
        assert record["diff"] == record["own"] - record["peer"]


def check_summary(rows, report):
    for a, v in report["audit"].items():
        selected = sorted(
            [x for x in rows if a in x["actions"]], key=lambda x: x["origin"]
        )
        check_stats(selected, v)
        assert v["early"] == sum(
            x["net"] for x in selected if x["origin"][:7] < "2025-12"
        )
        assert v["drop_six"] == min(
            sum(x["net"] for x in selected if ix(x["origin"]) - m not in range(6))
            for m in range(ix("2011-04"), ix("2026-06"))
        )
        assert v["drop_city"] == min(
            sum(x["net"] for x in selected if x["city"] != k)
            for k in {None, *(x["city"] for x in selected)}
        )
        if "all" not in report:
            continue
        for tag in ("all", "recent"):
            part = [r for r in selected if tag == "all" or r["origin"][:7] >= "2020-07"]
            s = report[tag]["scores"]
            assert s[a]["hits"] - s["R"]["hits"] == sum(r["net"] for r in part)
            assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(
                fsum(r["delta"] for r in part) / report[tag]["n"], abs=1e-9
            )
            assert s[a]["coverage"] == s["R"]["coverage"]
    for key, v in report["missing"].items():
        subset = [
            r["net"]
            for r in rows
            if not r["votes"]
            and r["active"] == key.startswith("live")
            and bool(r["last"]) == key.endswith("seen")
        ]
        assert v == {"n": len(subset), "net": sum(subset)}


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_volpresence():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = load(PARENT, PARENT_SHA)
    data = load(VOLUME, source["inputs"][VOLUME])["volumes"]
    panel, _, _ = context(doc)
    _, forecasts = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for stage, z in doc["publication_proxy"].items():
        pooled = []
        for key in ("primary", "other48", "market16"):
            ref = source["publication_proxy"][stage]["original"][key]
            report = z[key]
            rows = []
            for q in ref["ledger"]:
                t, k = q["origin"], q["city"]
                prior = max((m for m in data if m < t and k in data[m]), default=None)
                now = k in data[t]
                recent = prior is not None and ix(t) - ix(prior) <= 12
                flags = "P" if recent else ""
                if now and not recent:
                    flags = "C"
                if not now and prior:
                    flags += "B" if recent else "D"
                rows.append(
                    dict(
                        q,
                        actions=flags,
                        active=bool(data[t]),
                        last=prior,
                        forecast=forecasts[stage, t, k]["R"],
                    )
                )
            assert rows == report["ledger"]
            for tag in ("all", "recent"):
                for a in "JAR":
                    assert report[tag]["scores"][a] == ref[tag]["scores"][a]
            check_matches(rows, report["matched"])
            check_summary(rows, report)
            pooled.extend(rows)
        check_summary(pooled, z["pooled"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
