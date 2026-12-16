"""Fixed-count rankings are attribution tests, not published predictions."""

from collections import defaultdict
from math import fsum

import numpy as np

from .city_fold_harness import run
from .city_resale_flatfill import history
from .city_resale_paceplace import RANKS, event
from .city_resale_shockproof import floor_after_shocks
from .run_city_resale_flatfill import sources
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-halfpace-20261215-v1.json"
PARENT_SHA = "328125eb9c48810d255e49a21485c9d510ef76e3a3c1a4c8befeb6d0dc4d18bf"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PACEPLACE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "23cc4b890f4cf36528da5e32605b656ed813ded98cfa0e058fa7be42f39bcd13"


def aggregate(rows, denom, ref):
    active = [x for x in rows if x]
    n = sum(x["slots"] for x in active)
    overlap = sum(x["overlap"] for x in active)
    net = {a: float(sum(x["net"][a] for x in active)) for a in RANKS}
    err = {a: fsum(x["error"][a] for x in active) / denom for a in RANKS}
    if (
        n != ref["moves"]["n"]
        or net["H"] != ref["moves"]["net"]
        or abs(net["U"] - ref["random_net"]) > 1e-10
    ):
        raise ValueError("different source group")
    years: defaultdict[str, float] = defaultdict(float)
    monthly = []
    for x in rows:
        v = 0.0
        if x:
            v = float(x["net"]["H"] - x["net"]["F"])
            years[x["origin"][:4]] += v
        monthly.append(v)
    delta = fsum(monthly)
    return {
        "n": denom,
        "active": len(active),
        "slots": n,
        "overlap": float(overlap),
        "swapped": float(n - overlap),
        "net": net,
        "mae_delta_pp": err,
        "oracle": sum(x["oracle"] for x in active),
        "H_minus_F": delta,
        "mae_H_minus_F": err["H"] - err["F"],
        "without_year": delta - max([0, *years.values()]),
        "without_origin": delta - max([0, *monthly]),
        "two_months": float(floor_after_shocks(np.array(monthly)[:, None])[0]),
    }


def report(seq, keys, prices, s, prior, label):
    rows = [event(w, keys, prices[w["origin"]], s) for w in seq]
    return {
        "selections": [
            {"origin": x["origin"], "eligible": x["eligible"], "picks": x["picks"]}
            for x in rows
            if x
        ],
        **{
            tag: aggregate(sub, len(sub) * len(keys), prior[tag][label])
            for tag, sub in (("all", rows), ("recent", rows[-70:]))
        },
    }


def passes(z):
    all_rows = z["all"]
    net = all_rows["net"]
    return (
        net["H"] > max(net[k] for k in RANKS[1:])
        and all_rows["mae_H_minus_F"] <= 0
        and z["recent"]["H_minus_F"] >= 0
        and all(
            all_rows[k] > 1e-10
            for k in ("without_year", "without_origin", "two_months")
        )
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("unexpected actual windows")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        prices = {}
        for w in g["windows"]:
            d = history(cal, w, {"initial": 2, "revision": 1}[s])
            prices[w["origin"]] = {k: [cal[m][1][k] for m in d] for k in w["cities"]}
        out = results[s] = {**g, "attribution": {}, "checks": {}}
        for k in ("primary", "joint", "other48", "market16"):
            seq = g["windows"] if k == "primary" else g["windows"][19:]
            out["attribution"][k] = {
                label: report(seq, g["groups"][k], prices, sign, g["results"][k], label)
                for label, sign in (("bull", 1), ("bear", -1))
            }
            out["checks"][k] = passes(out["attribution"][k]["bull"])
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_paceplace"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, attribution_only=True)
    return final


if __name__ == "__main__":
    run(build)
