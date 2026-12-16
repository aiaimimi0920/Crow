"""Independent joint confirmation using original policy snapshots and dated GJ reports."""

from collections import Counter, defaultdict
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_firstdip_replay import derive
from tests.analysis.test_city_resale_mtdpace_replay import LAST as PARENT
from tests.analysis.test_city_resale_mtdpace_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_mtdpace_replay import checks as validate
from tests.analysis.test_city_resale_mtdpace_replay import choose, decide, reports
from tests.analysis.test_city_resale_opening_replay import CODES, book
from tests.analysis.test_city_resale_openingclock_replay import revision
from tests.analysis.test_city_resale_openingedge_replay import checks, split
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-mtdturn-20261216-v1.json"
SHA = "363ab4d89428fe24a9074370ae7cabc8216bdba3d44a8fd75343327a8228cf3d"


def actions(candidate, w, lag, index, quality, snap, mapping):
    t = w["origin"]
    a, b = choose(index, t, w["issued_on"])
    src = snap.get(t[:7])
    rules = split(t[:7], src, lag) if src else {}
    rows = {}
    for k, r in candidate.items():
        if "P" not in r["actions"]:
            continue
        v = o = None
        if a and all(k in index[u][3] and not quality[u][k]["reject"] for u in (a, b)):
            pair = [
                (index[u][3][k][0][0], int(index[u][0][-2:]), index[u][3][k][0][1])
                for u in (a, b)
            ]
            v = "P" in decide(*pair, -1, 999, True)["actions"]
        if rules:
            obs = checks(*rules[mapping[k]])
            if obs and obs["last"] > 3:
                o = obs["edge"]
        flags = "PBCD" if v and o else "PB" if v else "PC" if o else ""
        rows[k] = {"volume": v, "policy": o, "actions": flags}
    return rows


def verify_audit(q, entries):
    exposure = Counter()
    for _, _, r, *_ in entries:
        name = ("V" if r["volume"] is not None else "") + (
            "O" if r["policy"] is not None else ""
        )
        exposure[name or "missing"] += 1
    assert q["measured"] == exposure
    for part, arms in q["parts"].items():
        for arm, ref in arms.items():
            kept = []
            for t, k, r, month, y, loss, delta in entries:
                clean = all(
                    abs(ix(t) - ix(j)) > 5
                    for j in ("2022-06", "2022-07", "2022-12", "2026-04")
                )
                allowed = {
                    "all": True,
                    "late": t[:4] >= "2022",
                    "outside": clean,
                    "clean": clean and k != "北京",
                    "no_beijing": k != "北京",
                    "no_table": month not in ("2022-05", "2022-11"),
                }
                if allowed[part] and arm in r["actions"]:
                    kept.append((sign(y), loss, delta))
            assert ref["n"] == len(kept)
            for i, key in enumerate(("net", "adverse", "delta")):
                assert abs(fsum(row[i] for row in kept) - ref[key]) < 1e-9


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_union():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    index = reports(doc, read)
    quality = validate(index)
    dates, prices = tables(read)
    extend(doc, dates, prices)
    areas = read("city-resale-ridership-source-20261214-v1.json")["regions"]
    mapping = {city: k for k, v in CODES.items() for city in areas[v]}
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    events = defaultdict(list)
    for stage, g in panel.items():
        init = stage == "initial"
        lag = 2 if init else 1
        z = doc["publication_proxy"][stage]
        labels, orig, peers = derive(g, dates, prices, lag)
        snapshots = book(doc) if init else revision(doc)
        moves = {}
        control = {}
        groups = defaultdict(list)
        for w in g["windows"]:
            t = w["origin"]
            for field, ref in ((moves, orig), (control, peers)):
                selected = actions(
                    ref.get(t, {}), w, lag, index, quality, snapshots, mapping
                )
                if selected:
                    field[t] = selected
                for k, r in selected.items():
                    group = (
                        "peers"
                        if field is control
                        else next(
                            name for name in z["signal"] if k in g["groups"][name]
                        )
                    )
                    y = labels[t, k]
                    f = w["cities"][k]["forecast_pct"]["A"]
                    adverse = sign(
                        prod(2 * prices[ix(t) + d][k] - 1 for d in range(1, 7))
                        - 2000**6
                    )
                    groups[group].append(
                        (
                            t,
                            k,
                            r,
                            w["reference_month"],
                            y,
                            adverse,
                            abs(y + f / 2) - abs(y - f),
                        )
                    )
                    if field is moves and "P" in r["actions"]:
                        events[k].append([t, stage, sign(y)])
        assert moves == z["rows"] and control == z["control"]
        verify_stats(z, g, labels, moves)
        for group, q in z["turn"].items():
            verify_audit(q, groups[group])
    assert events.keys() == doc["overlap"].keys()
    for k, items in events.items():
        assert doc["overlap"][k] == {
            "events": sorted(items),
            "tables": len({ix(t) - 1 - int(s == "initial") for t, s, _ in items}),
            "target_months": len({ix(t) + i for t, _, _ in items for i in range(1, 7)}),
        }
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
