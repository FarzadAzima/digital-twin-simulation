"""Forecasting and anomaly detection services (SIM-54).

Provides:
- Forecasting service: predicts future signal values from historical data
- Anomaly detection: identifies abnormal signal behavior relative to baselines
- Scoring framework: compares predictions against actual simulated outcomes on replay

All predictors carry model version, horizon, input window, uncertainty estimates,
and are scored against actual simulated outcomes during replay.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable
from datetime import datetime, timezone


@dataclass
class PredictorConfig:
    """Configuration for a forecasting model."""

    model_id: str
    model_version: str
    horizon_ticks: int  # how many ticks ahead to predict
    input_window_ticks: int  # how many past ticks to use as input
    uncertainty_method: str = "monte_carlo"  # monte_carlo, quantile, none
    uncertainty_samples: int = 100


@dataclass
class PredictionResult:
    """A single prediction result with uncertainty."""

    signal_id: str
    predict_tick: int  # tick when prediction was made
    target_tick: int  # tick being predicted
    predicted_value: float
    uncertainty_lower: float | None = None
    uncertainty_upper: float | None = None
    model_id: str = ""
    model_version: str = "1.0.0"


@dataclass
class PredictionScore:
    """Scores a prediction against actual outcomes."""

    predictor_id: str
    model_version: str
    horizon_ticks: int
    signal_id: str
    n_samples: int
    mae: float | None = None  # mean absolute error
    rmse: float | None = None  # root mean squared error
    mape: float | None = None  # mean absolute percentage error
    coverage_rate: float | None = None  # fraction of actuals within uncertainty band


class ForecastingService:
    """Forecasts future signal values from historical twin data.

    Supports multiple forecasting models registered per signal. Each prediction
    carries model version, horizon, and optional uncertainty bounds.
    """

    def __init__(self):
        self._models: dict[str, Callable] = {}  # model_id -> predict function
        self._model_configs: dict[str, PredictorConfig] = {}
        self._predictions: list[PredictionResult] = []

    def register_model(self, config: PredictorConfig, model_fn: Callable) -> None:
        """Register a forecasting model."""
        self._models[config.model_id] = model_fn
        self._model_configs[config.model_id] = config

    def predict(
        self,
        signal_id: str,
        predict_tick: int,
        target_tick: int,
        history: list[float],
        model_id: str | None = None,
    ) -> PredictionResult | None:
        """Generate a prediction for a signal at a future tick."""
        if model_id is None:
            # Use default model if available
            model_id = next(iter(self._models)) if self._models else None
        if model_id is None or model_id not in self._models:
            return None

        model_fn = self._models[model_id]
        config = self._model_configs[model_id]

        # Use the model to predict
        try:
            result = model_fn(signal_id, predict_tick, target_tick, history, config)
        except Exception:
            return None

        prediction = PredictionResult(
            signal_id=signal_id,
            predict_tick=predict_tick,
            target_tick=target_tick,
            predicted_value=result.get("predicted_value", 0.0),
            uncertainty_lower=result.get("uncertainty_lower"),
            uncertainty_upper=result.get("uncertainty_upper"),
            model_id=model_id,
            model_version=config.model_version,
        )

        self._predictions.append(prediction)
        return prediction

    def get_predictions(self, signal_id: str | None = None) -> list[PredictionResult]:
        """Get all predictions, optionally filtered by signal."""
        if signal_id is None:
            return list(self._predictions)
        return [p for p in self._predictions if p.signal_id == signal_id]


class AnomalyDetector:
    """Detects anomalous behavior in twin signals.

    Compares current observed values against baseline statistics computed
    from historical data. Flags signals that deviate beyond thresholds.
    """

    def __init__(self, z_score_threshold: float = 3.0):
        self.z_score_threshold = z_score_threshold
        self._baselines: dict[str, dict[str, float]] = {}  # signal_id -> {mean, std}

    def set_baseline(self, signal_id: str, mean: float, std: float) -> None:
        """Set baseline statistics for a signal."""
        self._baselines[signal_id] = {"mean": mean, "std": std}

    def detect_anomaly(
        self,
        signal_id: str,
        value: float,
        tick: int,
    ) -> dict[str, Any] | None:
        """Check if a value is anomalous given baseline statistics."""
        baseline = self._baselines.get(signal_id)
        if baseline is None:
            return None

        mean = baseline["mean"]
        std = baseline["std"]

        if std == 0:
            z_score = 0.0 if value == mean else float("inf")
        else:
            z_score = abs(value - mean) / std

        if abs(z_score) > self.z_score_threshold:
            return {
                "signal_id": signal_id,
                "tick": tick,
                "value": value,
                "baseline_mean": mean,
                "baseline_std": std,
                "z_score": z_score,
                "severity": "high" if abs(z_score) > 5.0 else "medium",
            }
        return None


class ForecastingScorer:
    """Scores forecasting models against actual simulated outcomes."""

    def __init__(self):
        self._scores: list[PredictionScore] = []

    def score_predictor(
        self,
        predictor_id: str,
        model_version: str,
        horizon_ticks: int,
        signal_id: str,
        predictions: list[tuple[float, float]],  # (predicted, actual)
        uncertainty_pairs: list[tuple[float, float]] | None = None,  # (lower, upper)
    ) -> PredictionScore:
        """Score a predictor against actual outcomes."""
        if not predictions:
            return PredictionScore(
                predictor_id=predictor_id,
                model_version=model_version,
                horizon_ticks=horizon_ticks,
                signal_id=signal_id,
                n_samples=0,
            )

        errors = [abs(p - a) for p, a in predictions]
        mae = sum(errors) / len(errors)
        rmse = (sum(e * e for e in errors) / len(errors)) ** 0.5

        # MAPE: mean absolute percentage error
        mape_values = [
            abs((p - a) / a) if a != 0 else float("inf")
            for p, a in predictions
            if a != 0
        ]
        mape = sum(mape_values) / len(mape_values) if mape_values else None

        # Coverage rate: fraction of actuals within uncertainty band
        coverage_count = 0
        coverage_total = 0
        if uncertainty_pairs:
            for (lower, upper), (_, actual) in zip(uncertainty_pairs, predictions):
                coverage_total += 1
                if lower <= actual <= upper:
                    coverage_count += 1
        coverage_rate = coverage_count / coverage_total if coverage_total > 0 else None

        score = PredictionScore(
            predictor_id=predictor_id,
            model_version=model_version,
            horizon_ticks=horizon_ticks,
            signal_id=signal_id,
            n_samples=len(predictions),
            mae=mae,
            rmse=rmse,
            mape=mape,
            coverage_rate=coverage_rate,
        )

        self._scores.append(score)
        return score

    def get_scores(self, predictor_id: str | None = None) -> list[PredictionScore]:
        """Get all scores, optionally filtered by predictor."""
        if predictor_id is None:
            return list(self._scores)
        return [s for s in self._scores if s.predictor_id == predictor_id]


__all__ = [
    "PredictorConfig",
    "PredictionResult",
    "PredictionScore",
    "ForecastingService",
    "AnomalyDetector",
    "ForecastingScorer",
]
