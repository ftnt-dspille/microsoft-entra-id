"""Rebuild playbooks/playbooks.json from playbooks/playbooks.yaml, pinned to the installed connectors.

Every step of this connector is pinned to info.json's version. A step of another connector takes the version
installed on the box it is built for, and every connector step carries the box default configuration (``""``).
A configuration UUID belongs to one box, so a compiled playbook that carries one breaks on any other box.

usage: python tools/build_playbooks.py INSTANCE
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from pyfsr.connector_live import pin_own_connector, strip_box_config_ids
from pyfsr.instances import InstanceRegistry

REPO = Path(__file__).resolve().parents[1]


def cross_connector_steps(data):
    for coll in data.get("data", []):
        for wf in coll.get("workflows", []):
            for step in wf.get("steps", []):
                args = step.get("arguments")
                if isinstance(args, dict) and args.get("connector"):
                    yield args


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    instance = argv[0]
    info = json.loads((REPO / "info.json").read_text())
    own, own_version = info["name"], info["version"]
    scratch = REPO / "scratch"
    scratch.mkdir(exist_ok=True)
    compiled = scratch / "playbooks-compiled.json"
    subprocess.run(["fsrpb", "compile", "--instance", instance, str(REPO / "playbooks" / "playbooks.yaml"),
                    "-o", str(compiled)], check=True)
    data = json.loads(compiled.read_text())
    pin_own_connector(data, own, own_version)

    client = InstanceRegistry.load().client(instance)
    installed: dict[str, str] = {}
    for args in cross_connector_steps(data):
        name = args["connector"]
        if name == own:
            continue
        if name not in installed:
            version = client.connectors.resolve_version(name)
            if not version:
                print(f"{name} is not installed on {instance}; cannot pin its steps")
                return 1
            installed[name] = version
        args["version"] = installed[name]
    strip_box_config_ids(data)
    for args in cross_connector_steps(data):
        args["config"] = args.get("config") or ""
    out = REPO / "playbooks" / "playbooks.json"
    out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("pinned:", {own: own_version, **installed})
    print("wrote", out.relative_to(REPO))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
