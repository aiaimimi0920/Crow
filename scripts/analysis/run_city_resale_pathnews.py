"""Split repeated credit levels from incremental decisions on matched news."""

from collections import Counter

from . import city_resale_originclock as scoring
from . import city_resale_pathnews as model
from .city_fold_harness import run
from .city_resale_pathquota import folds
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathpart import contrast
from .run_city_resale_pathrank import NAMES, compare, forecast
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathflow-20261216-v1.json"
PARENT_SHA = "04f09095fdd97aa04f4ce59fadc76b434ad546ad3fa51e3c5b15be3641e9aa26"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHNEWS_PROTOCOL_20261216.md"
PROTOCOL_SHA = "b289752a4f41274d9a4ef346b17c718b559ac8e54ef4452331e22ec94bb77fdf"


def decisions(tape, keys, frozen):
    rows = {k: Counter(n=0, net=0) for k in ("repeat", "other", "added", "removed")}
    for i, w in enumerate(tape):
        if not frozen[i]["rows"]:
            continue
        a, b = [v["report"]["credit"]["value"] for v in frozen[i - 1 : i + 1]]
        repeat = a == b and a in (-1, 1)
        for k in keys:
            c = w["cities"][k]
            if not c["estimate"]:
                continue
            gain = -c["forecast_sign"]["A"] * c["observed_sign"]
            if "P" in frozen[i]["rows"][k][0]:
                rows["repeat" if repeat else "other"].update(n=1, net=gain)
            moves = c["estimate"]["actions"]
            if ("P" in moves) != ("B" in moves):
                if "P" in moves:
                    rows["added"].update(n=1, net=gain)
                else:
                    rows["removed"].update(n=1, net=-gain)
    return rows


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    if tuple(doc["score_order"]) != NAMES:
        raise ValueError("different score order")
    cal, _ = sources(doc, books)
    results = {}
    panel = read(doc, PANEL)
    for stage, g in panel.items():
        parent = doc["publication_proxy"][stage]
        frozen = parent["forecasts"]
        tape = model.replay(panel, stage, cal, frozen, folds(g["groups"]))
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["forecasts"] = [
            dict(forecast(w), news=w["news"], fits=w["fits"]) for w in tape
        ]
        for k in (*REQUIRED, "external"):
            item = z["audit"][k]
            keys = g["groups"][k]
            item["decisions"] = decisions(tape, keys, frozen)
            for tag, seq in (
                ("comparison", tape[19:]),
                ("recent_comparison", tape[-70:]),
            ):
                report = item[tag] = compare(seq, keys)
                report["contrast"] = {a: contrast(seq, keys, a) for a in "BCD"}
            if k in REQUIRED:
                for p in (item["P"], item["strict"]["P"]):
                    z["checks"][k] &= (
                        min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                        and p["delta"] <= 0
                    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathnews"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True, score_order=NAMES)
    return out


if __name__ == "__main__":
    run(build)
