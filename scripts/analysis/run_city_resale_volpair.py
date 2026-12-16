"""Score all signed-volume opportunities separately from the model interventions."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_volpair as model
from .city_fold_harness import run
from .city_registered_volume import sources as registry
from .city_resale_demandbridge import support
from .city_resale_demandline import load
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_demandbridge import EVENTS
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-loadbridge-20261215-v1.json"
PARENT_SHA = "c9f9a941aa4b44f25291f7598ce7f0b992413e1cd6a04c9edebeedd72033f31b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOLPAIR_PROTOCOL_20261215.md"
PROTOCOL_SHA = "29e9af0975e52c7249130ab110809440d89bad0fac17035071fb0ab151a4aed0"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, model.MANIFEST: model.DIGEST})
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    original = json.loads(_verified(OUTPUT_ROOT / EVENTS, doc["inputs"][EVENTS]))[
        "attribution"
    ]
    articles = model.articles()
    stamp = max(r["retrieved"] for r in articles)
    data = load(doc)[0]
    base = doc["publication_proxy"]
    windows = base["initial"]["windows"]
    pools = {
        "北京": ("北京", model.extend(data["北京"], articles)),
        "original": ("北京", data["北京"]),
        "inferred": ("北京", model.extend(data["北京"], articles, True)),
        "深圳": ("深圳", data["深圳"]),
        "广州": ("广州", registry()["广州"]),
    }
    audits = {}
    for tag, (k, d) in pools.items():
        seq = windows if k == "北京" else windows[19:]
        scans = model.scan(seq, cal, k, d)
        audits[tag] = model.audit(scans, seq, d, k)
    results: dict[str, dict] = {}
    for s, g in base.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review acquisition date")
        marks = support(original[s]["differences"], g["windows"])
        tape = model.replay(
            g,
            cal,
            {"initial": 2, "revision": 1}[s],
            {k: audits[k]["windows"] for k in model.LOCAL},
            marks,
        )
        stats = model.pressure(tape)
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": stats,
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = out["results"][k] = report(seq, members, g["results"][k])
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
        pairs = out["results"]["joint"]["all"]["pairs"]
        out["checks"]["replication"] = min(*stats["early"].values(), stats["drop"]) > 0
        out["checks"]["controls"] = pairs["P-J"]["net"] > max(
            pairs[a + "-J"]["net"] for a in "ABCD"
        )
        out["checks"]["unseen_period"] = False
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_volpair"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        volpair_available_at=stamp,
        opportunities=audits,
        post_hoc=True,
        independent_city_verified=False,
    )
    return final


if __name__ == "__main__":
    run(build)
