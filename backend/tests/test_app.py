import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from infraglance import config, demo
from infraglance.main import create_app
from infraglance.store import Store


def wait_for_snapshot(client: TestClient) -> dict:
    """The first collection runs in the background, so the snapshot appears shortly after start."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get("/api/snapshot")
        if response.status_code == 200:
            return response.json()
        time.sleep(0.05)
    raise AssertionError(f"no snapshot after 5 s (last status {response.status_code})")


def test_demo_mode_serves_sample_snapshot(tmp_path):
    with TestClient(create_app(config.Config(demo=True, data_dir=tmp_path))) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/api/meta").json()["demo"] is True
        body = wait_for_snapshot(client)
    assert body["demo"] is True
    assert len(body["resources"]) == len(demo._RESOURCES)


def test_snapshot_is_503_before_first_collection(tmp_path):
    app = create_app(config.Config(demo=True, data_dir=tmp_path))
    client = TestClient(app)  # not entered as a context manager, so the collector never starts
    assert client.get("/api/snapshot").status_code == 503


def test_demo_connections_point_at_real_resources():
    snap = demo.snapshot(datetime.now(UTC), "service")
    ids = {r.id for r in snap.resources}
    assert len(ids) == len(snap.resources), "duplicate resource id"
    for c in snap.connections:
        assert c.source in ids and c.target in ids


def test_store_round_trips_and_replaces(tmp_path):
    store = Store(tmp_path)
    assert store.latest() is None
    first = demo.snapshot(datetime(2026, 1, 1, tzinfo=UTC), "service")
    second = demo.snapshot(datetime(2026, 1, 2, tzinfo=UTC), "team")
    store.save(first)
    store.save(second)
    assert store.latest() == second


def test_config_without_file_is_demo(monkeypatch, tmp_path):
    monkeypatch.delenv("INFRAGLANCE_CONFIG", raising=False)
    monkeypatch.delenv("INFRAGLANCE_CONFIG_YAML", raising=False)
    monkeypatch.setattr(config, "DEFAULT_PATH", tmp_path / "missing.yaml")
    assert config.load().demo is True


def test_config_is_read_from_the_default_path(monkeypatch, tmp_path):
    monkeypatch.delenv("INFRAGLANCE_CONFIG", raising=False)
    monkeypatch.delenv("INFRAGLANCE_CONFIG_YAML", raising=False)
    path = tmp_path / "config.yaml"
    path.write_text("accounts:\n  - name: prod\n    regions: [us-east-1]\n")
    monkeypatch.setattr(config, "DEFAULT_PATH", path)
    assert config.load().accounts[0].name == "prod"


def test_config_can_be_given_as_text(monkeypatch):
    monkeypatch.delenv("INFRAGLANCE_CONFIG", raising=False)
    monkeypatch.setenv("INFRAGLANCE_CONFIG_YAML", "accounts:\n  - name: dev\n    regions: [us-east-1]\n")
    assert config.load().accounts[0].name == "dev"

    monkeypatch.setenv("INFRAGLANCE_CONFIG_YAML", "demo: false\n")
    with pytest.raises(ValueError, match="INFRAGLANCE_CONFIG_YAML: no accounts configured"):
        config.load()


def test_config_file_is_read_and_validated(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("group_by_tag: team\naccounts:\n  - name: dev\n    regions: [us-east-1]\n")
    cfg = config.load(path)
    assert (cfg.demo, cfg.group_by_tag, cfg.accounts[0].role_arn) == (False, "team", None)

    path.write_text("demo: false\n")
    with pytest.raises(ValueError, match="no accounts configured"):
        config.load(path)

    path.write_text("acounts: []\n")  # a misspelt key is refused, not silently ignored
    with pytest.raises(ValueError):
        config.load(path)
