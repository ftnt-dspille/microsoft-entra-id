"""The shipped fixtures are sanitised, and the error fixtures carry their provenance."""
from __future__ import annotations

import json
import re
from pathlib import Path

from mocks import ERROR_FIXTURES, MOCK_FIXTURES, load_error_fixture

REPO = Path(__file__).resolve().parents[1]
TRACKED = list((REPO / "mocks").rglob("*.json"))


def test_no_identity_or_host_leaks_into_mocks():
    upn = re.compile(r"[A-Za-z0-9._%+-]+@(?!contoso\.example)(?!odata\.)[A-Za-z0-9.-]+\.[a-z]{2,}")
    ipv4 = re.compile(r"\b(?!192\.0\.2\.)(?:\d{1,3}\.){3}\d{1,3}\b")
    for path in TRACKED:
        text = path.read_text()
        assert not upn.search(text), path.name + " holds a non-placeholder address"
        assert not ipv4.search(text), path.name + " holds a non-documentation IPv4"
        assert "onmicrosoft" not in text.lower(), path.name
        assert "fortisoar-lab" not in text, path.name
        assert "fsr-probe" not in text, path.name + " holds a probe object name"


def test_person_fields_are_placeholders():
    names = re.compile(r'"(displayName|userDisplayName|givenName|surname|jobTitle|department)": "(?!Sample value)')
    for path in (REPO / "mocks").rglob("*.json"):
        assert not names.search(path.read_text()), path.name + " holds a real person or lab name"


def test_timestamps_use_the_sample_day():
    stamp = re.compile(r"\d{4}-\d{2}-\d{2}T")
    for path in (REPO / "mocks" / "microsoft_entra_id").glob("*.json"):
        for found in stamp.findall(path.read_text()):
            assert found == "2026-01-15T", path.name


def test_success_fixtures_are_valid_json_objects_or_lists():
    for op, rel in MOCK_FIXTURES.items():
        value = json.loads((REPO / "mocks" / rel).read_text())
        assert isinstance(value, (dict, list)), op


def test_error_fixtures_cover_401_403_404_429_and_declare_provenance():
    statuses = {}
    for key in ERROR_FIXTURES:
        fixture = load_error_fixture(key)
        assert "_provenance" in fixture and "_status" in fixture, key
        statuses.setdefault(fixture["_status"], []).append(key)
    for status in (400, 401, 403, 404, 429):
        assert status in statuses, "no error fixture for HTTP {0}".format(status)
    live = [k for k in ERROR_FIXTURES if load_error_fixture(k)["_provenance"].startswith("live")]
    assert {"graph-403-forbidden", "graph-404-not-found", "graph-400-bad-filter"} <= set(live)
