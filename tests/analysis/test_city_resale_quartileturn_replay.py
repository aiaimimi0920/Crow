"""Independently rebuild the two cross-sections, matched pairs and settlements."""

from collections import defaultdict
from math import prod
from statistics import median

import pytest

from tests.analysis.test_city_resale_deeddepth_replay import LAST as PARENT
from tests.analysis.test_city_resale_deeddepth_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-quartileturn-20261216-v1.json"
SHA = "c6162389bac2108366f39a4c4201e17ba0c282761e83ee746d64f1de00512914"


def quartiles(values):
    seq = sorted(values)
    mid = len(seq) // 2
    return [median(seq[:mid]), median(seq), median(seq[mid:])]


def reconstruct(g, dates, prices, lag, mode):
    waves, rows = {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, at in dates.items() if at <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        signals = waves[t] = {}
        for tag in ("primary", "other48", "market16"):
            swap = tag == "other48" or (mode == "alternate" and tag == "primary")
            peers = set(g["groups"]["market16" if swap else "other48"])
            members = set(g["groups"][tag])
            assert not peers & members
            if any(
                (members | peers) - prices.get(j, {}).keys()
                for j in range(m - 5, m + 1)
            ):
                continue
            assert all(dates[j] <= w["issued_on"] for j in range(m - 5, m + 1))
            for h in (-1, 1):
                shift = h / 2 if mode == "stress" else 0
                early = {
                    k: prod(prices[j][k] - shift for j in range(m - 5, m - 2)) - 10**9
                    for k in members | peers
                }
                late = {
                    k: prod(prices[j][k] + shift for j in range(m - 2, m + 1)) - 10**9
                    for k in members | peers
                }
                moving = sum(h * early[k] > h * late[k] for k in peers)
                x = quartiles(early[k] for k in peers)
                y = quartiles(late[k] for k in peers)
                cuts = [
                    h * b < min(h * a, h * a / 2) for a, b in zip(x, y, strict=True)
                ]
                center = cuts[1] and moving > len(peers) // 2
                broad = center and cuts[0] and cuts[2]
                signals.setdefault(tag, {})[str(h)] = {
                    "center": center,
                    "broad": broad,
                    "moving": moving,
                    "cuts": cuts,
                }
                for k in members.intersection(w["cities"]):
                    if h * w["cities"][k]["forecast_pct"]["A"] <= 0:
                        continue
                    local = h * late[k] < min(h * early[k], h * early[k] / 2)
                    if local:
                        flags = "PBCD" if broad else "BD" if center else "D"
                    else:
                        flags = "C" if broad else ""
                    if flags:
                        rows.setdefault(t, {})[k] = {"actions": flags}
    return waves, rows


def verify_matches(g, z, labels, rows):
    for group, info in z["matches"].items():
        pairs = []
        by_month = defaultdict(list)
        members = set(g["groups"][group])
        for w in g["windows"][0 if group == "primary" else 19 :]:
            t = w["origin"]
            selected = {
                k
                for k in members
                if "P" in rows.get(t, {}).get(k, {}).get("actions", "")
            }
            f = {k: w["cities"][k]["forecast_pct"]["A"] for k in members}
            for k in sorted(selected):
                controls = sorted(
                    (abs(f[j] - f[k]), j) for j in members - selected if f[j] * f[k] > 0
                )
                if controls:
                    j = controls[0][1]
                    diff = int(f[k] * labels[t, k] <= 0) - int(f[j] * labels[t, j] <= 0)
                    by_month[t].append(diff)
                    pairs.append([t, k, j, diff])
        assert info["pairs"] == pairs and info["months"] == len(by_month)
        if by_month:
            means = [sum(v) / len(v) for v in by_month.values()]
            assert info["gap"] == pytest.approx(sum(means) / len(means))
        else:
            assert info["gap"] is None


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_quartileturn():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        current = doc["publication_proxy"][stage]
        for mode in ("public", "alternate", "stress"):
            z = current if mode == "public" else current[mode]
            waves, moves = reconstruct(
                g, dates, prices, 2 if stage == "initial" else 1, mode
            )
            assert waves == z["waves"] and moves == z["rows"]
            verify_stats(z, g, labels, moves)
            verify_matches(g, z, labels, moves)
            verify_loss(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
