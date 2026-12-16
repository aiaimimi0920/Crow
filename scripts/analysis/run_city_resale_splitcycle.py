"""Replay a paired new-versus-resale cycle test with fixed city permutations."""

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_splitcycle import PAIRS, controls, replay
from .city_reversal_metrics import paired
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderfreeze import wins
from .run_city_resale_lowecho import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-overhang-20261215-v2.json"
PARENT_SHA = "8045d141188120f82c689424c7c219e4d3be69e0e0e9cff02ca812075386ff7e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SPLITCYCLE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "d2941562130d43a2c0d1fac4741f36189d0c2c3ff2e942ecc328e0456281ed67"


def study(seq, prior, size):
    tape = [c["record"] for w in seq for c in w["cities"].values() if c["record"]]
    z = evaluate(seq, tape, PAIRS, "P", "L", "LBNJK", "")
    for tag, n in (("all", len(seq)), ("recent", 70)):
        a = z[tag]
        if any(a["scores"][k] != prior[tag]["scores"][k] for k in "LBNJK"):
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
    for name, omit, year in (
        ("without_2019", set(), "2019"),
        ("without_hb", {"武汉", "宜昌", "襄阳"}, None),
        ("without_bj_sz", {"北京", "深圳"}, None),
    ):
        z[name] = paired(
            [
                c
                for w in seq
                if w["origin"][:4] != year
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
    pairs = calendars(doc, books)
    results: dict[str, dict] = {}
    index: dict[str, dict] = {}
    for s, key, rows, _ in baselines(doc, proxy, markets, books):
        seq = replay(rows, pairs[key == "market16"])
        if key in ("primary", "external"):
            for w in seq:
                t = w["origin"]
                for k, c in w["cities"].items():
                    source = (
                        index[s][t]["cities"][k]["record"] if t in index[s] else None
                    )
                    if source != c["record"]:
                        raise ValueError("different subset actions")
        if key == "joint":
            index[s] = {w["origin"]: w for w in seq}
        z = study(
            seq,
            doc["publication_proxy"][s]["results"][key],
            16 if key == "market16" else 52,
        )
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        if key in ("joint", "primary"):
            g["checks"][key] = z["passes"]
        if key in ("external", "market16"):
            g["checks"][key] = wins(z["all"]["pairs"]["P-L"])
        if key == "joint":
            g["checks"]["without_bj_sz"] = wins(z["without_bj_sz"])
            a = z["all"]
            v = a["controls"]
            g["checks"]["controls"] = all(
                a["scores"]["P"]["hits"] > a["scores"][k]["hits"] for k in "DYS"
            ) and v["net"][0] > max(v["blind"], *v["net"][1:])
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_splitcycle"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
