"""Freeze a non-predictive opportunity audit separate from the forecast chain."""

from .city_fold_harness import run
from .city_resale_misscover import evaluate
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-mortstock-20261215-v1.json"
PARENT_SHA = "019739521f8561c47f434d5bfb3f293357a36f9423b5da230939fa8f21c14072"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MISSCOVER_PROTOCOL_20261215.md"
PROTOCOL_SHA = "6fa4544d08fe5e556c4fe1f6ad2fb1e5978031c049e48e3f6e385ecfefca4f3c"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if doc["actual_usable"] or any(
        v["windows"] for g in doc["retrieval"].values() for v in g.values()
    ):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        bounds = {}
        for key, z in g["results"].items():
            seq = g["windows"] if key == "primary" else g["windows"][19:]
            bounds[key] = {
                tag: evaluate(rows, g["groups"][key], z[tag])
                for tag, rows in (("all", seq), ("recent", seq[-70:]))
            }
        results[s] = {"bounds": bounds, "checks": {"prospective_method": False}}
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_misscover"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        hindsight_only=True,
        weak_can_clear_two_months=all(
            g["bounds"]["joint"]["all"]["weak"]["after_two"] > 0
            for g in results.values()
        ),
    )
    return final


if __name__ == "__main__":
    run(build)
