"""Post-selection stability diagnostics. No new forecast or fitted parameter."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_termeras import audit, episodes, periods
from .run_city_resale_trail import corrected

PARENT = "city-resale-termbox-20261215-v1.json"
PARENT_SHA = "00941a966689a233a90314600dca8c6585a6bdc2d8a1f5b9106de46c5e54e5c2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TERMERAS_PROTOCOL_20261215.md"
PROTOCOL_SHA = "4e3a9f9a93ab5340503d5efd2191993310ca73a8eb574dc91eb3b19ffc1591d5"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("unexpected actual windows")
    result: dict[str, dict] = {}
    paths = {}
    for s, g in doc["publication_proxy"].items():
        result[s] = {}
        for k, members in g["groups"].items():
            tape = g["windows"] if k == "primary" else g["windows"][19:]
            seq = [{**w, "cities": {a: w["cities"][a] for a in members}} for w in tape]
            z = periods(seq)
            if any(
                z["all"]["scores"][a] != g["results"][k]["all"]["scores"][a]
                for a in "LP"
            ):
                raise ValueError("changed scores")
            result[s][k] = {"periods": z, "episodes": episodes(seq)}
            if k in ("primary", "other48", "market16"):
                paths[s + "/" + k] = seq
    tables = audit(doc["hindsight"]["cells"], paths)
    if len(tables) != doc["hindsight"]["recent"]:
        raise ValueError("different decision tables")
    for prefix in ("", "run_"):
        file = f"scripts/analysis/{prefix}city_resale_termeras.py"
        doc["code_sha256"][file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        "kind": "city_resale_termeras_v1",
        "inputs": {**doc["inputs"], PARENT: PARENT_SHA},
        "sources": doc["sources"],
        "code_sha256": doc["code_sha256"],
        "protocol_sha256": PROTOCOL_SHA,
        "diagnostics": result,
        "tables": tables,
        "passed": any(x["failure"] is None for x in tables),
        "retrieval": doc["retrieval"],
        "verified_forecast_accuracy": None,
        "sensitivity_only": True,
    }


if __name__ == "__main__":
    run(build)
