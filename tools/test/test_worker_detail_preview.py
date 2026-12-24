import importlib.util
import os
from pathlib import Path

import pytest

from src.storage.worker_detail_preview import fetch_worker_preview


def test_fallback_only_for_missing_known_worker_html(tmp_path, monkeypatch):
    config = tmp_path / "client.json"
    config.write_text("invalid", encoding="utf-8")
    monkeypatch.setenv("CROW_DETAIL_PREVIEW_CONFIG", str(config))
    path = "/data/output/nodes/pc2/detail_worker_3/example/detail.html"
    for changed in (
        {"exists": True},
        {"error": "local failure"},
        {"path": path.replace("example", "..")},
        {"path": path.replace("detail.html", "description.json")},
        {"path": path.replace("pc2", "pc1")},
    ):
        row = {"path": path, **changed}
        assert fetch_worker_preview(row, max_chars=5) is row
    result = fetch_worker_preview({"path": path, "exists": False}, max_chars=5)
    assert not result["exists"] and "JSONDecodeError" in result["error"]


@pytest.fixture
def preview():
    source = Path(__file__).resolve().parents[2] / "ops/pc2-linux/detail_preview.py"
    spec = importlib.util.spec_from_file_location("pc2_detail_preview", source)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_preview_rejects_invalid_components_before_open(tmp_path, preview):
    for worker, item, limit in (
        ("..", "sample", 1),
        ("detail_worker_4", "sample", 1),
        ("detail_worker", "..", 1),
        ("detail_worker", "a/b", 1),
        ("detail_worker", "/tmp", 1),
        ("detail_worker", "a" * 129, 1),
        ("detail_worker", "sample", -1),
        ("detail_worker", "sample", 1_000_001),
    ):
        with pytest.raises(ValueError):
            preview.read_html(tmp_path, worker, item, limit)
    assert preview.ROUTE.fullmatch("/detail/detail_worker_3/a-1_B/1000000")


@pytest.mark.skipif(
    os.name != "posix", reason="PC2 pins files with Linux openat/O_NOFOLLOW"
)
def test_bounded_utf8_preview_with_no_symlink_traversal(tmp_path, preview):
    mod = preview
    worker = tmp_path / "detail_worker"
    item = worker / "sample"
    item.mkdir(parents=True)
    html = item / "detail.html"
    html.write_text("地区😀", encoding="utf-8")
    assert mod.read_html(tmp_path, worker.name, item.name, 2) == ("地区".encode(), True)
    assert mod.read_html(tmp_path, worker.name, item.name, 3) == (
        "地区😀".encode(),
        False,
    )
    (worker / "alias").symlink_to(item, target_is_directory=True)
    with pytest.raises(OSError):
        mod.read_html(tmp_path, worker.name, "alias", 10)
    other = worker / "other"
    other.mkdir()
    (other / html.name).symlink_to(html)
    with pytest.raises(OSError):
        mod.read_html(tmp_path, worker.name, other.name, 10)
    assert mod.ROUTE.fullmatch("/detail/detail_worker/../1") is None
