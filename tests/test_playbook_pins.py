"""The compiled playbooks pin every connector step: no box configuration UUID, the own version from info.json,
and a version for every other connector (the one installed on the box the collection was built for)."""
from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
INFO = json.loads((REPO / "info.json").read_text())
DATA = json.loads((REPO / "playbooks" / "playbooks.json").read_text())


def _connector_steps():
    for coll in DATA.get("data", []):
        for wf in coll.get("workflows", []):
            for step in wf.get("steps", []):
                args = step.get("arguments")
                if isinstance(args, dict) and args.get("connector"):
                    yield step["name"], args


def test_connector_steps_carry_no_box_configuration_uuid():
    bad = [name for name, args in _connector_steps() if UUID.match(str(args.get("config") or ""))]
    assert not bad, "steps with a box configuration UUID: " + ", ".join(bad)


def test_own_connector_steps_are_pinned_to_info_json():
    own = [(n, a.get("version")) for n, a in _connector_steps() if a["connector"] == INFO["name"]]
    assert own, "the playbooks call no step of this connector"
    wrong = [n for n, v in own if v != INFO["version"]]
    assert not wrong, "steps not pinned to %s: %s" % (INFO["version"], ", ".join(wrong))


def test_cross_connector_steps_have_a_pinned_version():
    cross = [(n, a) for n, a in _connector_steps() if a["connector"] != INFO["name"]]
    assert cross, "expected the cross-connector steps (graph-api-security) to be present"
    unpinned = [n for n, a in cross if not a.get("version")]
    assert not unpinned, "cross-connector steps without a version: " + ", ".join(unpinned)
