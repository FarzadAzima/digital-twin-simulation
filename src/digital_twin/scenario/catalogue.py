"""Scenario catalogue and builder (SIM-40).

Manages scenario presets and provides a builder/editor for creating and
reusing simulation scenarios safely. Supports copy/duplicate, validation,
and template-based scenario creation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import uuid


@dataclass
class ScenarioPreset:
    """A named scenario preset with metadata."""

    preset_id: str
    name: str
    description: str
    asset_type: str  # e.g. "wind-turbine", "dam-hydro", "wind-farm"
    template_id: str
    parameters: dict[str, Any]
    initial_conditions: dict[str, Any]
    disturbances: list[dict[str, Any]]
    faults: list[dict[str, Any]]
    created_at: str
    tags: list[str]
    is_approved: bool = False


@dataclass
class ScenarioValidationResult:
    """Result of scenario validation."""

    valid: bool
    errors: list[str]
    warnings: list[str]


class ScenarioCatalogue:
    """Catalogue of approved scenario presets.

    Provides storage, retrieval, and management of reusable scenario
    definitions. Presets can be approved for use or kept as drafts.
    """

    def __init__(self):
        self._presets: dict[str, ScenarioPreset] = {}
        self._by_name: dict[str, str] = {}  # name -> preset_id
        self._by_type: dict[str, list[str]] = {}  # asset_type -> [preset_id]

    def register_preset(self, preset: ScenarioPreset) -> None:
        """Register a scenario preset in the catalogue."""
        self._presets[preset.preset_id] = preset
        self._by_name[preset.name] = preset.preset_id
        self._by_type.setdefault(preset.asset_type, []).append(preset.preset_id)

    def get_preset(self, preset_id: str) -> ScenarioPreset | None:
        """Get a preset by ID."""
        return self._presets.get(preset_id)

    def get_preset_by_name(self, name: str) -> ScenarioPreset | None:
        """Get a preset by name."""
        preset_id = self._by_name.get(name)
        if preset_id is None:
            return None
        return self._presets.get(preset_id)

    def list_presets(
        self,
        asset_type: str | None = None,
        approved_only: bool = False,
    ) -> list[ScenarioPreset]:
        """List presets, optionally filtered by asset type and approval status."""
        presets = list(self._presets.values())
        if asset_type is not None:
            preset_ids = self._by_type.get(asset_type, [])
            presets = [p for p in presets if p.preset_id in preset_ids]
        if approved_only:
            presets = [p for p in presets if p.is_approved]
        return presets

    def approve_preset(self, preset_id: str) -> bool:
        """Approve a preset for use."""
        preset = self._presets.get(preset_id)
        if preset is None:
            return False
        preset.is_approved = True
        return True

    def delete_preset(self, preset_id: str) -> bool:
        """Delete a preset from the catalogue."""
        preset = self._presets.pop(preset_id, None)
        if preset is None:
            return False
        self._by_name.pop(preset.name, None)
        if preset.asset_type in self._by_type:
            self._by_type[preset.asset_type] = [
                pid for pid in self._by_type[preset.asset_type] if pid != preset_id
            ]
        return True


class ScenarioBuilder:
    """Builder for creating simulation scenarios from templates.

    Provides a guided workflow for creating scenarios with validation,
    defaults, and parameter overrides.
    """

    def __init__(self, template_registry, scenario_catalogue):
        self._template_registry = template_registry
        self._catalogue = scenario_catalogue

    def create_scenario(
        self,
        template_id: str,
        name: str | None = None,
        overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Build a scenario from a template with optional parameter overrides.

        Returns a scenario dict ready for validation and execution.
        """
        template = self._template_registry.get_template(template_id)
        if template is None:
            raise ValueError(f"Template {template_id} not found")

        scenario = {
            "scenario_id": f"scen_{uuid.uuid4().hex[:12]}",
            "name": name or f"{template.name}_scenario",
            "template_id": template_id,
            "template_version": template.version,
            "duration_s": 3600.0,
            "tick_duration_s": 1.0,
            "seed": 42,
            "fidelity_class": "L1",
            "parameters": dict(template.parameters_defaults or {}),
            "initial_conditions": {},
            "disturbances": [],
            "scheduled_events": [],
            "fault_schedule": [],
            "requested_signals": {},
            "requested_commands": [],
            "expected_outputs": {},
        }

        # Apply overrides
        if overrides:
            for key, value in overrides.items():
                if key in scenario:
                    scenario[key] = value
                elif key in scenario.get("parameters", {}):
                    scenario["parameters"][key] = value

        return scenario

    def validate_scenario(self, scenario: dict[str, Any]) -> ScenarioValidationResult:
        """Validate a scenario and return field-level errors."""
        errors: list[str] = []
        warnings: list[str] = []

        # Required fields
        if not scenario.get("scenario_id"):
            errors.append("scenario_id is required")
        if not scenario.get("template_id"):
            errors.append("template_id is required")
        if scenario.get("duration_s", 0) <= 0:
            errors.append("duration_s must be > 0")
        if scenario.get("tick_duration_s", 0) <= 0:
            errors.append("tick_duration_s must be > 0")

        # Validate template exists
        template_id = scenario.get("template_id")
        if template_id:
            template = self._template_registry.get_template(template_id)
            if template is None:
                errors.append(f"Template {template_id} not found")

        # Validate parameters against template
        template_params = {}
        if template_id:
            template = self._template_registry.get_template(template_id)
            if template:
                template_params = template.parameters_defaults or {}
        scenario_params = scenario.get("parameters", {})
        for key, value in scenario_params.items():
            if key in template_params:
                tp = template_params[key]
                # Simple range validation if defined
                if isinstance(tp, dict) and "range" in tp:
                    r = tp["range"]
                    if isinstance(r, dict) and "min" in r and "max" in r:
                        if value < r["min"] or value > r["max"]:
                            errors.append(
                                f"Parameter {key} value {value} outside range "
                                f"[{r['min']}, {r['max']}]"
                            )

        # Validate durations
        duration = scenario.get("duration_s", 0)
        tick_duration = scenario.get("tick_duration_s", 0)
        if duration > 0 and tick_duration > 0:
            num_ticks = duration / tick_duration
            if num_ticks > 1_000_000:
                warnings.append(
                    f"Scenario has {num_ticks:.0f} ticks, which may be slow "
                    f"to simulate"
                )

        return ScenarioValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
        )

    def duplicate_scenario(
        self,
        scenario: dict[str, Any],
        new_name: str | None = None,
    ) -> dict[str, Any]:
        """Duplicate a scenario with optional new name."""
        import copy
        new_scenario = copy.deepcopy(scenario)
        new_scenario["scenario_id"] = f"scen_{uuid.uuid4().hex[:12]}"
        new_scenario["name"] = new_name or f"{scenario.get('name', 'scenario')} (copy)"
        return new_scenario

    def save_preset(
        self,
        scenario: dict[str, Any],
        name: str,
        description: str,
        asset_type: str,
        tags: list[str] | None = None,
    ) -> ScenarioPreset:
        """Save a scenario as a preset in the catalogue."""
        preset = ScenarioPreset(
            preset_id=f"preset_{uuid.uuid4().hex[:12]}",
            name=name,
            description=description,
            asset_type=asset_type,
            template_id=scenario.get("template_id", ""),
            parameters=scenario.get("parameters", {}),
            initial_conditions=scenario.get("initial_conditions", {}),
            disturbances=scenario.get("disturbances", []),
            faults=scenario.get("fault_schedule", []),
            created_at=self._now(),
            tags=tags or [],
            is_approved=False,
        )
        self._catalogue.register_preset(preset)
        return preset

    def _now(self) -> str:
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()


__all__ = [
    "ScenarioPreset",
    "ScenarioValidationResult",
    "ScenarioCatalogue",
    "ScenarioBuilder",
]
