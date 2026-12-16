"""Audit isolated moves and the hindsight capacity of both monotone families."""

from .city_fold_harness import run
from .city_resale_lonewave import audit, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-lockwave-20261215-v1.json"
PARENT_SHA = "5c3c15c7c5addd9d0e7aa6a45b9c66ff04f0186258b858317b94fe441ccc454d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LONEWAVE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "8360e19b258c485f93afc9639c8c3ba7317a7b6ec6e43a533149dcbc5f8ff194"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "checks": {},
            "results": {},
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = report(seq, members, prior)
            out["results"][k] = z
            info = out["audit"][k] = {}
            for name, part in (("all", seq), ("recent", seq[-70:])):
                block = info[name] = audit(part, members)
                if z[name]["scores"]["D"] != prior[name]["scores"]["P"]:
                    raise ValueError("wrong control")
                for a in "PABCD":
                    sub = "all" if a == "C" else "record"
                    bound = block["limits"]["old"][sub]["both"][int(a != "D")]
                    if z[name]["pairs"][a + "-J"]["net"] > bound:
                        raise ValueError("invalid decision bound")
            if k in REQUIRED:
                ok = passes(z, "P")
                if k in ("joint", "market16"):
                    s = z["all"]["scores"]
                    ok = ok and s["P"]["hits"] > s["D"]["hits"]
                out["checks"][k] = ok
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_lonewave"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
