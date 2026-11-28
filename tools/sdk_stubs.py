"""Load the connector package offline, without the FortiSOAR SDK.

The connector imports ``connectors.core.connector`` and ``connectors.core.utils``
from the FortiSOAR runtime. This module installs minimal stand-ins for those
modules and registers the repo root as an importable package, so the real
operation code runs in tests and in the live capture driver.
"""
from __future__ import annotations

import importlib
import logging
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PKG = "microsoft_entra_id_src"


class ConnectorError(Exception):
    pass


def _stub(name: str, **attrs) -> types.ModuleType:
    if name in sys.modules:
        return sys.modules[name]
    mod = types.ModuleType(name)
    mod.__dict__.update(attrs)
    sys.modules[name] = mod
    return mod


def install() -> types.ModuleType:
    """Install the SDK stubs and return the connector package (by path)."""
    if PKG in sys.modules:
        return sys.modules[PKG]
    _stub("connectors")
    _stub("connectors.core")
    _stub("connectors.core.connector", ConnectorError=ConnectorError,
          get_logger=lambda name: logging.getLogger(name),
          Connector=type("Connector", (), {}))
    _stub("connectors.core.utils", update_connnector_config=lambda *a, **k: None)
    pkg = types.ModuleType(PKG)
    pkg.__path__ = [str(REPO)]
    sys.modules[PKG] = pkg
    return pkg


def module(name: str):
    install()
    return importlib.import_module("{0}.{1}".format(PKG, name))
