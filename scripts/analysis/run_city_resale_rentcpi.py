"""Rent versus services: score timing and directional controls on matched calls."""

from collections import Counter
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_direction_metrics import hit, scores
from .city_fold_harness import run
from .city_resale_rentcpi import ARMS, replay
from .city_resale_rentcpi_source import DATA, MODULE, PROTOCOL, PROTOCOL_SHA, decode
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-twinbase-20261215-v1.json"
PARENT_SHA = "e4cf50f3036d0e12b1cfb765b6acdd29b8f6a24ba54785aab165b73b2583bb89"
DATA_SHA = "5b8b89a08e85d362a5316f6c762eb68c1aa7dcce2dd7345938da72edc7b48e52"


def summary(seq):
    cells = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cells),
        "months": len(seq),
        "scores": {a: scores(cells, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cells if changed(c, a)], a, "L") for a in ARMS},
    }


def timing(rows):
    seq = [w for w in rows if w["visible"] and w["aligned"]]
    result = summary(seq)
    records = [c for w in seq for c in w["cities"].values()]
    for a, b in ("PH", "HP"):
        unique = [c for c in records if changed(c, a) and not changed(c, b)]
        result[a + "_only"] = paired(unique, a, "L")
    if (
        result["P_only"]["net"] - result["H_only"]["net"]
        != result["moves"]["P"]["net"] - result["moves"]["H"]["net"]
    ):
        raise ValueError("timing mismatch")
    return result


def report(seq, members, prior):
    rows = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in seq]
    visible = [w for w in rows if w["visible"]]
    z = {
        "all": summary(rows),
        "recent": summary(rows[-70:]),
        "visible": summary(visible),
        "rebased": summary([w for w in visible if w["cpi_month"] >= "2026-01"]),
        "timing": timing(rows),
        "stress": stress(rows),
    }
    monthly: Counter[str] = Counter()
    for w in rows:
        for c in w["cities"].values():
            if changed(c, "P"):
                monthly[w["reference_month"]] += int(hit(c, "P")) - int(hit(c, "L"))
    z["stress"].update(
        by_release=dict(monthly),
        without_release=monthly.total() - max([0, *monthly.values()]),
    )
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("benchmark drift")
    return z


def passes(z, k, stage):
    if not gate(z, False):
        return False
    moves = z["all"]["moves"]
    time = z["timing"]["scores"]
    return k not in ("other48", "market16") or (
        moves["P"]["net"] > max(moves[a]["net"] for a in "MYS")
        and all(
            z["stress"][key] > 0 for key in ("spaced", "two_months", "without_release")
        )
        and (stage != "initial" or time["P"]["hits"] > time["H"]["hits"])
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, DATA: DATA_SHA})
    doc["code_sha256"][MODULE] = sha256((ROOT / MODULE).read_bytes()).hexdigest()
    series = decode(_verified(ROOT / DATA, DATA_SHA))
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual windows")
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        if max(w["issued_on"] for w in g["windows"]) >= min(
            v["actual"][:10] for v in series.values()
        ):
            raise ValueError("retrieval overlap")
        tape = replay(g["windows"], {"initial": 2, "revision": 1}[s], series, prices)
        groups = {k: v for k, v in g["groups"].items() if not k.startswith("fixed")}
        out = results[s] = {
            "windows": tape,
            "groups": groups,
            "results": {},
            "checks": {},
        }
        for k, members in groups.items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            out["checks"][k] = passes(z, k, s)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rentcpi"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        bands_available_at=doc["bands_available_at"],
        early_price_available_at=doc["early_price_available_at"],
        rent_available_at=max(x["actual"] for x in series.values()),
        independent_city_verified=False,
    )
    return final


if __name__ == "__main__":
    run(build)
