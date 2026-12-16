"""Recompute deleted-month distributions by explicit retention masks, not prefix sums."""

from collections import defaultdict
from itertools import product

import numpy as np
import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine, totals
from tests.analysis.test_city_resale_fernclock_replay import LAST as PARENT
from tests.analysis.test_city_resale_fernclock_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    all_turns,
    check_scores,
    context,
    ix,
    load,
    outcomes,
    plans,
    target,
    vectors,
)

LAST = "city-resale-fernjack-20261216-v1.json"
SHA = "ff564947aceb1fbc48cebb270c13d9400f7e726b49f0c15703ca8b7880c0a4bb"


def build(g, s, fs, truth, prices, dates, donors):
    bits = vectors(g, s, fs, prices, dates, donors, [])
    rows = defaultdict(list)
    for (u, k), x in bits.items():
        rows[u].append((x, target(fs[s, u, k]["R"], truth[u, k])))
    keys = sorted(rows)
    times = np.asarray([ix(u) for u in keys])
    design = np.array([x for u in keys for x, _ in rows[u]])
    y = np.array([[1, *v] for u in keys for _, v in rows[u]])
    weights = np.array([1 / len(rows[u]) for u in keys for _ in rows[u]])
    index = np.array([j for j, u in enumerate(keys) for _ in rows[u]])
    basis = {}

    def verify(info, x, ref, day):
        n = int((times + 6 < ix(ref)).sum())
        if n < 12:
            assert info is None
            return
        assert all(dates[m] < day for t in times[:n] for m in range(t + 1, t + 7))
        if tuple(x) not in basis:
            mask = design == x
            matches = [np.ones(len(mask), dtype=bool)]
            for i, j, l in product(range(3), range(3, 6), range(6, 9)):
                matches.append(mask[:, i] & mask[:, j] & mask[:, l])
            raw = (
                np.asarray(matches).T[:, :, None]
                * weights[:, None, None]
                * y[:, None, :]
            )
            basis[tuple(x)] = np.stack(
                [raw[index == j].sum(axis=0).ravel() for j in range(len(keys))]
            )
        blocks = basis[tuple(x)][:n]
        fresh = times[n - 1] + 7 == ix(ref)
        assert info["fresh"] == fresh
        if not fresh:
            assert info["new"] == info["base"]
        for width, key in ((1, "one"), (6, "six")):
            starts = np.arange(times[0] - width + 1, times[n - 1] + 1)
            months = times[:n]
            remove = (months >= starts[:, None]) & (months < starts[:, None] + width)
            remove = remove[remove.any(axis=1)]
            if np.min((~remove).sum(axis=1)) < 12:
                assert info[key] is None
                if width == 1:
                    assert info["latest"] is None
                continue
            sums = ((~remove).astype(float) @ blocks).reshape(len(remove), 28, 3)
            prior = sums[:, 0, 1:] / sums[:, 0, :1]
            post = (
                (sums[:, 1:, 1:] + 2 * prior[:, None, :]) / (sums[:, 1:, :1] + 2)
            ).mean(axis=1)
            for j in (0, 1):
                val, lo, hi = info[key][j]
                assert val == pytest.approx(post[:, j].min(), abs=6e-13)
                idx = (months >= ix(lo)) & (months <= ix(hi))
                assert lo in keys and hi in keys
                z = np.flatnonzero(np.all(remove == idx, axis=1))
                assert z.size and val == pytest.approx(post[z[0], j], abs=6e-13)
            if width == 1:
                np.testing.assert_allclose(info["latest"], post[-1], atol=6e-13, rtol=0)
                if fresh:
                    assert info["new"] == info["latest"]

    return verify


def strong(v, key, i=0):
    if v is None or v[key] is None:
        return False
    val = v[key][i] if key in ("base", "latest", "new") else v[key][i][0]
    return min(v["base"][i], val) > 0.5


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_deletion_stability():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    base = load(PARENT, PARENT_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    results = doc["publication_proxy"]
    truth = {s: outcomes(s, g, prices, dates) for s, g in panel.items()}
    for group in GROUPS:
        keys = panel["initial"]["groups"][group]
        donors = panel["initial"]["groups"][
            "market16" if group == "other48" else "other48"
        ]
        check = {
            s: build(g, s, fs, truth[s], prices, dates, donors)
            for s, g in panel.items()
        }
        combined = []
        for s, o in (("initial", "revision"), ("revision", "initial")):
            seq, acts = all_turns(panel[s], s, keys, fs)
            q = results[s][group]
            prior = base[s][group]
            for row, old in zip(q["ledger"], prior["ledger"], strict=True):
                assert {k: row[k] for k in old if k != "actions"} == {
                    k: v for k, v in old.items() if k != "actions"
                }
                flags = set()
                for i, (name, role) in enumerate(((s, "own"), (o, "alt"))):
                    info = row["stress"][i]
                    check[name](info, row["bits"], row["month"], row["issued"])
                    if info:
                        assert info["base"] == [x[-1] for x in row[role]["p"]]
                for a, key, j in (
                    ("P", "six", 0),
                    ("B", "one", 0),
                    ("C", "six", 0),
                    ("D", "six", 1),
                ):
                    if all(strong(v, key, j) for v in row["stress"]):
                        flags.add(a)
                assert flags == set(row["actions"])
                acts[row["origin"], row["city"]] = flags
                combined.append(row)
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                part = [r for r in q["ledger"] if r["origin"] in batch]
                v = q[tag]
                assert v["risk"] == prior[tag]["risk"]
                check_scores(v["scores"], batch, keys, fs, s, truth[s], acts)
                for key in ("base", "one", "six", "latest", "new"):
                    assert v["own"][key] == totals(
                        [r for r in part if strong(r["stress"][0], key)]
                    )
                for a in "PB":
                    assert [
                        v["audit"][a][j] for j in ("n", "net", "adverse")
                    ] == totals([r for r in part if a in r["actions"]])
        for z in results.values():
            assert z[group]["paired"] == combine(combined)
            assert z[group]["single"] == combine(
                [{**r, "actions": "P"} for r in combined if "B" in r["actions"]]
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
