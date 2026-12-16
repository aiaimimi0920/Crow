"""Distinguish a leading local call from a local call left behind by a peer turn."""

import json
from collections import Counter
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project, run
from .city_paired_study import summarize
from .run_city_regime import _verified
from .run_city_resale_turn import PARENT
from .run_city_resale_twinanchor import panels

PEER = "city-resale-peeranchor-20261214-v2.json"
PEER_SHA = "d3c2537cfb5d91e64ad4de913bd673a37691bc453976eac1fe5967f371f381cc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEERSPLIT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "e6cd587dd94afe236c7949966a88852155c46a85e487c5f1a9c088dde194397b"
ARMS = "BLCMHP"
PAIRS = tuple(k + "-N" for k in ARMS) + tuple("B-" + k for k in ARMS[1:])


def origin(n, p, old_n, old_p):
    if n * p != -1:
        return None
    if old_n == old_p and old_n:
        return "peer" if n == old_n else "local"
    if (n, p) == (old_n, old_p):
        return "lasting"
    return "ambiguous"


def decide(value, weak, source, previous):
    f = dict.fromkeys("N" + ARMS, value)
    if source == "peer":
        f["H"] = -value / 2
    if weak and source:
        f["M"] = -value / 2
        if source != "ambiguous":
            f[{"peer": "B", "local": "L", "lasting": "C"}[source]] = -value / 2
        if source == "lasting" and previous == "peer":
            f["P"] = -value / 2
    return f


def polls(windows, archive):
    result = {}
    for w in windows:
        votes = Counter(c["forecast_sign"]["N"] for c in w["cities"].values())
        t = w["origin"]
        result[t] = int(votes[1] > 10) - int(votes[-1] > 10)
        if t in archive and result[t] != archive[t]["poll"]["majority"]:
            raise ValueError("unmatched majority")
    return result


def evaluate(windows, archive, cities, peers, base):
    rows = []
    index = {k: i for i, k in enumerate(cities)}
    events = []
    categories = {}
    last = {}
    spaced = Counter(n=0, net=0)
    previous = {}
    for i, w in enumerate(windows):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            value = c["forecast_pct"]["N"]
            f = dict.fromkeys("N" + ARMS, value)
            if t in peers:
                n, p = direction(value), peers[t]
                a, b, prior = previous.get(k, (0, 0, None))
                source = origin(n, p, a, b)
                previous[k] = (n, p, source)
                if t in archive:
                    weak = archive[t]["strength"][index[k]] < 0.5
                    f = decide(value, weak, source, prior)
                    if source:
                        key = source + ("_weak" if weak else "_strong")
                        bucket = categories.setdefault(key, Counter(n=0, hits=0))
                        bucket.update(n=1, hits=int(hit(c, "N")))
                    if f["B"] != value or f["P"] != value:
                        events.append(
                            [
                                t,
                                k,
                                a,
                                b,
                                n,
                                p,
                                "B" if f["B"] != value else "P",
                                c["observed_sign"],
                            ]
                        )
            cell = cells[k] = project(c, f)
            if f["B"] != value and i - last.get(k, -6) >= 6:
                last[k] = i
                spaced.update(n=1, net=int(hit(cell, "B")) - int(hit(cell, "N")))
        rows.append({"origin": t, "cities": cells})
    out = {
        "events": events,
        "bands": categories,
        "spaced": spaced,
        "active_months": len({e[0] for e in events if e[6] == "B"}),
    }
    checks = {"spaced": spaced["net"] > 0}
    for key, seq in (("all", rows), ("recent", rows[-70:])):
        g = out[key] = summarize(seq, PAIRS)
        if any(g["scores"][arm] != base[key]["scores"][arm] for arm in "NM"):
            raise ValueError("different weak disagreements")
        diff = g["pairs"]["B-N"]
        checks[key] = (
            diff["net"] > 0
            and diff["mae_delta_pp"] <= 0
            and g["scores"]["N"]["coverage"] == g["scores"]["B"]["coverage"]
        )
    g = out["all"]
    checks["year"] = min(v["B-N"] for v in g["omit_year"].values()) > 0
    checks["controls"] = all(g["pairs"]["B-" + k]["net"] > 0 for k in ARMS[1:])
    checks["intervals"] = all(
        v["B-N"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return {**out, "checks": checks}


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(OUTPUT_ROOT / PEER, PEER_SHA))
    for f, h in parent["files"].items():
        _verified(ROOT / f, h)
    for f, h in parent["inputs"].items():
        raw = _verified(OUTPUT_ROOT / f, h)
        if f == PARENT:
            groups = json.loads(raw)["publication_proxy"]
    f = "scripts/analysis/run_city_resale_peersplit.py"
    files = {
        **parent["files"],
        PROTOCOL: PROTOCOL_SHA,
        f: sha256((ROOT / f).read_bytes()).hexdigest(),
    }
    results = {}
    for stage, ref in parent["publication_proxy"].items():
        panel = panels(groups, stage)
        archive = ref["signals"]
        peers = polls(panel["wide"], archive)
        scores = {
            g: evaluate(panel[g], archive, ref["test"], peers, base)
            for g, base in ref["results"].items()
        }
        results[stage] = {"results": scores, "peers": peers}
    return {
        "kind": "city_resale_peersplit_v1",
        "inputs": {**parent["inputs"], PEER: PEER_SHA},
        "files": files,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": parent["retrieval"],
        "publication_proxy": results,
        "passed": all(
            all(s["results"][g]["checks"].values())
            for s in results.values()
            for g in ("primary", "external", "sixteen")
        ),
    }


if __name__ == "__main__":
    run(build)
