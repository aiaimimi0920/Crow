"""Paired relative-record replay plus one already-seen, separate settlement."""

import json
from datetime import date
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_relbreak import audit, project
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fenceweak-20261215-v1.json"
PARENT_SHA = "a3c5fd3d48dcde00f4c167ae7d8da2bafd4a58082bf6c4dec8bb9b39c4ec4d0a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RELBREAK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "0a833f2bb08bc1f002d126dd348400409025cc90dec60c1205cd6ff24c8d4524"
NOVEMBER = "city-resale-november-20261215-v1.json"
NOVEMBER_SHA = "cb84beee229914e2ed6e8d808b54e12bfe465f2dfd526c57175c36c134f22466"


def supplement(doc, cal):
    nov = json.loads(_verified(OUTPUT_ROOT / NOVEMBER, NOVEMBER_SHA))
    doc["inputs"][NOVEMBER] = NOVEMBER_SHA
    for key in ("inputs", "sources", "code_sha256"):
        for path, digest in nov[key].items():
            if doc[key].setdefault(path, digest) != digest:
                raise ValueError("different November dependency")
            _verified((OUTPUT_ROOT if key == "inputs" else ROOT) / path, digest)
    t = date(2026, 5, 1)
    for k, value in nov["november_ticks"].items():
        y = prod(cal[add_months(t, j)][1][k] for j in range(1, 6)) * value
        for w in nov["publication_proxy"].values():
            if abs((y - 10**18) / 10**16 - w["cities"][k]["observed_pct"]) > 1e-10:
                raise ValueError("different May settlement")
    return nov


def extra(nov, cal, stage, lag):
    w = nov["publication_proxy"][stage]
    groups = nov["groups"]
    row = project({**w, "origin": "2026-05-12"}, groups, cal, lag, True, True)
    out = {}
    for key, members in groups.items():
        z = audit([row], members, "U")
        cells = [row["cities"][k] for k in members]
        z["scores"]["V"] = scores(cells, "V")
        for a in ("U", "V"):
            if z["scores"][a] != w["results"][key]["scores"][a]:
                raise ValueError("wrong extra score")
        out[key] = z
    return out


def improves(info):
    for part in info["all"].values():
        if part["split"]["minority"]["net"] <= 0:
            return False
        if part["arms"]["P"]["net"] <= part["expected"]:
            return False
    return all(
        part["U"]["arms"]["P"]["net"] >= 0
        and part["U"]["arms"]["P"]["mae_delta_pp"] <= 0
        for part in info.values()
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    nov = supplement(doc, cal)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        lag = {"initial": 2, "revision": 1}[stage]
        tape = [
            project(w, g["groups"], cal, lag, i >= 19)
            for i, w in enumerate(g["windows"])
        ]
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "checks": {},
            "results": {},
            "audit": {},
            "may_separate": extra(nov, cal, stage, lag),
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            info = out["audit"][k] = {
                name: {a: audit(part, members, a) for a in "UJ"}
                for name, part in (("all", seq), ("recent", seq[-70:]))
            }
            if k in REQUIRED:
                ok = passes(z, "P")
                if k in ("joint", "market16"):
                    ok = ok and improves(info)
                out["checks"][k] = ok
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_relbreak"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        post_hoc=True,
        november_available_at=nov["source"]["input_available_at"],
    )
    return final


if __name__ == "__main__":
    run(build)
