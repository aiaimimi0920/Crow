"""Historical annual spreads, retaining separate early and common panels."""

from datetime import datetime
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import ROOT

from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_era import EXTRA, PEERS
from .city_resale_yearspread import ARMS, changes, combine, comparison, replay
from .city_resale_yearspread_source import DIGEST, SOURCE, annual
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes, pressure
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathcert import summary
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bearproof-20261215-v1.json"
PARENT_SHA = "d4393f6840e3b03fd459ff13db67da6b30f73cf5a74d0445baa7ec63a17eaab7"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_YEARSPREAD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "ed283be0d1bfc90a39c9adc9afcc8328be5e52a41a103992abbe026624fd221a"
SOURCE_SCRIPT = "scripts/analysis/city_resale_yearspread_source.py"
STAMP = "2026-12-15T12:34:28.2938024+08:00"


def early_scores(tape, members):
    rows = [w["cities"][k] for w in tape for k in members]
    return {
        "n": len(rows),
        "scores": {a: scores(rows, a) for a in "J" + ARMS},
        "added": {a: paired([c for c in rows if changes(c, a)], a, "J") for a in ARMS},
        **comparison(tape, members),
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    days = tuple(w["origin"] for w in seq)
    monthly = {
        a: np.array(
            [[(hit(c, a), error(c, a)) for c in w["cities"].values()] for w in seq]
        ).sum(axis=1)
        for a in "NLJP"
    }
    deltas = {"P-" + b: monthly["P"] - monthly[b] for b in "NLJ"}
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "pressure": {"P-" + b: pressure(seq, "P", b) for b in "NLJ"},
        "intervals": intervals(days, deltas, len(seq) * len(members)),
        **comparison(seq, members),
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][k] != prior[tag]["scores"][k] for k in "NLJ"):
            raise ValueError("different anchors")
    return z


def build():
    doc, proxy, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SOURCE: DIGEST})
    for f in (SOURCE_SCRIPT, "scripts/analysis/city_path_history.py"):
        doc["code_sha256"][f] = sha256((ROOT / f).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    table = combine(annual(_verified(ROOT / SOURCE, DIGEST)), books, cal)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape, early = replay(
            g,
            proxy["primary"][stage]["windows"],
            cal,
            table,
            {"initial": 2, "revision": 1}[stage],
        )
        if (
            max(w["issued_on"] for w in tape) >= STAMP[:10]
            or datetime.fromisoformat(STAMP) > datetime.now().astimezone()
        ):
            raise ValueError("review new source clock")
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "early": {
                k: {
                    "first": early_scores(early[:9], ms),
                    "bridge": early_scores(early[9:], ms),
                }
                for k, ms in (
                    ("extra", EXTRA),
                    ("peers", PEERS),
                    ("primary", g["groups"]["primary"]),
                )
            },
            "early_windows": early,
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_yearspread"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, yearspread_available_at=STAMP)
    return final


if __name__ == "__main__":
    run(build)
