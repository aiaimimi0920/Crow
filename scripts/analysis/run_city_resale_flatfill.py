"""Keep expanded direction coverage separate from frozen same-coverage studies."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_era as era
from . import run_city_resale_era as original
from .city_direction import direction
from .city_fold_harness import run
from .city_resale_flatfill import passes, replay, summary
from .run_city_regime import _verified
from .run_city_resale_lowecho import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-shockproof-20261215-v2.json"
PARENT_SHA = "1c78162a048b1fc3d28cf80c4a735a1cb9ea02ad43634efedd4d4714e6a10235"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLATFILL_PROTOCOL_20261215.md"
PROTOCOL_SHA = "657770285837e87a78bc8a37fda327c9d88a163d90a06f0eec7732f10b0065f0"
ERA = "city-resale-era-20261214-v1.json"


def sources(doc, books):
    saved = json.loads(_verified(OUTPUT_ROOT / ERA, doc["inputs"][ERA]))
    key = "scripts/analysis/run_city_resale_era.py"
    digest = saved["code_sha256"][key]
    _verified(ROOT / key, digest)
    doc["code_sha256"][key] = digest
    if saved["inputs"][original.EARLY] != original.EARLY_SHA:
        raise ValueError("different early panel")
    cal, extra = original.inputs(doc, books)
    for book in books:
        for m, r in book.items():
            at, data = cal[m]
            if str(at) != r["public_by_day"]:
                raise ValueError("different publication days")
            for k, values in r["ticks"].items():
                if data.setdefault(k, values[0]) != values[0]:
                    raise ValueError("different prices")
    return cal, extra


def early(rows, prior, cal, lag):
    seq = []
    for w, check in zip(rows[:19], prior, strict=True):
        local = era.local(cal, w, lag)
        truth = era.labels(cal, w)
        original.verify(check, w, truth, local)
        cells = {
            k: {
                "forecast_pct": {"L": local[k]},
                "observed_pct": truth[k],
                "observed_sign": direction(truth[k]),
            }
            for k in (*era.EXTRA, *era.PEERS)
        }
        seq.append({**w, "cities": cells})
    return replay(seq, cal, lag)


def study(seq, historical=False):
    z = {
        "all": summary(seq),
        "ledger": [c for w in seq for c in w.values() if c["evidence"] is not None],
    }
    if historical:
        z.update(early=summary(seq[:9]), bridge=summary(seq[9:]))
    else:
        z.update(recent=summary(seq[-70:]))
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, extra = sources(doc, books)
    results: dict[str, dict] = {}
    for s, key, rows, _ in baselines(doc, proxy, markets, books):
        lag = {"initial": 2, "revision": 1}[s]
        g = results.setdefault(s, {"results": {}, "checks": {}})
        z = study(replay(rows, cal, lag))
        for tag in ("all", "recent"):
            prior = doc["publication_proxy"][s]["results"][key][tag]
            if z[tag]["scores"]["L"] != prior["scores"]["L"]:
                raise ValueError("different original score")
        g["results"][key] = z
        if key != "market52":
            g["checks"][key] = passes(z["all"], False)
        if key == "primary":
            full = early(rows, extra[s]["windows"], cal, lag)
            for name, cities in (("early31", era.EXTRA), ("early13", era.PEERS)):
                batch = [{k: w[k] for k in cities} for w in full]
                trial = study(batch, True)
                g["results"][name] = trial
                g["checks"][name] = passes(trial["all"], True)
    if len(results) != 2 or any(len(g["results"]) != 7 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flatfill"
    )
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        expanded_coverage_only=True,
    )
    return out


if __name__ == "__main__":
    run(build)
