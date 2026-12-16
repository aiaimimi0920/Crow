"""Compare a published weekly turnover leg with its non-overlapping prefix."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_baseweek as model
from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_bjhalf import PARENT as GUARD
from .run_city_resale_flatfill import sources
from .run_city_resale_monthtail import prepare
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankstep-20261216-v1.json"
PARENT_SHA = "e44191aec529673eed60e1535cad9b9d5bc92443f8f95b9c45b145c1bda51f24"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BASEWEEK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "9e7e1b4a29926c92c479c170b1ebadd1aeb733911c7ce1b16d7d25dacb147d76"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    reports, stamp = prepare(doc)
    allowed = json.loads(_verified(OUTPUT_ROOT / GUARD, doc["inputs"][GUARD]))[
        "allowed"
    ]
    checks = model.inspect(reports, allowed)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("real retrieval clock")
        for delay in (0, 7):
            tape = model.replay(g, cal, stage, reports, checks, delay)
            q = score(g, tape, cal)
            model.summarize(q, g, cal)
            if not delay:
                z = results[stage] = q
                z["loss"] = loss(g, tape)
                for tag, stats in z["results"].items():
                    start = 0 if tag == "primary" else 19
                    if tag not in z["signal"]:
                        continue
                    rows = tape[start:][-38:]
                    if rows[0]["origin"][:7] != "2023-03":
                        raise ValueError("different last window")
                    cells = [w["cities"][k] for w in rows for k in g["groups"][tag]]
                    stats["later"] = {"scores": {a: scores(cells, a) for a in "APBCD"}}
            else:
                z["delayed"] = q
        for tag, signal in z["signal"].items():
            late = z["delayed"]["audit"][tag]["P"]
            s = z["results"][tag]["all"]["scores"]
            after = z["results"][tag]["later"]["scores"]
            z["checks"]["extra_" + tag] = (
                signal["without_cd"] > 0
                and z["loss"][tag]["passed"]
                and late["net"] >= 0
                and late["delta"] <= 0
                and after["P"]["hits"] >= after["A"]["hits"]
                and after["P"]["mae_pp"] <= after["A"]["mae_pp"]
                and all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_baseweek"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        report_pairs=checks,
        monthtail_available_at=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
