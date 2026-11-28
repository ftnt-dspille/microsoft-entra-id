"""Typed models for the microsoft-entra-id-v2 connector.

``OPERATION_MODELS`` is the contract the fsr-playbooks framework loads
(``fsr_playbooks.connectors.contract.load_operation_models``): each registered
operation maps to its ``(input, output)`` pair.
"""
from .microsoft_entra_id import OPERATION_MODELS

__all__ = ["OPERATION_MODELS"]
