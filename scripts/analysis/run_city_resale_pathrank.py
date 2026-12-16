"""Audit market and within-direction contributions on identical city-months."""

from collections import defaultdict
from math import fsum
from statistics import mean

from . import city_resale_originclock as scoring
from . import city_resale_pathrank as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathrisk import metrics
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathdrift-20261216-v1.json"
PARENT_SHA = "9c518b6dcdf47a0026d6066526524298ba9caf6653ff2fc05f68f9dec2a8346c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHRANK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "51af5d5261f711f4d48126a7b8ebdf091eb05ba1a005e4b9c4ed24df5b7335e3"
NAMES = ("recent", "D", "B", "C", "P")


def forecast(w):
    rows = {
        k: [v["actions"], *[v["scores"][a] for a in NAMES]]
        for k, c in w["cities"].items()
        if (v := c["estimate"])
    }
    return {"origin": w["origin"], "last": w["last"], "rows": rows}


def compare(tape, keys):
    blocks = defaultdict(list)
    for w in tape:
        for k in keys:
            c = w["cities"][k]
            v = c["estimate"]
            if v:
                h = c["forecast_sign"]["A"]
                blocks[w["origin"], h].append((v["scores"], -h * c["observed_sign"]))
    scores = {}
    for a in NAMES:
        z = scores[a] = metrics(blocks, a)
        if not z["n"]:
            raise ValueError("no fitted origins")
        center = 0
        wins = []
        for rows in blocks.values():
            residual = mean(p[a] - int(y == 1) for p, y in rows)
            center += len(rows) * residual**2
            pairs = [
                (p[a] > q[a]) + 0.5 * (p[a] == q[a])
                for p, y in rows
                if y == 1
                for q, x in rows
                if x != 1
            ]
            if pairs:
                wins.append(mean(pairs))
        z.update(
            between=center / z["n"],
            within=z["brier"] - center / z["n"],
            pair_blocks=len(wins),
            balanced_auc=mean(wins) if wins else None,
        )
    years = defaultdict(list)
    expected = 0
    for (t, _), rows in blocks.items():
        expected += sum(p["P"] > 0.5 for p, _ in rows) * mean(y for _, y in rows)
        for p, y in rows:
            years[t[:4]].append(
                (p["B"] - int(y == 1)) ** 2 - (p["P"] - int(y == 1)) ** 2
            )
    drop = {
        k: mean(x for j, row in years.items() if j != k for x in row) for k in years
    }
    return {
        "scores": scores,
        "expected_net": expected,
        "drop_year": min(drop.values()),
        "gain": fsum(fsum(row) for row in years.values()) / scores["P"]["n"],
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
        tape = model.replay(
            panel, stage, cal, doc["publication_proxy"][stage]["forecasts"]
        )
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["forecasts"] = list(map(forecast, tape))
        for k in (*REQUIRED, "external"):
            audit = z["audit"][k]
            audit["comparison"] = compare(tape[19:], g["groups"][k])
            audit["recent_comparison"] = compare(tape[-70:], g["groups"][k])
            if k in REQUIRED:
                for p in (audit["P"], audit["strict"]["P"]):
                    z["checks"][k] &= (
                        min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                        and p["delta"] <= 0
                    )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathrank"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True, score_order=NAMES)
    return out


if __name__ == "__main__":
    run(build)
