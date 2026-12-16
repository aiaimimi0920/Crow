"""Direct replay: separate direction overrides from caps; resample original months."""

from math import fsum
from random import Random

import numpy as np
import pytest

from tests.analysis.test_city_resale_dipmirror_replay import LAST as MIRROR
from tests.analysis.test_city_resale_dipmirror_replay import SHA as MIRROR_SHA
from tests.analysis.test_city_resale_dipspan_replay import LAST as PARENT
from tests.analysis.test_city_resale_dipspan_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-dipcap-20261216-v1.json"
SHA = "0bbc904a7695da3da43ebd1faafe48e7ba6faa337474d755ffa0e151c671685d"


def sample(pairs):
    n = len(pairs)
    rng = Random(20261216)
    starts = np.array(
        [[rng.randrange(n) for _ in range(0, n, 12)] for _ in range(4000)]
    )
    sums = np.zeros((4000, 2))
    for j in range(n):
        sums += pairs[(starts[:, j // 12] + j % 12) % n]
    return (np.sort(sums, axis=0)[[99, 3899]] / n).T


def verify(windows, members, values, truth, q):
    cells = [(t, k) for t in windows for k in members]
    assert len(cells) == q["n"]
    for a, s in q["scores"].items():
        seq = [
            (values[j][a], truth[j], sign(values[j]["R"]) != sign(truth[j]))
            for j in cells
        ]
        assert s["hits"] == sum(sign(v) == sign(y) for v, y, _ in seq)
        assert s["coverage"] == sum(bool(sign(v)) for v, _, _ in seq)
        assert s["mae"] == pytest.approx(
            fsum(abs(v - y) for v, y, _ in seq) / len(seq), abs=1e-10
        )
        assert s["wrong_loss"] == pytest.approx(
            fsum(abs(v - y) for v, y, wrong in seq if wrong), abs=1e-7
        )

    def losses(a):
        return np.array(
            [[abs(values[t, k][a] - truth[t, k]) for k in members] for t in windows]
        )

    diff = losses("P") - losses("F")
    r = q["stats"]
    assert r["actions"] == sum(values[j]["P"] != values[j]["F"] for j in cells)
    assert r["better"] == int((diff < 0).sum())
    assert r["worse"] == int((diff > 0).sum())
    assert r["sum"] == pytest.approx(diff.sum(), abs=1e-8)
    assert r["drop_city"] == pytest.approx(
        max(
            [
                diff.sum(),
                *(np.delete(diff, i, axis=1).sum() for i in range(len(members))),
            ]
        ),
        abs=1e-8,
    )
    assert r["drop24"] == pytest.approx(
        max(
            [
                diff.sum(),
                *(
                    np.delete(diff, np.s_[i : i + 24], axis=0).sum()
                    for i in range(len(windows) - 23)
                ),
            ]
        ),
        abs=1e-8,
    )
    assert r["phases"] == pytest.approx([diff[i::6].sum() for i in range(6)], abs=1e-8)
    if "bands" in r:
        pairs = np.stack(
            [diff.mean(axis=1), (losses("P") - losses("H")).mean(axis=1)], axis=1
        )
        np.testing.assert_allclose(
            sample(pairs), [r["bands"]["F"], r["bands"]["H"]], atol=1e-10
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_dipcap():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    span = load(PARENT, PARENT_SHA)
    assert span["inputs"][MIRROR] == MIRROR_SHA
    mirror = load(MIRROR, MIRROR_SHA)
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        for group in ("primary", "other48", "market16"):
            keys = g["groups"][group]
            flipped = {
                (r["origin"], r["city"])
                for r in mirror["publication_proxy"][s][group]["ledger"]
                if "F" in r["actions"]
            }
            caps = {
                (r["origin"], r["city"]): r["fit"]["value"]
                for r in span["publication_proxy"][s][group]["ledger"]
            }
            windows = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            values = {}
            for t in windows:
                for k in keys:
                    v = fs[s, t, k].copy()
                    f = v["R"]
                    v.update(dict.fromkeys("FPHT", f))
                    if (t, k) in flipped:
                        v.update(dict.fromkeys("FPHT", -f * 0.5))
                    elif (t, k) in caps:
                        v["H"] = f * 0.5
                        bound = caps[t, k]
                        if bound and 0 < bound < abs(f):
                            v["P"] = sign(f) * bound
                            v["T"] = v["H"]
                    values[t, k] = v
            for tag, batch in (
                ("all", windows),
                ("recent", windows[-70:]),
                ("late", windows[-52:]),
            ):
                verify(
                    batch, keys, values, truth, doc["publication_proxy"][s][group][tag]
                )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
