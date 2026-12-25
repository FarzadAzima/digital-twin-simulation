"""Template and simulated-asset registry (SIM-31).

Manages reusable twin templates and the simulated asset instances created from
them. Provides template versioning, instantiation, and instance lifecycle.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import uuid


@dataclass
class TwinTemplate:
    """A versioned template for creating simulated asset instances."""

    template_id: str
    name: str
    version: str
    asset_type: str  # e.g. "wind-turbine", "dam-hydro", "wind-farm", "dam-cascade"
    signals: dict[str, Any]  # signal_id -> signal definition
    commands: dict[str, Any]  # command_id -> command definition
    parameters: dict[str, Any]  # parameter_id -> parameter definition
    parameters_defaults: dict[str, Any]
    metadata: dict[str, Any]
    created_at: str
    source_manifest_hash: str | None = None  # hash of source simulator manifest
    deprecated: bool = False


@dataclass
class SimulatedAsset:
    """An instantiated simulated asset from a template."""

    instance_id: str
    template_id: str
    template_version: str
    name: str
    status: str  # CREATED, CONFIGURED, READY, RUNNING, PAUSED, COMPLETED, FAILED, ABORTED
    parameters: dict[str, Any]  # instance-specific parameter overrides
    created_at: str
    metadata: dict[str, Any]


class TemplateRegistry:
    """Registry for versioned twin templates."""

    def __init__(self):
        self._templates: dict[str, TwinTemplate] = {}  # template_id -> template
        self._by_name_version: dict[str, dict[str, TwinTemplate]] = {}  # name -> version -> template
        self._latest: dict[str, str] = {}  # name -> latest version

    def register_template(self, template: TwinTemplate) -> None:
        """Register a new template version."""
        self._templates[template.template_id] = template
        if template.name not in self._by_name_version:
            self._by_name_version[template.name] = {}
        self._by_name_version[template.name][template.version] = template
        # Update latest if this version is higher (simple semver comparison)
        if template.name not in self._latest or self._is_newer(template.version, self._latest[template.name]):
            self._latest[template.name] = template.version

    def get_template(self, template_id: str) -> TwinTemplate | None:
        """Get a template by ID."""
        return self._templates.get(template_id)

    def get_template_by_name_version(self, name: str, version: str) -> TwinTemplate | None:
        """Get a template by name and version."""
        versions = self._by_name_version.get(name, {})
        return versions.get(version)

    def get_latest_template(self, name: str) -> TwinTemplate | None:
        """Get the latest version of a template by name."""
        version = self._latest.get(name)
        if version is None:
            return None
        return self.get_template_by_name_version(name, version)

    def list_templates(self, name: str | None = None) -> list[TwinTemplate]:
        """List all templates, optionally filtered by name."""
        if name is None:
            return list(self._templates.values())
        versions = self._by_name_version.get(name, {})
        return list(versions.values())

    def deprecate_template(self, template_id: str) -> bool:
        """Deprecate a template version."""
        template = self._templates.get(template_id)
        if template is None:
            return False
        template.deprecated = True
        return True

    @staticmethod
    def _is_newer(v1: str, v2: str) -> bool:
        """Simple semantic version comparison."""
        def parse(v: str) -> tuple[int, ...]:
            return tuple(int(x) for x in v.split(".") if x.isdigit())
        return parse(v1) > parse(v2)


class SimulatedAssetRegistry:
    """Registry for simulated asset instances."""

    def __init__(self, template_registry: TemplateRegistry):
        self._template_registry = template_registry
        self._assets: dict[str, SimulatedAsset] = {}  # instance_id -> asset
        self._by_template: dict[str, list[str]] = {}  # template_id -> [instance_id]

    def create_asset(
        self,
        template_id: str,
        name: str | None = None,
        parameters: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> SimulatedAsset:
        """Create a new simulated asset instance from a template."""
        template = self._template_registry.get_template(template_id)
        if template is None:
            raise ValueError(f"Template {template_id} not found")

        instance_id = f"inst_{uuid.uuid4().hex[:12]}"
        if name is None:
            name = f"{template.name}_{instance_id[:8]}"

        # Merge template defaults with instance-specific parameters
        merged_params = dict(template.parameters_defaults or {})
        if parameters:
            merged_params.update(parameters)

        asset = SimulatedAsset(
            instance_id=instance_id,
            template_id=template_id,
            template_version=template.version,
            name=name,
            status="CREATED",
            parameters=merged_params,
            created_at=self._now(),
            metadata=metadata or {},
        )

        self._assets[instance_id] = asset
        if template_id not in self._by_template:
            self._by_template[template_id] = []
        self._by_template[template_id].append(instance_id)

        return asset

    def get_asset(self, instance_id: str) -> SimulatedAsset | None:
        """Get a simulated asset instance by ID."""
        return self._assets.get(instance_id)

    def list_assets(self, template_id: str | None = None) -> list[SimulatedAsset]:
        """List all assets, optionally filtered by template ID."""
        if template_id is None:
            return list(self._assets.values())
        instance_ids = self._by_template.get(template_id, [])
        return [self._assets[iid] for iid in instance_ids if iid in self._assets]

    def update_asset_status(self, instance_id: str, status: str) -> bool:
        """Update the status of a simulated asset."""
        asset = self._assets.get(instance_id)
        if asset is None:
            return False
        asset.status = status
        return True

    def update_asset_parameters(self, instance_id: str, parameters: dict[str, Any]) -> bool:
        """Update parameters of a simulated asset."""
        asset = self._assets.get(instance_id)
        if asset is None:
            return False
        asset.parameters.update(parameters)
        return True

    def delete_asset(self, instance_id: str) -> bool:
        """Delete a simulated asset instance."""
        asset = self._assets.get(instance_id)
        if asset is None:
            return False
        # Remove from template index
        instance_ids = self._by_template.get(asset.template_id, [])
        if instance_id in instance_ids:
            instance_ids.remove(instance_id)
        del self._assets[instance_id]
        return True

    def _now(self) -> str:
        """Get current timestamp."""
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()


__all__ = [
    "TwinTemplate",
    "SimulatedAsset",
    "TemplateRegistry",
    "SimulatedAssetRegistry",
]
