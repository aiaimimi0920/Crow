"""Replay the same update decision in two eras, without splicing their scores."""

import json
from datetime import date

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from . import city_early_cross_source as source
from . import city_resale_era as era
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-window-20261214-v1.json"
PARENT_SHA = "6ffccd25b4125b5df9e9df7dfabe8cc3da2322aaacfef93502ab95b8b8e8bd9b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ERA_PROTOCOL_20261214.md"
PROTOCOL_SHA = "a5eaeece07e776492e3fcf72e0071cff93083b97665d7921236e492c7af166f0"
EARLY = "city-early-cross-20261213-v1.json"
EARLY_SHA = "54306decc693735f316aee53c9322d9cf7a236801549a5244dcb6cf005203df9"


def inputs(doc, books):
    prior = json.loads(_verified(OUTPUT_ROOT / EARLY, EARLY_SHA))
    doc["inputs"][EARLY] = EARLY_SHA
    if doc["inputs"][source.FROZEN.name] != source.FROZEN_SHA:
        raise ValueError("different primary series")
    key = "scripts/analysis/city_early_cross_source.py"
    digest = prior["code_sha256"][key]
    _verified(ROOT / key, digest)
    doc["code_sha256"][key] = digest
    for f, h in (
        (source.CSV, prior["early_csv_sha256"]),
        (source.PROTOCOL, source.PROTOCOL_SHA),
    ):
        doc["sources"][f.relative_to(ROOT).as_posix()] = h
    early = source.decode(_verified(source.CSV, prior["early_csv_sha256"]))
    primary = {
        date.fromisoformat(r["observation_month"] + "-01"): (
            date.fromisoformat(r["public_by_day"]),
            r["city_indices"],
        )
        for r in source.manifest()
    }
    return era.calendar(early, primary, books), prior["extra"]


def verify(w, clock, truth, local=None):
    if any(
        w[k] != clock[k]
        for k in ("origin", "issued_on", "reference_month", "label_ready")
    ):
        raise ValueError("different clocks")
    for k, c in w["cities"].items():
        if k not in truth:
            continue
        if abs(truth[k] - c["observed_pct"]) > 1e-10:
            raise ValueError("different target")
        if local is not None and abs(local[k] - c["forecast_pct"]["N"]) > 1e-10:
            raise ValueError("different early local call")


def replay(proxy, cal, extra):
    groups = {
        k: name
        for name, g in proxy.items()
        for k in g["initial"]["windows"][-1]["cities"]
    }
    local_rows, model_rows = [], []
    for i in range(175):
        t = str(add_months(date(2011, 10, 12), i))
        clock = proxy["primary"]["revision"]["windows"][i]
        if clock["origin"] != t:
            raise ValueError("missing origin")
        local, model = [], []
        for stage, lag in (("initial", 2), ("revision", 1)):
            w = proxy["primary"][stage]["windows"][i]
            if w["origin"] != t:
                raise ValueError("different forecast origin")
            local.append(era.local(cal, w, lag))
        local_calls = era.decide(*local, groups, era.ALL)
        truth = era.labels(cal, clock)
        for j, stage in enumerate(("initial", "revision")):
            w = proxy["primary"][stage]["windows"][i]
            if i < 19:
                verify(w, w, truth, local[j])
                verify(extra[stage]["windows"][i], w, truth, local[j])
            else:
                values = {k: local[j][k] for k in era.PEERS}
                for g in proxy.values():
                    panel = g[stage]["windows"][i - 175]
                    verify(panel, w, truth)
                    values.update(
                        {
                            k: c["forecast_pct"]["N"]
                            for k, c in panel["cities"].items()
                            if k in era.MAIN
                        }
                    )
                model.append(values)
        local_rows.append(era.attach(t, local_calls, truth))
        model_rows.append(
            era.attach(t, era.decide(*model, groups, era.MAIN), truth) if model else {}
        )
    return era.report(local_rows, model_rows)


def build():
    doc, proxy, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    cal, extra = inputs(doc, books)
    results = {"revision": replay(proxy, cal, extra)}
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_era")


if __name__ == "__main__":
    run(build)
