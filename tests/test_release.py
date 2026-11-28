"""The release metadata is coherent: info.json's version has a release_notes section, and it is the newest."""
from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def test_info_version_has_release_notes_and_is_the_newest():
    version = json.loads((REPO / "info.json").read_text())["version"]
    notes = (REPO / "release_notes.md").read_text()
    sections = re.findall(r"^## (\d+\.\d+\.\d+)\s*$", notes, re.M)
    assert sections, "release_notes.md has no version sections"
    assert sections[0] == version
    key = lambda v: tuple(int(p) for p in v.split("."))  # noqa: E731
    assert version == max(sections, key=key)


def test_no_dashes_that_break_latin1_loading():
    """FortiSOAR loads connector sources as latin-1: en and em dashes are not allowed in tracked files."""
    banned = (chr(0x2013), chr(0x2014))
    for rel in ("operations.py", "constant.py", "microsoft_api_auth.py", "info.json", "connector.py"):
        text = (REPO / rel).read_text(encoding="utf-8")
        assert not any(ch in text for ch in banned), rel
