"""Keep alert quality, actual flips and post-hoc bounds separate."""

from collections import Counter, defaultdict
from fractions import Fraction
from statistics import mean

from . import city_resale_originclock as scoring
from . import city_resale_pathrisk as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-originmatch-20261216-v1.json"
PARENT_SHA = "bcb7e72cb0fd247c349e90a76ab7f109f35afb344a0d3427a4dd8c0e81ad22e2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHRISK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "994d3b43ada2e71cb8d0352c101f39bc12dfbd4046fd152f449bb9765f6baf55"


def metrics(blocks, key):
    pairs = wins = ties = tp = fp = fn = 0
    losses, means = [], []
    for group in blocks.values():
        good = [p[key] for p, net in group if net == 1]
        bad = [p[key] for p, net in group if net != 1]
        tp += sum(3 * q >= 1 for q in good)
        fp += sum(3 * q >= 1 for q in bad)
        fn += sum(3 * q < 1 for q in good)
        loss = [(float(p[key]) - int(net == 1)) ** 2 for p, net in group]
        losses.extend(loss)
        means.append(mean(loss))
        for a in good:
            for b in bad:
                pairs += 1
                wins += a > b
                ties += a == b
    return {
        "n": len(losses),
        "blocks": len(means),
        "brier": mean(losses) if losses else None,
        "balanced_brier": mean(means) if means else None,
        "pairs": pairs,
        "auc": (wins + ties / 2) / pairs if pairs else None,
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def alert(tape, keys):
    blocks = defaultdict(list)
    bins = Counter()
    for w in tape:
        for k in keys:
            c = w["cities"][k]
            p = c["risk"]
            if p is None or p["rate"] is None:
                continue
            h = c["forecast_sign"]["A"]
            gain = -h * c["observed_sign"]
            blocks[w["origin"], h].append((p, gain))
            if p["rate"] > Fraction(1, 2):
                bins[p["rate"]] += gain
    return {k: metrics(blocks, k) for k in ("rate", "base")}, bins


def ceiling(bins):
    levels = sorted(set().union(*bins), reverse=True)
    net = [0] * len(bins)
    best = 0
    for q in levels:
        net = [n + b[q] for n, b in zip(net, bins, strict=True)]
        best = max(best, min(net))
    return {"levels": len(levels), "best_min_net": best}


def forecasts(w):
    return {
        "origin": w["origin"],
        "last": w["last"],
        "rows": {
            k: [
                str(p["base"]),
                str(p["rate"]) if p["rate"] is not None else None,
                p["simple_months"],
                p["months"],
                p["last"],
                p["actions"],
            ]
            for k, c in w["cities"].items()
            if (p := c["risk"])
        },
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results, bins = {}, []
    for stage, g in panel.items():
        tape = model.replay(panel, stage, cal)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["forecasts"] = [forecasts(w) for w in tape]
        for k in REQUIRED:
            audit = z["audit"][k]
            # The first 19 signatures only contain the four original cities.
            audit["alert"], levels = alert(
                tape if k == "primary" else tape[19:], g["groups"][k]
            )
            bins.append(levels)
            for p in (audit["P"], audit["strict"]["P"]):
                z["checks"][k] &= (
                    min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                    and p["delta"] <= 0
                )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathrisk"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True, ceiling=ceiling(bins))
    return out


if __name__ == "__main__":
    run(build)
