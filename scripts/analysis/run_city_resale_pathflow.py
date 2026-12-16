"""Matched release masks and fixed-parameter, one-issue delays."""

from collections import Counter, defaultdict
from datetime import datetime
from statistics import mean

from . import city_resale_originclock as scoring
from . import city_resale_pathflow as model
from .city_credit import schedule
from .city_fold_harness import run
from .city_resale_pathquota import folds
from .market_release_2026 import BEIJING
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathpart import contrast
from .run_city_resale_pathrank import NAMES, compare, forecast
from .run_city_resale_pipeline import supplies
from .run_city_resale_termsplit_source import reports
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathpart-20261216-v1.json"
PARENT_SHA = "ee6e43e76b97737571dda4cd1fa787c88d8478dc9ec0e6605ef2cc302f73cbb9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHFLOW_PROTOCOL_20261216.md"
PROTOCOL_SHA = "575d370c9b65be7acfc6d205713bf8c1383da8c9d915837e890b82be84f22d5f"
CONTROLS = ("B", "C", "D", *model.DELAYS)


def record(w):
    result = forecast(w)
    delays = {
        k: [w["cities"][k]["estimate"]["scores"][a] for a in model.DELAYS]
        for k in result["rows"]
    }
    return dict(result, report=w["report"], delays=delays)


def by_mask(tape, keys):
    out = {}
    periods = Counter()
    rows = defaultdict(list)
    for w in tape:
        values = []
        for k in keys:
            c = w["cities"][k]
            if c["estimate"]:
                values.append(
                    (
                        c["estimate"]["scores"],
                        -c["forecast_sign"]["A"] * c["observed_sign"],
                    )
                )
        if values:
            tag = "".join(
                "0" if w["report"][key]["value"] is None else "1"
                for key in ("sales", "credit")
            )
            periods[tag] += 1
            rows[tag].extend(values)
    for tag, batch in rows.items():
        out[tag] = {
            "months": periods[tag],
            "n": len(batch),
            "arms": {
                a: {
                    "brier": mean((p[a] - int(y == 1)) ** 2 for p, y in batch),
                    "net": sum(y for p, y in batch if p[a] > 0.5),
                    "actions": sum(p[a] > 0.5 for p, _ in batch),
                }
                for a in ("P", *CONTROLS)
            },
        }
    return out


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    records = supplies(doc)
    credit = schedule(reports(), datetime.now(BEIJING).date(), "publication_proxy")
    results = {}
    for stage, g in panel.items():
        parent = doc["publication_proxy"][stage]
        tape = model.replay(
            panel, stage, cal, parent["forecasts"], folds(g["groups"]), records, credit
        )
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["forecasts"] = list(map(record, tape))
        for k in (*REQUIRED, "external"):
            item = z["audit"][k]
            keys = g["groups"][k]
            for tag, seq in (
                ("comparison", tape[19:]),
                ("recent_comparison", tape[-70:]),
            ):
                report = item[tag] = compare(seq, keys)
                report["contrast"] = {a: contrast(seq, keys, a) for a in CONTROLS}
                report["masks"] = by_mask(seq, keys)
            if k in REQUIRED:
                for p in (item["P"], item["strict"]["P"]):
                    z["checks"][k] &= (
                        min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                        and p["delta"] <= 0
                    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathflow"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        score_order=NAMES,
        delay_order=model.DELAYS,
    )
    return out


if __name__ == "__main__":
    run(build)
