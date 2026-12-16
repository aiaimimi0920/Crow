"""Score partial realization against unchanged ranking and matched historical controls."""

from collections import Counter, defaultdict
from statistics import mean

from . import city_resale_originclock as scoring
from . import city_resale_pathpart as model
from .city_fold_harness import run
from .city_resale_pathquota import folds
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathquota import interval
from .run_city_resale_pathrank import NAMES, compare, forecast
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathquota-20261216-v1.json"
PARENT_SHA = "da5ca4838a637d2ed7e59b001ddbc94ed7512a7745c6806d119609a45ed9ca45"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHPART_PROTOCOL_20261216.md"
PROTOCOL_SHA = "698dd8e52d9669c5ff3cad3d4de9ee1d3f07b5f5bbd049b135fbbc75687366b1"


def contrast(seq, keys, arm):
    years = defaultdict(list)
    months = []
    cities = Counter()
    moves = Counter()
    for w in seq:
        batch = []
        for k in keys:
            c = w["cities"][k]
            v = c["estimate"]
            if not v:
                continue
            net = -c["forecast_sign"]["A"] * c["observed_sign"]
            event = int(net == 1)
            p = v["scores"]
            batch.append((p[arm] - event) ** 2 - (p["P"] - event) ** 2)
            if (p[arm] > 0.5) != (p["P"] > 0.5):
                change = net if p["P"] > 0.5 else -net
                cities[k] += change
                moves.update(n=1, net=change)
        if batch:
            months.append(batch)
            years[w["origin"][:4]].extend(batch)
    return {
        "interval": interval(months),
        "mean": mean(x for r in months for x in r),
        "drop_year": min(
            mean(x for y, r in years.items() if y != excluded for x in r)
            for excluded in years
        ),
        "cities": dict(cities),
        "changed": dict(moves),
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        parent = doc["publication_proxy"][stage]
        tape = model.replay(panel, stage, cal, parent["forecasts"], folds(g["groups"]))
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["forecasts"] = [dict(forecast(w), prefix=w["prefix"]) for w in tape]
        for k in (*REQUIRED, "external"):
            item = z["audit"][k]
            keys = g["groups"][k]
            for tag, seq in (
                ("comparison", tape[19:]),
                ("recent_comparison", tape[-70:]),
            ):
                report = item[tag] = compare(seq, keys)
                report["contrast"] = {a: contrast(seq, keys, a) for a in "BD"}
            item["start_effect"] = item["B"]["net"] - parent["audit"][k]["C"]["net"]
            if k in REQUIRED:
                for p in (item["P"], item["strict"]["P"]):
                    z["checks"][k] &= (
                        min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                        and p["delta"] <= 0
                    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathpart"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True, score_order=NAMES)
    return out


if __name__ == "__main__":
    run(build)
