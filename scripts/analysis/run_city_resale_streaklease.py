"""Score the two additions against A and the existing double-alert extension."""

from . import city_resale_streaklease as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streaktrace import STREAK
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-streaktrace-20261216-v1.json"
PARENT_SHA = "eb82becf729683f75a09242c04dd669336ed23f58913e868e414372758098591"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STREAKLEASE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "c711199a5ff7cb605d1ed0d66dbe2332fdfad13a2fdad8bd42eda2d7d79635cb"
EXIT = "city-resale-alarmexit-20261216-v1.json"
WAVE = "city-resale-loadwave-20261215-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    base, streak, wave = [read(doc, name) for name in (EXIT, STREAK, WAVE)]
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(
            g,
            cal,
            stage,
            base[stage]["rows"],
            streak[stage]["rows"],
            wave[stage]["windows"],
        )
        z = results[stage] = score(g, tape, cal)
        for k, r in z["signal"].items():
            seq = tape if k == "primary" else tape[19:]
            r["controls"] = model.controls(seq, g["groups"][k])
            gains = model.additions(seq, z["audit"][k]["ledger"])
            r["added"] = gains
            for tag in ("all", "recent"):
                if (
                    z["results"][k][tag]["scores"]["B"]
                    != base[stage]["results"][k][tag]["scores"]["P"]
                ):
                    raise ValueError("changed alarmexit")
            for a, q in gains.items():
                scores = z["results"][k]["all"]["scores"]
                if scores[a]["hits"] - scores["B"]["hits"] != q["net"]:
                    raise ValueError("double counted extension")
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_streaklease"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first={k: model.first(results, k) for k in ("primary", "other48", "market16")},
    )
    return out


if __name__ == "__main__":
    run(build)
