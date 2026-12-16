"""Audit monetary timing on the same opportunity rows and substitution controls."""

import json
from datetime import date

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_liquidity import calendar
from .city_resale_splitcycle import controls
from .city_resale_splitmoney import PAIRS, replay, schedule
from .city_reversal_metrics import paired
from .run_city_liquidity import MONEY
from .run_city_regime import _verified
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderfreeze import wins
from .run_city_resale_lowecho import baselines
from .run_city_resale_splitwave import PARENT as SPLIT
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-splitwave-20261215-v2.json"
PARENT_SHA = "36db0fbe932f5d65d04e9188c0eea25052912cfb1f23cc318f92bdea7d0d2e77"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SPLITMONEY_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e5e5b867064a0b058f53aed70397d8074dbeba8a388528b3a8c3e7337c74941a"


def study(seq, tape, prior, size):
    z = evaluate(seq, tape, PAIRS, "P", "L", "LBNJK", "")
    for tag, n in (("all", len(seq)), ("recent", 70)):
        a = z[tag]
        if (
            any(a["scores"][k] != prior[tag]["scores"][k] for k in "LBNJK")
            or a["scores"]["A"] != prior[tag]["scores"]["P"]
        ):
            raise ValueError("different baseline")
        v = a["controls"] = controls(
            [r for r in tape if r["origin"] >= seq[-n]["origin"]], size, a["n"]
        )
        p = a["pairs"]["P-L"]
        if (
            p["net"] != v["net"][0]
            or abs(p["mae_delta_pp"] - v["mae_delta_pp"][0]) > 1e-12
        ):
            raise ValueError("different unshifted effect")
    for name, omit, years in (
        ("without_2019", set(), {"2019"}),
        ("other_years", set(), {"2014", "2019"}),
        ("without_bj_sz", {"北京", "深圳"}, set()),
    ):
        z[name] = paired(
            [
                c
                for w in seq
                if w["origin"][:4] not in years
                for k, c in w["cities"].items()
                if k not in omit
            ],
            "P",
            "L",
        )
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    old = json.loads(_verified(OUTPUT_ROOT / SPLIT, doc["inputs"][SPLIT]))[
        "publication_proxy"
    ]
    data = json.loads(_verified(MONEY, doc["inputs"][MONEY.name]))["sources"]
    as_of = date.fromisoformat(doc["news_available_at"][:10])
    cal = calendar(data, as_of, "publication_proxy")
    actual = calendar(data, as_of, "retrieval")
    results: dict[str, dict] = {}
    for s, key, rows, _ in baselines(doc, proxy, markets, books):
        if min(x[0] for x in actual.values()).isoformat() <= rows[-1]["issued_on"]:
            raise ValueError("review actual money dates")
        prior = old[s]["results"][key]
        timeline = schedule(rows, cal)
        seq, tape = replay(rows, prior["ledger"], timeline)
        z = study(seq, tape, prior, 16 if key == "market16" else 52)
        g = results.setdefault(s, {"results": {}, "checks": {}, "timeline": {}})
        for t, event in timeline.items():
            if g["timeline"].setdefault(t, event) != event:
                raise ValueError("different money clocks")
        g["results"][key] = z
        if key in ("joint", "primary"):
            g["checks"][key] = z["passes"]
            g["checks"][key + "_other"] = wins(z["without_2019"])
        if key in ("external", "market16"):
            g["checks"][key] = wins(z["all"]["pairs"]["P-L"])
        if key == "joint":
            g["checks"]["without_bj_sz"] = wins(z["without_bj_sz"])
            a = z["all"]
            v = a["controls"]
            g["checks"]["controls"] = all(
                a["scores"]["P"]["hits"] > a["scores"][k]["hits"] for k in "HDASY"
            ) and v["net"][0] > max(v["blind"], *v["net"][1:])
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_splitmoney"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
