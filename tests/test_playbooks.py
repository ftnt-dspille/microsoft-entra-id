"""The sample playbook: every connector step has a valid mock, and playbooks.json matches its YAML."""
from __future__ import annotations

import json
from pathlib import Path

import yaml
from fsr_playbooks.connectors.contract import check_mock_results, load_operation_models

REPO = Path(__file__).resolve().parents[1]
CONNECTOR = "microsoft-entra-id-v2"
#: The one step type that runs on another connector: the close-out comment on the alert.
SECURITY_CONNECTOR = "microsoft-graph-api-security-v2"
SECURITY_OP = "add_alert_comment"


def _doc():
    return yaml.safe_load((REPO / "playbooks" / "playbooks.yaml").read_text())


def _hand_written_playbooks():
    """Drop the generated per-operation samples ("<Label>: <Operation>"): live-only, no mock_result."""
    label = json.loads((REPO / "info.json").read_text())["label"]
    return [pb for pb in _doc()["playbooks"] if not pb["name"].startswith(label + ": ")]


def _connector_steps():
    for pb in _hand_written_playbooks():
        for step in pb["steps"]:
            if step.get("type") == "connector":
                yield pb["name"], step


def test_every_connector_step_names_a_registered_operation_with_a_mock():
    specs = load_operation_models(REPO)
    steps = list(_connector_steps())
    assert steps, "the playbook has no connector steps"
    for _name, step in steps:
        assert "mock_result" in step, step["name"] + " has no mock_result"
        if step["connector"] == CONNECTOR:
            assert step["operation"] in specs, step["operation"]
        else:
            assert step["connector"] == SECURITY_CONNECTOR and step["operation"] == SECURITY_OP, step["name"]


def test_connector_step_mocks_validate_against_their_output_models():
    specs = {CONNECTOR: load_operation_models(REPO)}
    own = [{"name": pb["name"], "steps": [s for s in pb["steps"] if s.get("connector") == CONNECTOR]}
           for pb in _hand_written_playbooks()]
    violations, checked = check_mock_results({"playbooks": own}, specs)
    assert violations == []
    assert checked >= 4


def test_playbooks_json_is_the_compiled_yaml():
    built = json.loads((REPO / "playbooks" / "playbooks.json").read_text())
    text = json.dumps(built)
    for _name, step in _connector_steps():
        assert step["operation"] in text
    info = json.loads((REPO / "info.json").read_text())
    assert "Sample - Microsoft Entra ID v2 - {0}".format(info["version"]) in text
