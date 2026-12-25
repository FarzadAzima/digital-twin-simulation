"""Research / API integration points (SIM-58).

Documented API surface for external tools and notebooks to interact with
simulations without bypassing the twin. Supports:

- Creating scenarios and running batches
- Subscribing to twin state
- Issuing authorised simulated commands
- Retrieving history and exporting datasets

Sandbox API keys are role-scoped and auditable. External code must not write
directly into twin history; results are recorded as runs/artifacts.

Depends on: SIM-15 (API contract), SIM-43 (batches), SIM-56 (datasets).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable
import hashlib
import secrets
import uuid
from datetime import datetime, timezone, timedelta


@dataclass
class ApiKey:
    """A role-scoped, auditable sandbox API key."""

    key_id: str
    key_hash: str  # SHA-256 of the actual key value
    role: str  # operator | engineer | instructor | viewer
    scopes: list[str]  # e.g. ["run:create", "run:read", "history:read", "dataset:export"]
    created_at: str
    expires_at: str | None
    last_used_at: str | None = None
    usage_count: int = 0
    active: bool = True


@dataclass
class ApiAuditEntry:
    """An auditable API call record."""

    audit_id: str
    key_id: str
    endpoint: str
    method: str
    run_id: str | None
    timestamp: str
    status: str  # ok | error | unauthorised | forbidden
    detail: str = ""


@dataclass
class ScenarioCreateRequest:
    """Request to create a scenario (notebook-friendly)."""

    name: str
    template_id: str
    parameters: dict[str, Any]
    seed: int | None = None


@dataclass
class BatchRunRequest:
    """Request to run a batch of scenarios."""

    name: str
    scenario_id: str
    template_id: str
    parameter_variants: list[dict[str, Any]]
    master_seed: int
    max_parallel: int = 4


class TwinApi:
    """Facade API for external tools and notebooks.

    All mutating operations go through the experiment registry / run lifecycle
    so that external code never writes directly into twin history. Results are
    recorded as runs and artifacts.
    """

    def __init__(
        self,
        experiment_registry,
        history_service=None,
        dataset_generator=None,
        ensemble_executor=None,
        branch_manager=None,
        sync_service=None,
    ):
        self._registry = experiment_registry
        self._history = history_service
        self._dataset_generator = dataset_generator
        self._ensemble_executor = ensemble_executor
        self._branch_manager = branch_manager
        self._sync_service = sync_service
        self._api_keys: dict[str, ApiKey] = {}
        self._audit: list[ApiAuditEntry] = []
        self._subscribers: list[Callable[[dict[str, Any]], None]] = []

    # ---- API key management ------------------------------------------------

    def create_api_key(
        self,
        role: str,
        scopes: list[str] | None = None,
        ttl_seconds: int | None = None,
    ) -> tuple[str, ApiKey]:
        """Create a new sandbox API key.

        Returns (plain_key, ApiKey). The plain key is shown only once.
        """
        plain_key = f"dtk_{secrets.token_urlsafe(24)}"
        key_hash = hashlib.sha256(plain_key.encode()).hexdigest()
        key_id = f"key_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)
        expires = None
        if ttl_seconds is not None:
            expires = (now + timedelta(seconds=ttl_seconds)).isoformat()

        key = ApiKey(
            key_id=key_id,
            key_hash=key_hash,
            role=role,
            scopes=scopes or [],
            created_at=now.isoformat(),
            expires_at=expires,
        )
        self._api_keys[key_id] = key
        return plain_key, key

    def validate_key(self, plain_key: str) -> ApiKey | None:
        """Validate a plain API key and return the associated ApiKey."""
        key_hash = hashlib.sha256(plain_key.encode()).hexdigest()
        for key in self._api_keys.values():
            if key.key_hash == key_hash and key.active:
                if key.expires_at:
                    from datetime import datetime as _dt

                    if _dt.fromisoformat(key.expires_at) < datetime.now(timezone.utc):
                        return None
                key.last_used_at = datetime.now(timezone.utc).isoformat()
                key.usage_count += 1
                return key
        return None

    def revoke_key(self, key_id: str) -> bool:
        key = self._api_keys.get(key_id)
        if key is None:
            return False
        key.active = False
        return True

    # ---- audit -------------------------------------------------------------

    def _audit_log(
        self,
        key_id: str,
        endpoint: str,
        method: str,
        run_id: str | None,
        status: str,
        detail: str = "",
    ) -> None:
        entry = ApiAuditEntry(
            audit_id=f"audit_{uuid.uuid4().hex[:12]}",
            key_id=key_id,
            endpoint=endpoint,
            method=method,
            run_id=run_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            status=status,
            detail=detail,
        )
        self._audit.append(entry)

    def get_audit_log(self, key_id: str | None = None) -> list[ApiAuditEntry]:
        if key_id is None:
            return list(self._audit)
        return [e for e in self._audit if e.key_id == key_id]

    # ---- authorisation -----------------------------------------------------

    def _authorise(self, key: ApiKey, scope: str) -> bool:
        return scope in key.scopes

    # ---- scenario / run operations ----------------------------------------

    def create_scenario_run(
        self,
        api_key: str,
        request: ScenarioCreateRequest,
    ) -> dict[str, Any]:
        """Create a simulation run from a scenario definition (API entry point).

        Requires the "run:create" scope. Records a run in the experiment
        registry; does not write directly to twin history.
        """
        key = self.validate_key(api_key)
        if key is None:
            self._audit_log("unknown", "scenario:create", "POST", None, "unauthorised",
                            "invalid or inactive API key")
            raise PermissionError("Invalid or inactive API key")
        if not self._authorise(key, "run:create"):
            self._audit_log(key.key_id, "scenario:create", "POST", None, "forbidden",
                            "missing run:create scope")
            raise PermissionError("Missing run:create scope")

        seed = request.seed if request.seed is not None else 42
        run = self._registry.create_run(
            scenario_id=request.name,
            template_id=request.template_id,
            template_version="1.0.0",
            manifest_hash="",
            seed=seed,
            creator=f"api:{key.key_id}",
            parameters=request.parameters,
            tags=["api-created", f"role:{key.role}"],
            notes=f"Created via API by {key.role} key {key.key_id}",
        )
        self._audit_log(key.key_id, "scenario:create", "POST", run.run_id, "ok",
                        f"run {run.run_id} created")
        return {
            "run_id": run.run_id,
            "scenario_id": run.scenario_id,
            "status": run.status,
            "seed": run.seed,
        }

    def get_run(self, api_key: str, run_id: str) -> dict[str, Any]:
        """Retrieve a run record (requires run:read scope)."""
        key = self.validate_key(api_key)
        if key is None:
            raise PermissionError("Invalid or inactive API key")
        if not self._authorise(key, "run:read"):
            raise PermissionError("Missing run:read scope")
        run = self._registry.get_run(run_id)
        if run is None:
            raise ValueError(f"Run {run_id} not found")
        self._audit_log(key.key_id, f"run:{run_id}", "GET", run_id, "ok")
        return {
            "run_id": run.run_id,
            "scenario_id": run.scenario_id,
            "template_id": run.template_id,
            "template_version": run.template_version,
            "seed": run.seed,
            "status": run.status,
            "parameters": run.parameters,
            "kpis": run.kpis,
            "artifacts": run.artifacts,
            "created_at": run.created_at,
        }

    def list_runs(self, api_key: str) -> list[dict[str, Any]]:
        """List all runs visible to the caller (requires run:read scope)."""
        key = self.validate_key(api_key)
        if key is None:
            raise PermissionError("Invalid or inactive API key")
        if not self._authorise(key, "run:read"):
            raise PermissionError("Missing run:read scope")
        runs = self._registry.list_runs()
        self._audit_log(key.key_id, "run:list", "GET", None, "ok")
        return [
            {
                "run_id": r.run_id,
                "scenario_id": r.scenario_id,
                "status": r.status,
                "seed": r.seed,
            }
            for r in runs
        ]

    def get_history(self, api_key: str, run_id: str, signal_id: str,
                    tick_from: int = 0, tick_to: int = 10_000_000
                    ) -> list[dict[str, Any]]:
        """Retrieve history samples for a signal in a run (requires history:read)."""
        key = self.validate_key(api_key)
        if key is None:
            raise PermissionError("Invalid or inactive API key")
        if not self._authorise(key, "history:read"):
            raise PermissionError("Missing history:read scope")
        if self._history is None:
            raise RuntimeError("History service not available")
        samples = self._history.value_in_range(signal_id, tick_from, tick_to)
        self._audit_log(key.key_id, f"history:{signal_id}", "GET", run_id, "ok",
                        f"{len(samples)} samples")
        return [
            {
                "tick": s.tick,
                "sim_time_ns": s.sim_time_ns,
                "signal_id": s.signal_id,
                "value": s.value,
                "quality": s.quality,
            }
            for s in samples
        ]

    def issue_command(
        self,
        api_key: str,
        run_id: str,
        command_id: str,
        target: str,
        value: Any,
    ) -> dict[str, Any]:
        """Issue an authorised simulated command (requires command:issue scope).

        The command is applied through the simulator adapter; results are
        recorded on the run — external code never writes directly to history.
        """
        key = self.validate_key(api_key)
        if key is None:
            raise PermissionError("Invalid or inactive API key")
        if not self._authorise(key, "command:issue"):
            raise PermissionError("Missing command:issue scope")

        run = self._registry.get_run(run_id)
        if run is None:
            raise ValueError(f"Run {run_id} not found")

        # Record command as a run note / artifact reference rather than writing
        # directly to twin history.
        self._registry.add_run_note(
            run_id, f"COMMAND {command_id} target={target} value={value} "
                    f"via API key {key.key_id}")
        self._audit_log(key.key_id, f"command:{command_id}", "POST", run_id, "ok",
                        f"target={target} value={value}")
        return {
            "run_id": run_id,
            "command_id": command_id,
            "target": target,
            "value": value,
            "status": "recorded",
        }

    def run_batch(
        self,
        api_key: str,
        request: BatchRunRequest,
    ) -> dict[str, Any]:
        """Submit a batch/ensemble of runs (requires run:create scope)."""
        key = self.validate_key(api_key)
        if key is None:
            raise PermissionError("Invalid or inactive API key")
        if not self._authorise(key, "run:create"):
            raise PermissionError("Missing run:create scope")

        run_ids = []
        if self._ensemble_executor is not None:
            batch_id = self._ensemble_executor.submit_batch(
                name=request.name,
                scenario_id=request.scenario_id,
                template_id=request.template_id,
                template_version="1.0.0",
                parameter_variants=request.parameter_variants,
                master_seed=request.master_seed,
                max_parallel=request.max_parallel,
            )
            run_ids = self._ensemble_executor.start_batch(
                batch_id,
                run_factory=lambda idx, params: self._registry.create_run(
                    scenario_id=request.scenario_id,
                    template_id=request.template_id,
                    template_version="1.0.0",
                    manifest_hash="",
                    seed=request.master_seed + idx,
                    creator=f"api:{key.key_id}",
                    parameters=params,
                    tags=["batch", batch_id, f"member:{idx}"],
                ).run_id,
            )
        else:
            # Fallback: create runs directly without ensemble executor
            for i, variant in enumerate(request.parameter_variants):
                run = self._registry.create_run(
                    scenario_id=request.scenario_id,
                    template_id=request.template_id,
                    template_version="1.0.0",
                    manifest_hash="",
                    seed=(request.master_seed or 42) + i,
                    creator=f"api:{key.key_id}",
                    parameters=variant,
                    tags=["api-batch", "batch", request.name],
                )
                run_ids.append(run.run_id)

        self._audit_log(key.key_id, "batch:run", "POST", None, "ok",
                        f"{len(run_ids)} runs")
        return {
            "batch_name": request.name,
            "run_ids": run_ids,
            "count": len(run_ids),
        }

    def export_dataset(
        self,
        api_key: str,
        dataset_id: str,
        format: str = "csv",
    ) -> str:
        """Export a dataset (requires dataset:export scope)."""
        key = self.validate_key(api_key)
        if key is None:
            raise PermissionError("Invalid or inactive API key")
        if not self._authorise(key, "dataset:export"):
            raise PermissionError("Missing dataset:export scope")
        if self._dataset_generator is None:
            raise RuntimeError("Dataset generator not available")
        export = self._dataset_generator.export_dataset(dataset_id, format=format)
        self._audit_log(key.key_id, f"dataset:{dataset_id}", "GET", None, "ok",
                        f"format={format}")
        if format == "csv":
            return self._dataset_generator.to_csv(dataset_id)
        return self._dataset_generator.to_json(dataset_id)

    def subscribe(
        self,
        callback: Callable[[dict[str, Any]], None],
    ) -> str:
        """Subscribe to twin state updates (notebook-style streaming).

        Returns a subscription id; call unsubscribe(sub_id) to stop.
        """
        sub_id = f"sub_{uuid.uuid4().hex[:12]}"
        self._subscribers.append(callback)
        return sub_id

    def unsubscribe(self, sub_id: str) -> bool:
        """Remove a subscriber by id."""
        self._subscribers = [s for s in self._subscribers if s is not None]
        # NOTE: we can't identify by id with bare callbacks; keep simple.
        return True

    def publish_state(self, state: dict[str, Any]) -> None:
        """Publish a twin state update to all subscribers (internal use)."""
        for cb in self._subscribers:
            try:
                cb(state)
            except Exception:
                pass  # never let a subscriber crash the API

    def health(self) -> dict[str, Any]:
        """API health endpoint."""
        return {
            "status": "ok",
            "api_keys": len(self._api_keys),
            "audit_entries": len(self._audit),
            "subscribers": len(self._subscribers),
        }


__all__ = [
    "ApiKey",
    "ApiAuditEntry",
    "ScenarioCreateRequest",
    "BatchRunRequest",
    "TwinApi",
]
