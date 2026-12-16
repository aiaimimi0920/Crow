"""Attach a new price column to frozen flat opportunities without adding dates."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_flatbase import replay, study
from .city_resale_flatbase_source import CSV, decode
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-flatfill-20261215-v1.json"
PARENT_SHA = "c31596892d1f87f95f3c9a57c55d7bf1988083c9a557f81f2b9094e5f37f816d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLATBASE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "3d0b22f6c1bf09508eac2bc5671655bdd8f03bd18629ca1851bcd75d63781de2"
SOURCE_SHA = "38d4b4c9596e4882f6c8a031303bdf80d9f260b0450341a6369ada05aae358da"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    monthly, _ = sources(doc, books)
    base = decode(_verified(CSV, SOURCE_SHA))
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, CSV.relative_to(ROOT).as_posix(): SOURCE_SHA}
    )
    module = "scripts/analysis/city_resale_flatbase_source.py"
    doc["code_sha256"][module] = sha256((ROOT / module).read_bytes()).hexdigest()
    for m, row in books[0].items():
        if row["base"] is not None:
            values = {k: v[2] for k, v in row["ticks"].items()}
            base[str(m)[:7]] = (row["base"], row["public_by_day"], values)
    results: dict[str, dict] = {}
    for s, panel in doc["publication_proxy"].items():
        g = results[s] = {"checks": {}, "results": {}}
        for key, old in panel["results"].items():
            z = study(replay(old["ledger"], monthly, base))
            g["results"][key] = z
            p, r = z["fills"]["P"], z["fills"]["R"]
            prev = old["all"]["fills"]["P"]
            if any(r[v] != prev[v] for v in ("gained", "lost", "n", "without_one")):
                raise ValueError("changed prior decisions")
            if key in ("joint", "primary", "early31", "early13"):
                g["checks"][key] = (
                    p["gained"] > p["wrong"]
                    and p["error_sum_pp"] <= 0
                    and p["without_one"] > 0
                )
    if len(results) != 2 or any(len(g["results"]) != 7 for g in results.values()):
        raise ValueError("missing flat panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flatbase"
    )
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        expanded_coverage_only=True,
    )
    return out


if __name__ == "__main__":
    run(build)
