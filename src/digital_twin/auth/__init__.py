"""Authentication and authorisation layer for the digital twin.

Provides server-side role-based view projection (SIM-47): an allowlist
projection per signal class × role × run in which unauthorised fields are
absent (not hidden/disabled), with entitlements rechecked on every command
/fault / export.
"""

from __future__ import annotations

from .projection import (
    DEFAULT_FIELD_ALLOWLIST,
    DEFAULT_ROLE_CLASSES,
    EXPORT_ROLES,
    FAULT_ROLES,
    GROUND_TRUTH_CLASSES,
    COMMAND_ROLES,
    ProjectionEngine,
    ProjectionPolicy,
    Role,
    SignalClass,
)

__all__ = [
    "Role",
    "SignalClass",
    "GROUND_TRUTH_CLASSES",
    "COMMAND_ROLES",
    "FAULT_ROLES",
    "EXPORT_ROLES",
    "DEFAULT_ROLE_CLASSES",
    "DEFAULT_FIELD_ALLOWLIST",
    "ProjectionPolicy",
    "ProjectionEngine",
]
