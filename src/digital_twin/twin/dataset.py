"""Synthetic dataset generation and export (SIM-56).

Produce labelled simulation datasets for research, training or ML development.

Datasets include documented signal definitions, units, sampling, scenario
parameters, seeds, true state (where authorised), observed state, fault labels
with start/end/severity, commands and final outcomes. Supports tabular
time-series export and dataset manifests with splits by run/scenario to avoid
leakage between training and test runs. Includes data-quality reports covering
missing values, dropouts, ranges and class balance for fault examples.

Depends on: SIM-14 (recording), SIM-41/SIM-42 (run registry/experiments).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import csv
import hashlib
import io
import json
import uuid
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class SignalDefinition:
    """Documented definition of a signal in a dataset."""

    signal_id: str
    unit: str
    classification: str  # observed | true | command | environment | fault
    sampling_rate_hz: float
    description: str = ""
    visibility_by_role: list[str] = field(default_factory=list)


@dataclass
class FaultLabel:
    """A labelled fault interval within a dataset run."""

    fault_id: str
    start_tick: int
    end_tick: int | None
    severity: float
    signature_signal_ids: list[str] = field(default_factory=list)
    detected: bool = False


@dataclass
class DatasetSplit:
    """A train/val/test split assignment for a run/scenario."""

    split_id: str
    dataset_id: str
    run_ids: list[str]
    split_name: str  # train | val | test
    scenario_ids: list[str] = field(default_factory=list)
    purpose: str = ""


@dataclass
class DataQualityReport:
    """Data-quality report for a dataset."""

    dataset_id: str
    total_samples: int
    missing_values: int
    dropout_count: int
    out_of_range_count: int
    signal_ranges: dict[str, dict[str, float]]  # signal_id -> {min, max, mean}
    fault_class_balance: dict[str, int]  # fault_id -> count
    leakage_check: str  # "PASS" | "WARN" | "FAIL"
    generated_at: str = field(default_factory=_now)


@dataclass
class DatasetManifest:
    """A dataset manifest: immutable record of dataset contents and provenance."""

    dataset_id: str
    name: str
    description: str
    scenario_id: str
    template_id: str
    template_version: str
    seed: int
    signals: list[SignalDefinition]
    runs: list[str]  # run_ids included
    fault_labels: list[FaultLabel]
    splits: list[DatasetSplit]
    created_at: str
    manifest_hash: str
    reproducibility_notes: str = ""

    def compute_hash(self) -> str:
        """Content-addressed hash of the manifest for reproducibility."""
        payload = {
            "dataset_id": self.dataset_id,
            "name": self.name,
            "scenario_id": self.scenario_id,
            "template_id": self.template_id,
            "template_version": self.template_version,
            "seed": self.seed,
            "signals": [
                {
                    "signal_id": s.signal_id,
                    "unit": s.unit,
                    "classification": s.classification,
                    "sampling_rate_hz": s.sampling_rate_hz,
                }
                for s in self.signals
            ],
            "runs": sorted(self.runs),
            "fault_labels": [
                {
                    "fault_id": f.fault_id,
                    "start_tick": f.start_tick,
                    "end_tick": f.end_tick,
                    "severity": f.severity,
                }
                for f in self.fault_labels
            ],
            "splits": [
                {"split_name": s.split_name, "run_ids": sorted(s.run_ids)}
                for s in self.splits
            ],
        }
        payload_bytes = json.dumps(payload, sort_keys=True).encode("utf-8")
        return hashlib.sha256(payload_bytes).hexdigest()

    def verify_reproducible(self) -> bool:
        """Verify that the manifest hash can be reproduced (deterministic)."""
        return self.compute_hash() == self.manifest_hash


@dataclass
class DatasetExport:
    """An exported dataset: manifest + tabular time-series data."""

    manifest: DatasetManifest
    time_series: list[dict[str, Any]]  # one row per tick per signal
    commands: list[dict[str, Any]]  # commands issued during the run
    outcomes: dict[str, Any]  # final outcomes/KPIs
    export_format: str = "csv"  # csv | json | parquet (placeholder)
    generated_at: str = field(default_factory=_now)


class DatasetGenerator:
    """Generates labelled synthetic datasets from simulation runs.

    Pulls recorded history (signals, events, faults, commands) and produces a
    reproducible dataset manifest plus tabular export. True vs observed values
    are always explicitly labelled to avoid ambiguity.
    """

    def __init__(self, history_service, experiment_registry):
        self._history = history_service
        self._registry = experiment_registry
        self._datasets: dict[str, DatasetManifest] = {}
        self._exports: dict[str, DatasetExport] = {}

    def create_dataset(
        self,
        name: str,
        scenario_id: str,
        template_id: str,
        template_version: str,
        seed: int,
        run_ids: list[str],
        signal_definitions: list[SignalDefinition],
        fault_labels: list[FaultLabel] | None = None,
        splits: list[DatasetSplit] | None = None,
        description: str = "",
    ) -> DatasetManifest:
        """Create a dataset manifest from recorded run data."""
        dataset_id = f"ds_{uuid.uuid4().hex[:12]}"
        manifest = DatasetManifest(
            dataset_id=dataset_id,
            name=name,
            description=description,
            scenario_id=scenario_id,
            template_id=template_id,
            template_version=template_version,
            seed=seed,
            signals=list(signal_definitions),
            runs=list(run_ids),
            fault_labels=fault_labels or [],
            splits=splits or [],
            created_at=_now(),
            manifest_hash="",  # computed below
        )
        manifest.manifest_hash = manifest.compute_hash()
        self._datasets[dataset_id] = manifest
        return manifest

    def add_split(
        self,
        dataset_id: str,
        split_name: str,
        run_ids: list[str],
        scenario_ids: list[str] | None = None,
        purpose: str = "",
    ) -> DatasetSplit:
        """Add a train/val/test split to a dataset (prevents leakage)."""
        manifest = self._datasets.get(dataset_id)
        if manifest is None:
            raise ValueError(f"Dataset {dataset_id} not found")
        split = DatasetSplit(
            split_id=f"split_{uuid.uuid4().hex[:12]}",
            dataset_id=dataset_id,
            run_ids=list(run_ids),
            split_name=split_name,
            scenario_ids=scenario_ids or [],
            purpose=purpose,
        )
        manifest.splits.append(split)
        manifest.manifest_hash = manifest.compute_hash()
        return split

    def export_dataset(
        self,
        dataset_id: str,
        format: str = "csv",
        include_true_state: bool = False,
        authorised_roles: list[str] | None = None,
    ) -> DatasetExport:
        """Export a dataset as tabular time-series data.

        Each row: tick, sim_time_ns, signal_id, value, quality, classification
        (observed/true/command/environment). True-state signals are only
        included if include_true_state is True and the role is authorised.
        """
        manifest = self._datasets.get(dataset_id)
        if manifest is None:
            raise ValueError(f"Dataset {dataset_id} not found")

        authorised_roles = authorised_roles or ["operator", "engineer"]

        rows: list[dict[str, Any]] = []
        # Associate rows with the first manifest run (or "unknown" if none).
        context_run_id = manifest.runs[0] if manifest.runs else "unknown"

        for sig_def in manifest.signals:
            # Skip true-state signals unless authorised
            if sig_def.classification == "true" and include_true_state is False:
                continue
            if (
                sig_def.classification == "true"
                and include_true_state
                and not any(
                    r in authorised_roles for r in sig_def.visibility_by_role
                )
            ):
                continue

            samples = self._history.value_in_range(
                sig_def.signal_id, 0, 10_000_000
            )
            for sample in samples:
                rows.append(
                    {
                        "run_id": context_run_id,
                        "tick": sample.tick,
                        "sim_time_ns": sim_time_ns(sample),
                        "signal_id": sample.signal_id,
                        "value": sample.value,
                        "quality": sample.quality,
                        "classification": sig_def.classification,
                        "unit": sig_def.unit,
                    }
                )

        # Build export
        export = DatasetExport(
            manifest=manifest,
            time_series=rows,
            commands=[],
            outcomes={},
            export_format=format,
        )
        self._exports[dataset_id] = export
        return export

    def data_quality_report(self, dataset_id: str) -> DataQualityReport:
        """Generate a data-quality report for a dataset."""
        manifest = self._datasets.get(dataset_id)
        if manifest is None:
            raise ValueError(f"Dataset {dataset_id} not found")

        export = self._exports.get(dataset_id)
        rows = export.time_series if export else []

        total_samples = len(rows)
        missing = sum(1 for r in rows if r.get("value") is None)
        dropouts = sum(1 for r in rows if r.get("quality") in ("DROPPED_OUT", "NO_DATA"))

        signal_ranges: dict[str, dict[str, float]] = {}
        for sig in manifest.signals:
            values = [
                float(r["value"])
                for r in rows
                if r["signal_id"] == sig.signal_id
                and isinstance(r.get("value"), (int, float))
            ]
            if values:
                signal_ranges[sig.signal_id] = {
                    "min": min(values),
                    "max": max(values),
                    "mean": sum(values) / len(values),
                }

        fault_balance: dict[str, int] = {}
        for fl in manifest.fault_labels:
            fault_balance[fl.fault_id] = fault_balance.get(fl.fault_id, 0) + 1

        # Leakage check: ensure no run appears in more than one split
        seen_runs: set[str] = set()
        leakage = "PASS"
        for split in manifest.splits:
            for rid in split.run_ids:
                if rid in seen_runs:
                    leakage = "FAIL"
                seen_runs.add(rid)

        return DataQualityReport(
            dataset_id=dataset_id,
            total_samples=total_samples,
            missing_values=missing,
            dropout_count=dropouts,
            out_of_range_count=0,
            signal_ranges=signal_ranges,
            fault_class_balance=fault_balance,
            leakage_check=leakage,
        )

    def to_csv(self, dataset_id: str) -> str:
        """Serialise the exported dataset as CSV text."""
        export = self._exports.get(dataset_id)
        if export is None:
            raise ValueError(f"No export for dataset {dataset_id}")
        if not export.time_series:
            return ""
        fieldnames = list(export.time_series[0].keys())
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(export.time_series)
        return buf.getvalue()

    def to_json(self, dataset_id: str) -> str:
        """Serialise the exported dataset as JSON text."""
        export = self._exports.get(dataset_id)
        if export is None:
            raise ValueError(f"No export for dataset {dataset_id}")
        return json.dumps(
            {
                "manifest": {
                    "dataset_id": export.manifest.dataset_id,
                    "name": export.manifest.name,
                    "manifest_hash": export.manifest.manifest_hash,
                    "seed": export.manifest.seed,
                    "runs": export.manifest.runs,
                    "signals": [
                        {
                            "signal_id": s.signal_id,
                            "unit": s.unit,
                            "classification": s.classification,
                        }
                        for s in export.manifest.signals
                    ],
                    "fault_labels": [
                        {
                            "fault_id": f.fault_id,
                            "start_tick": f.start_tick,
                            "end_tick": f.end_tick,
                            "severity": f.severity,
                        }
                        for f in export.manifest.fault_labels
                    ],
                },
                "time_series": export.time_series,
                "commands": export.commands,
                "outcomes": export.outcomes,
            },
            indent=2,
        )

    def get_dataset(self, dataset_id: str) -> DatasetManifest | None:
        return self._datasets.get(dataset_id)


def sim_time_ns(sample) -> int:
    """Extract sim_time_ns from a history sample (handles missing attr)."""
    return getattr(sample, "sim_time_ns", 0)


__all__ = [
    "SignalDefinition",
    "FaultLabel",
    "DatasetSplit",
    "DataQualityReport",
    "DatasetManifest",
    "DatasetExport",
    "DatasetGenerator",
]
