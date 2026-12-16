"""Evaluate the frozen trend bank without selecting a scale from backtest hits."""

from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_driftbank import ARMS, replay, signals
from .city_resale_modelclash import stress
from .city_resale_stressmem import first_action
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-cashmix-20261215-v1.json"
PARENT_SHA = "6eb19c46a54d3253abd1a5e7dedd5586140daf6b11d8ca592e49842f061f77e3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DRIFTBANK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e2b7ea4aff94963a27d05515985fc614003606fa12d45d2b861881b4e20cbe42"
PAIRS = tuple(a + "-K" for a in ARMS) + ("S-N", "K-N")


def evaluate(rows, prior, key):
    out = {}
    gates = {}
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        z = summarize(batch, PAIRS)
        if any(z["scores"][a] != prior[tag]["scores"][a] for a in "KN"):
            raise ValueError("different same-origin controls")
        z["ledger"] = [
            [
                w["issued_on"],
                w["reference_month"],
                k,
                c["actions"],
                c["rating"],
                c["forecast_sign"]["K"],
                c["observed_sign"],
            ]
            for w in batch
            for k, c in w["cities"].items()
            if c["actions"]
        ]
        out[tag] = z
        gates[tag] = all(
            z["pairs"][p]["net"] > 0 and z["pairs"][p]["mae_delta_pp"] <= 0
            for p in ("S-N", "S-K")
        )
    z = out["all"]
    s = out["stress"] = stress(rows, "S", "K")
    gates["stress"] = min(s["spaced"], s["drop_two"], s["drop_city"], *s["phases"]) > 0
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in z["intervals"].values()
    )
    if key == "joint":
        gates["controls"] = all(
            s["net"] > z["pairs"][a + "-K"]["net"] for a in ARMS[1:]
        )
    return {**out, "gates": gates}


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results = {}
    main = {}
    for s, k, rows, cal, _ in panels(doc, proxy, markets, books):
        group = results.setdefault(s, {"checks": {}, "results": {}})
        if k == "joint":
            main[s] = signals(rows, cal)
        table = signals(rows, cal) if k == "market16" else main[s]
        z = evaluate(replay(rows, table), doc["publication_proxy"][s]["results"][k], k)
        group["results"][k] = z
        group["checks"][k] = all(z["gates"].values())
    first = {
        k: first_action([g["results"][k]["all"]["ledger"] for g in results.values()])
        for k in results["initial"]["results"]
    }
    for g in results.values():
        g["checks"]["first"] = all(v["net"] > 0 for v in first.values())
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_driftbank"
    )
    out["first_action"] = first
    return out


if __name__ == "__main__":
    run(build)
