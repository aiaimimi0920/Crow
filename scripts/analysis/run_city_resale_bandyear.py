"""Reconcile both clocks, original B actions and all six area-band assignments."""

import json
from collections import Counter
from datetime import date

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_bandyear import ARMS, replay
from .city_resale_bandyear_source import PROTOCOL, PROTOCOL_SHA, code
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-misscover-20261215-v1.json"
PARENT_SHA = "586f2228bd0d79ff4ca3dec9a2e535432927cee0511b6d3503c4248703efd493"
PRICES = "city-resale-mortstock-20261215-v1.json"
BASE = "city-resale-leaderbase-20261215-v1.json"
FACTS = "city-resale-bandyear-source-20261215-v1.json"
FACTS_SHA = "ba2bcb1feca6b0d9cc5cf40d25aaf8a619898dfba0860087880738c0ccb900ce"


def validate(doc, books):
    data = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    if (
        data["protocol_sha256"] != PROTOCOL_SHA
        or data["code_sha256"] != code()
        or data["basis"] != "month_and_year_1000"
    ):
        raise ValueError("different source")
    for f, h in data["inputs"].items():
        _verified(OUTPUT_ROOT / f, h)
        if doc["inputs"].setdefault(f, h) != h:
            raise ValueError("different anchors")
    doc["inputs"][FACTS] = FACTS_SHA
    doc["code_sha256"].update(data["code_sha256"])
    old = sizes(doc, books)
    for m, entry in data["sources"].items():
        d = date.fromisoformat(m + "-01")
        for group in old:
            for k, values in group[d].items():
                if [x[0] for x in entry["ticks"]["resale"][k]] != values:
                    raise ValueError((m, k, "different resale anchor"))
    return data


def summary(seq):
    cells = [c for w in seq for c in w["cities"].values()]
    eligible = [c for c in cells if c["upgrade"] and c["complete"]]
    return {
        "n": len(cells),
        "complete": sum(c["complete"] for c in cells),
        "upgrades": sum(c["upgrade"] for c in cells),
        "eligible": len(eligible),
        "potential": sum(c["observed_sign"] < 0 for c in eligible),
        "bull_misses": sum(
            c["forecast_sign"]["L"] > 0 and c["observed_sign"] < 0 for c in cells
        ),
        "scores": {a: scores(cells, a) for a in ("N", "L", *ARMS)},
        "moves": {a: paired([c for c in cells if changed(c, a)], a, "L") for a in ARMS},
    }


def report(seq, members, old, prior):
    rows = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in seq]
    z = {"all": summary(rows), "recent": summary(rows[-70:]), "stress": stress(rows)}
    events = {
        (w["origin"], k) for w in rows for k, c in w["cities"].items() if c["upgrade"]
    }
    if events != {(e["origin"], e["city"]) for e in old["ledger"] if "L" in e["flags"]}:
        raise ValueError("different city choices")
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if f["U"] != old[tag]["scores"]["B"] or any(
            f[a] != prior[tag]["scores"][a] for a in "NL"
        ):
            raise ValueError("different baseline scores")
    monthly: Counter[str] = Counter()
    outside = 0
    for w in rows:
        for k, c in w["cities"].items():
            if changed(c, "P"):
                gain = -c["observed_sign"]
                monthly[w["reference_month"]] += gain
                if k not in ("北京", "深圳"):
                    outside += gain
    z["stress"].update(
        without_pair=outside,
        by_release=dict(monthly),
        without_release=sum(monthly.values()) - max([0, *monthly.values()]),
    )
    return z


def passes(z, main):
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        for a in "NL":
            if (
                f["P"]["hits"] < f[a]["hits"] + int(tag == "all")
                or f["P"]["mae_pp"] > f[a]["mae_pp"]
                or f["P"]["directional_n"] < f[a]["directional_n"]
            ):
                return False
    moves = z["all"]["moves"]
    return not main or (
        all(moves["P"]["net"] > moves[a]["net"] for a in ARMS[1:])
        and all(
            z["stress"][k] > 0
            for k in ("without_pair", "spaced", "two_months", "without_release")
        )
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("check actual retrieval")
    facts = validate(doc, books)
    cal, _ = sources(doc, books)
    prices, base = [
        json.loads(_verified(OUTPUT_ROOT / f, doc["inputs"][f]))["publication_proxy"]
        for f in (PRICES, BASE)
    ]
    results: dict[str, dict] = {}
    for s, g in prices.items():
        old = base[s]["results"]
        ledger = old["joint"]["ledger"] + old["market16"]["ledger"]
        if (
            max(w["issued_on"] for w in g["windows"])
            >= facts["input_available_at"][:10]
        ):
            raise ValueError("review actual windows")
        tape = replay(
            g["windows"],
            cal,
            {"initial": 2, "revision": 1}[s],
            facts["sources"],
            ledger,
        )
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, prior in g["results"].items():
            z = report(
                tape if k == "primary" else tape[19:], g["groups"][k], old[k], prior
            )
            out["results"][k] = z
            out["checks"][k] = passes(z, k == "joint")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bandyear"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        bands_available_at=facts["input_available_at"],
    )
    return final


if __name__ == "__main__":
    run(build)
