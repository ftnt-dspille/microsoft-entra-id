"""Offline test fixtures: SDK stubs, the fake identity platform and Graph, and the connector."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tools import sdk_stubs  # noqa: E402

import fake_graph  # noqa: E402

ConnectorError = sdk_stubs.ConnectorError
GOOD = fake_graph.GOOD_SECRET


@pytest.fixture
def fake(monkeypatch):
    """Route every HTTP call of the connector into the in-process fake."""
    import requests

    auth = sdk_stubs.module("microsoft_api_auth")
    monkeypatch.setattr(auth, "request", lambda method, url, **kw: fake_graph.STATE.token_request(method, url, **kw))
    monkeypatch.setattr(requests.Session, "request",
                        lambda self, method, url, **kw: fake_graph.STATE.request(method, url, **kw))
    fake_graph.STATE.reset()
    yield fake_graph.STATE
    fake_graph.STATE.reset()


@pytest.fixture
def config():
    return {"auth_type": "Without a User - Application Permission",
            "resource": "https://graph.microsoft.com",
            "tenant_id": fake_graph.TENANT,
            "client_id": "00000000-0000-0000-0000-0000000000aa",
            "client_secret": GOOD, "verify_ssl": True, "config_id": "cfg-test"}


@pytest.fixture
def connector_info():
    return {"connector_name": "microsoft-entra-id-v2", "connector_version": "1.0.0",
            "config_id": "cfg-test"}


@pytest.fixture
def ops():
    return sdk_stubs.module("operations")


@pytest.fixture
def no_sleep(monkeypatch):
    slept: list[float] = []
    ops_mod = sdk_stubs.module("operations")
    monkeypatch.setattr(ops_mod, "sleep", lambda s: slept.append(s))
    return slept


def load_info() -> dict:
    return json.loads((REPO / "info.json").read_text())
