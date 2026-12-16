"""Read-only, source-local inventory; raw archives never become model labels."""

import json
import os
import stat
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.contracts import HOLDOUT_CITIES, TRAIN_CITIES, parse_date
from src.analysis.six_month.current_input import _snapshot_row
from src.analysis.six_month.dataset import build_examples
from src.analysis.six_month.inputs import archive_candidate
from src.analysis.six_month.source_records import item_identity, processed_final


def _item_final(parent: Path) -> Path | None:
    if os.name == "nt" and parent.is_junction():
        raise ValueError("item directory is linked or redirected")
    path = parent / "final.json"
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(mode):
        raise ValueError("source final escapes root")
    return path if stat.S_ISREG(mode) else None


def final_paths(root: Path) -> tuple[list[Path], dict]:
    """Index worker-root / numeric-item / final.json without a recursive walk."""
    if not root.is_dir() or root.is_symlink() or root.resolve() != root.absolute():
        raise ValueError("root must be an existing non-linked absolute directory")
    paths, skipped, parents = [], [], []
    with os.scandir(root) as entries:
        for entry in entries:
            if entry.is_symlink():
                raise ValueError("source contains a linked entry")
            if not entry.is_dir(follow_symlinks=False):
                continue
            if not entry.name.isdecimal():
                skipped.append(entry.name)
                continue
            parents.append(Path(entry.path))
    # Bound both I/O concurrency and queued work; do not recurse into item assets.
    with ThreadPoolExecutor(max_workers=4) as pool:
        for start in range(0, len(parents), 1024):
            paths.extend(
                path
                for path in pool.map(_item_final, parents[start : start + 1024])
                if path is not None
            )
    return sorted(paths), {
        "layout": "direct_numeric_item_final_only_no_recursive_walk",
        "numeric_item_directories": len(parents),
        "item_directories_without_final": len(parents) - len(paths),
        "uninspected_non_item_directories": sorted(skipped),
    }


def stable_json(path: Path) -> tuple[dict, str, int]:
    before = path.stat()
    content = path.read_bytes()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (
        after.st_size,
        after.st_mtime_ns,
        after.st_ino,
    ):
        raise ValueError("source changed during read")
    data = json.loads(content.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise TypeError("final must be a JSON object")
    return data, sha256(content).hexdigest(), len(content)


def _read_result(path: Path):
    try:
        return stable_json(path)
    except (OSError, ValueError, TypeError) as exc:
        return exc


def stable_results(paths: list[Path]):
    """Keep ordered accounting while bounding outstanding reads and memory."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        for start in range(0, len(paths), 1024):
            batch = paths[start : start + 1024]
            yield from zip(batch, pool.map(_read_result, batch))


def summarize_rows(rows) -> dict:
    cities = {}
    for city in TRAIN_CITIES + HOLDOUT_CITIES:
        selected = [r for r in rows if r.city == city]
        months = Counter(r.traded_at.strftime("%Y-%m") for r in selected)
        cities[city] = {
            "rows": len(selected),
            "raw_community_keys": len({r.group for r in selected}),
            "latest_trade_date": str(max(r.traded_at for r in selected))
            if selected
            else None,
            "rows_by_month": dict(sorted(months.items())),
        }
    return cities


def inventory(roots: list[Path], observed_day: date, progress=None) -> dict:
    resolved = [root.resolve() for root in roots]
    if len(set(resolved)) != len(roots) or any(
        a != b and (a.is_relative_to(b) or b.is_relative_to(a))
        for a in resolved
        for b in resolved
    ):
        raise ValueError("source roots must be distinct and non-overlapping")
    counts, rejected, keys, markers = Counter(), Counter(), Counter(), Counter()
    identifiers, payloads, normalized = Counter(), defaultdict(set), {}
    conflicts, raw_groups = set(), defaultdict(set)
    raw_cities, raw_months, sold_months = Counter(), Counter(), Counter()
    manifests, root_reports, errors = [], [], []
    for index, root in enumerate(roots):
        if progress:
            progress({"root_index": index, "phase": "indexing"})
        paths, layout = final_paths(root)
        if progress:
            progress(
                {"root_index": index, "phase": "reading", "final_files": len(paths)}
            )
        root_counts = Counter(final_files=len(paths))
        for path, result in stable_results(paths):
            counts["final_files"] += 1
            if progress and counts["final_files"] % 10000 == 0:
                progress(
                    {
                        "root_index": index,
                        "phase": "reading",
                        "total_files_read": counts["final_files"],
                    }
                )
            relative = path.relative_to(root).as_posix()
            try:
                if isinstance(result, Exception):
                    raise result
                raw, digest, size = result
                manifests.append(
                    {
                        "root_index": index,
                        "relative_path": relative,
                        "sha256": digest,
                        "bytes": size,
                    }
                )
                keys.update(raw.keys())
                if not processed_final(raw):
                    counts["incomplete_final_files"] += 1
                    root_counts["incomplete_final_files"] += 1
                    continue
                if (
                    not path.parent.name.isdecimal()
                    or path.parent.name != item_identity(raw)
                ):
                    raise ValueError("worker directory and item identity disagree")
                counts["completed_rows"] += 1
                root_counts["completed_rows"] += 1
                for key in (
                    "available_at",
                    "property_id",
                    "community_mapping",
                    "license",
                ):
                    if raw.get(key) not in (None, ""):
                        markers[key] += 1
                if raw.get("kind") == "resale":
                    markers["explicit_kind_resale"] += 1
                candidate = archive_candidate(raw, relative)
                city, rid = candidate["city"], candidate["record_id"]
                raw_cities[city or "<missing>"] += 1
                identifiers[rid] += 1
                payloads[rid].add(
                    sha256(
                        json.dumps(raw, sort_keys=True, ensure_ascii=False).encode(
                            "utf-8"
                        )
                    ).hexdigest()
                )
                if candidate["community"]:
                    raw_groups[city].add(
                        (candidate["district"], candidate["community"])
                    )
                try:
                    traded = parse_date(candidate["traded_at"])
                    if traded <= observed_day:
                        raw_months[traded.strftime("%Y-%m")] += 1
                        if candidate["sold"]:
                            sold_months[traded.strftime("%Y-%m")] += 1
                    else:
                        counts["future_trade_date_rows"] += 1
                except (TypeError, ValueError):
                    counts["invalid_trade_date_rows"] += 1
                if city not in TRAIN_CITIES + HOLDOUT_CITIES:
                    rejected["outside_frozen_eight_cities"] += 1
                    continue
                counts["frozen_city_completed_rows"] += 1
                try:
                    row = _snapshot_row(candidate, raw, observed_day)
                except (TypeError, ValueError, OverflowError) as exc:
                    rejected["preview_gate:" + str(exc)] += 1
                    continue
                counts["preview_eligible_rows_before_dedup"] += 1
                if rid in normalized and normalized[rid] != row:
                    conflicts.add(rid)
                normalized[rid] = row
            except (OSError, ValueError, TypeError) as exc:
                errors.append(
                    {
                        "root_index": index,
                        "relative_path": relative,
                        "error_type": type(exc).__name__,
                        "message": str(exc),
                    }
                )
        if (paths, layout) != final_paths(root):
            errors.append({"root_index": index, "message": "file membership changed"})
        if layout["uninspected_non_item_directories"]:
            errors.append(
                {
                    "root_index": index,
                    "message": "non-item directories not inspected; inventory scope incomplete",
                }
            )
        root_reports.append({"root": str(root), **layout, **dict(root_counts)})
        if progress:
            progress({"root_index": index, "phase": "finished", **dict(root_counts)})
    usable = [row for rid, row in normalized.items() if rid not in conflicts]
    examples = build_examples(usable, [observed_day], input_mode="crow_only")
    manifest_hash = sha256(
        json.dumps(manifests, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return {
        "schema_version": "crow-data-readiness-audit-v1",
        "status": "incomplete_inventory"
        if errors
        else "inventory_complete_not_model_ready",
        "observed_date": str(observed_day),
        "roots": root_reports,
        "counts": dict(counts),
        "rejected_rows": dict(rejected),
        "completed_rows_by_city": dict(sorted(raw_cities.items())),
        "raw_community_keys_by_city": {
            c: len(v) for c, v in sorted(raw_groups.items())
        },
        "observed_trade_rows_by_month": dict(sorted(raw_months.items())),
        "sold_proxy_rows_by_month": dict(sorted(sold_months.items())),
        "latest_observed_trade_month": max(raw_months, default=None),
        "latest_sold_proxy_trade_month": max(sold_months, default=None),
        "source_local_duplicates": {
            "completed_item_ids": len(identifiers),
            "repeated_item_ids": sum(n > 1 for n in identifiers.values()),
            "extra_item_occurrences": sum(n - 1 for n in identifiers.values()),
            "identical_payload_extra_occurrences": sum(
                identifiers[rid] - len(versions) for rid, versions in payloads.items()
            ),
            "item_ids_with_differing_payloads": sum(
                len(v) > 1 for v in payloads.values()
            ),
            "preview_conflicting_item_ids": len(conflicts),
            "preview_extra_occurrences": counts["preview_eligible_rows_before_dedup"]
            - len(normalized),
            "physical_asset_deduplication": "not_verified",
        },
        "preview_unique_rows": len(usable),
        "preview_by_city": summarize_rows(usable),
        "current_feature_candidate_count": len(examples),
        "current_feature_candidates_by_city": dict(
            Counter(e.group[0] for e in examples)
        ),
        "observed_top_level_keys": dict(sorted(keys.items())),
        "provenance_markers_present_not_verified": dict(markers),
        "strict_gate": {
            "admitted_auction_rows": 0,
            "admitted_ordinary_resale_rows": 0,
            "training_examples": 0,
            "scored_holdout_examples": 0,
            "reason": "raw worker finals are not reviewed curated inputs; no promotion attempted",
        },
        "backtest": {"status": "not_run_insufficient_verified_inputs", "metrics": None},
        "limitations": [
            "sold=true is only the existing archive proxy, not verified paid settlement",
            "raw community/locality keys are not reviewed community entities",
            "source-local item duplicate counts do not merge sources or physical assets",
            "current preview observes availability now, never backdates history",
            "per-file stable reads are not a cross-file atomic snapshot",
            "only direct numeric-item/final.json under the supplied roots was opened",
            "absence of admitted labels does not prove no labels exist outside this scope",
        ],
        "manifest_sha256": manifest_hash,
        "input_files": manifests,
        "errors": errors,
    }
