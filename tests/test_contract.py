"""Contract checks: info.json, the typed models, the mocks and the code agree.

These fail when an operation lacks an input model, an output model, a mock
fixture or a test, which is the v2 bar for this connector.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

from fsr_playbooks.connectors.contract import check_mock_results, load_operation_models

from mocks import MOCK_FIXTURES, load_mock
from tools import sdk_stubs

REPO = Path(__file__).resolve().parents[1]
CONNECTOR = "microsoft-entra-id-v2"


def _info_ops() -> set[str]:
    return {o["operation"] for o in json.loads((REPO / "info.json").read_text())["operations"]}


def test_info_json_is_generated_from_the_models():
    import subprocess
    import sys
    result = subprocess.run([sys.executable, str(REPO / "scripts" / "gen_info.py"), "--check"],
                            cwd=REPO, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_every_operation_has_input_output_mock_and_a_test():
    from typed import OPERATION_MODELS
    ops_module = sdk_stubs.module("operations")
    test_text = "\n".join(p.read_text() for p in (REPO / "tests").glob("test_*.py"))
    assert _info_ops() == set(OPERATION_MODELS) == set(ops_module.operations) == set(MOCK_FIXTURES)
    for op, pair in OPERATION_MODELS.items():
        assert isinstance(pair, tuple) and len(pair) == 2, op + " needs an (input, output) pair"
        inp, out = pair
        assert inp is not None and out is not None, op
        assert '"{0}"'.format(op) in test_text or "'{0}'".format(op) in test_text or op in test_text, \
            op + " has no test"


def test_fsrpb_contract_loads_inputs_and_outputs():
    specs = load_operation_models(REPO)
    assert set(specs) == _info_ops()
    for op, spec in specs.items():
        assert spec.input is not None, op
        assert spec.output is not None, op


def test_every_mock_validates_through_its_output_model():
    specs = {CONNECTOR: load_operation_models(REPO)}
    doc = {"playbooks": [{"name": "contract", "steps": [
        {"type": "connector", "name": op, "connector": CONNECTOR, "operation": op,
         "mock_result": {"operation": op, "data": load_mock(op)}}
        for op in MOCK_FIXTURES]}]}
    violations, checked = check_mock_results(doc, specs)
    assert violations == []
    assert checked == len(MOCK_FIXTURES) == 29


def test_client_boundary_calls_exist():
    """Every graph_request call in operations.py resolves to a defined function."""
    tree = ast.parse((REPO / "operations.py").read_text())
    defined = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "graph_request" in defined
    for name in called & {"graph_request", "_collect_pages", "_parse", "_clean", "_list_get", "_graph_error",
                          "_and", "_quote", "_ip_ranges", "_change_ip_ranges"}:
        assert name in defined, name


def test_no_beta_or_retired_surface_is_used():
    text = (REPO / "constant.py").read_text() + (REPO / "operations.py").read_text()
    assert "/beta/" not in text
    assert "/security/alerts\"" not in text  # legacy alerts (v1) is retired
    assert "advancedhunting" not in text.lower()
