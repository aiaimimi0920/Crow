"""Evaluate the size signal and separately time-stamped release update."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month import contracts
from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import (
    city_breadth,
    city_breadth_metrics,
    city_breadth_source,
    city_decay_stability,
    city_direction,
    city_direction_metrics,
    city_market,
    city_reversal_metrics,
    city_rolling,
)
from .city_breadth import breadth_panel, forecasts, majority, update_panel
from .city_breadth_metrics import selection, summarize
from .city_breadth_source import BANDS, PREVIOUS, PREVIOUS_SHA, PROTOCOL, PROTOCOL_SHA
from .city_direction import records
from .city_rolling import Bulletin, Clock
from .run_city_regime import _verified

SIZES = OUTPUT_ROOT / "nbs-size-201912-202610-v1.json"
SIZES_SHA = "0ee2e2528b4533f3782b3f79c59019884d7e77a2a6878991477439de34a4f6a8"
AS_OF = date(2026, 12, 12)


def analyze(
    whole: list[Bulletin], bands: dict[str, list[Bulletin]], prior: dict, clock: Clock
) -> dict:
    days = [date.fromisoformat(w["origin"]) for w in prior["day_12"]["windows"]]
    ws = update_panel(whole, days, AS_OF, clock, prior)
    period = "2020-07"
    late = [w for w in ws if w["origin"][:7] >= period]
    subset = [d for d in days if str(d)[:7] >= period]
    size_ws = {k: update_panel(bands[k], subset, AS_OF, clock) for k in BANDS}
    if any(len(part) != len(late) for part in size_ws.values()):
        raise ValueError("unmatched size windows")
    breadth = {k: breadth_panel(late, size_ws, k) for k in ("initial", "month_end")}
    revision = {
        "all": summarize(ws),
        "reviewed": summarize([w for w in ws if w["origin"][:7] >= "2013-08"]),
        "size_period": summarize(late),
    }
    sizes = {k: summarize(z, intervals=False) for k, z in size_ws.items()}
    effect = {k: summarize(z) for k, z in breadth.items()}
    return {
        "scheduled_months": len(days),
        "scheduled_size_months": len(subset),
        "revision": revision,
        "size_revision": sizes,
        "breadth": effect,
        "windows": ws,
        "size_windows": size_ws,
        "breadth_windows": breadth,
    }


def forward(whole: list[Bulletin], bands: dict[str, list[Bulletin]]) -> dict:
    def current(rows: list[Bulletin]) -> dict:
        f = forecasts(rows, AS_OF, AS_OF, "retrieval")
        if not f or f["revision"] is not None or f["month_end"] is not None:
            raise ValueError("expected open month with initial call only")
        return f

    main = current(whole)
    parts = {k: current(bands[k]) for k in BANDS}
    if any(p["last_observation"] != main["last_observation"] for p in parts.values()):
        raise ValueError("mismatched current inputs")
    values = {
        city: majority(x, [p["initial"][city] for p in parts.values()])
        for city, x in main["initial"].items()
    }
    return {
        **main,
        "clock": "retrieval",
        "accuracy": None,
        "sizes": parts,
        "breadth": values,
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    size = json.loads(_verified(SIZES, SIZES_SHA))
    if (
        size["previous_sha256"] != PREVIOUS_SHA
        or size["protocol_sha256"] != PROTOCOL_SHA
    ):
        raise ValueError("unexpected source lineage")
    for s, ref in zip(size["sources"], prior["sources"][-83:], strict=True):
        if any(
            s[k] != ref[k]
            for k in (
                "observation_month",
                "source_url",
                "published_at",
                "snapshot_sha256",
            )
        ):
            raise ValueError("size and aggregate releases differ")
    whole = records(prior["sources"], AS_OF)
    bands = {
        k: records(
            [{**s, "city_indices": s["bands"][k]} for s in size["sources"]], AS_OF
        )
        for k in BANDS
    }
    proxy = analyze(whole, bands, prior["publication_proxy"], "publication_proxy")
    strict = analyze(whole, bands, prior["retrieval"], "retrieval")
    programs = (
        __file__,
        city_breadth.__file__,
        city_breadth_source.__file__,
        city_breadth_metrics.__file__,
        city_decay_stability.__file__,
        city_direction.__file__,
        city_direction_metrics.__file__,
        city_reversal_metrics.__file__,
        city_market.__file__,
        city_rolling.__file__,
        contracts.__file__,
    )
    return {
        "kind": "city_six_month_breadth_revision_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "previous_sha256": PREVIOUS_SHA,
        "sizes_sha256": SIZES_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": {
            Path(p).resolve().relative_to(ROOT).as_posix(): sha256(
                Path(p).read_bytes()
            ).hexdigest()
            for p in programs
        },
        "draws": city_decay_stability.DRAWS,
        "seed": city_decay_stability.SEED,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "limitations": [
            "An update is a new, later forecast for the same target, never a day-12 prediction.",
            "Area targets share markets with the aggregate. They are not independent validation.",
            "Publication proxy is retrospective and not an archival vintage.",
        ],
        "publication_proxy": proxy,
        "retrieval": strict,
        "exploratory_decision": selection(
            proxy["revision"], proxy["breadth"], proxy["size_revision"]
        ),
        "forward": forward(whole, bands),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    result = build()
    data = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(data)
    print(target, sha256(data.encode()).hexdigest())
    print(result["exploratory_decision"])
    for kind in ("revision", "size_revision", "breadth"):
        for key, g in result["publication_proxy"][kind].items():
            o = g["overall"]
            print(
                kind,
                key,
                o["n"],
                o["initial"]["hits"],
                o["candidate"]["hits"],
                o["mae_delta_pp"],
            )


if __name__ == "__main__":
    main()
