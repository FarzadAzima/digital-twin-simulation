"""Tests for SIM-54: Forecasting and anomaly detection services."""

from digital_twin.twin.forecasting import (
    ForecastingService,
    AnomalyDetector,
    ForecastingScorer,
    PredictorConfig,
    PredictionResult,
)


def test_forecasting_service_register_and_predict():
    svc = ForecastingService()

    # Register a simple model: predict next value = last value + trend
    def simple_model(signal_id, predict_tick, target_tick, history, config):
        last_val = history[-1] if history else 0.0
        trend = (history[-1] - history[0]) / len(history) if len(history) > 1 else 0.0
        predicted = last_val + trend * config.horizon_ticks
        return {"predicted_value": predicted}

    config = PredictorConfig(
        model_id="trend_model",
        model_version="1.0.0",
        horizon_ticks=5,
        input_window_ticks=10,
    )
    svc.register_model(config, simple_model)

    # Make a prediction
    history = [10.0, 12.0, 14.0, 16.0, 18.0]
    result = svc.predict("signal_1", predict_tick=100, target_tick=105, history=history)

    assert result is not None
    assert result.signal_id == "signal_1"
    assert result.predict_tick == 100
    assert result.target_tick == 105
    assert result.model_id == "trend_model"
    assert result.model_version == "1.0.0"


def test_forecasting_service_no_model():
    svc = ForecastingService()
    result = svc.predict("signal_1", predict_tick=100, target_tick=105, history=[1.0, 2.0])
    assert result is None


def test_anomaly_detector():
    detector = AnomalyDetector(z_score_threshold=3.0)

    # Set baseline
    detector.set_baseline("signal_1", mean=10.0, std=2.0)

    # Normal value
    result = detector.detect_anomaly("signal_1", value=10.5, tick=1)
    assert result is None

    # Anomalous value (z-score > 3)
    result = detector.detect_anomaly("signal_1", value=25.0, tick=2)
    assert result is not None
    assert result["signal_id"] == "signal_1"
    assert result["z_score"] > 3.0
    assert result["severity"] in ("high", "medium")

    # No baseline
    result = detector.detect_anomaly("signal_2", value=10.0, tick=3)
    assert result is None


def test_forecasting_scorer():
    scorer = ForecastingScorer()

    predictions = [(10.0, 9.5), (20.0, 21.0), (30.0, 29.0), (40.0, 41.0)]
    uncertainty = [(9.0, 11.0), (19.0, 23.0), (28.0, 32.0), (39.0, 43.0)]

    score = scorer.score_predictor(
        predictor_id="model_1",
        model_version="1.0.0",
        horizon_ticks=5,
        signal_id="signal_1",
        predictions=predictions,
        uncertainty_pairs=uncertainty,
    )

    assert score.predictor_id == "model_1"
    assert score.model_version == "1.0.0"
    assert score.horizon_ticks == 5
    assert score.signal_id == "signal_1"
    assert score.n_samples == 4
    assert score.mae is not None
    assert score.rmse is not None


def test_forecasting_scorer_no_predictions():
    scorer = ForecastingScorer()
    score = scorer.score_predictor(
        predictor_id="model_1",
        model_version="1.0.0",
        horizon_ticks=5,
        signal_id="signal_1",
        predictions=[],
    )
    assert score.n_samples == 0
    assert score.mae is None
    assert score.rmse is None


def test_forecaster_end_to_end():
    """Full flow: register model, predict, score against actual."""
    svc = ForecastingService()
    scorer = ForecastingScorer()

    def linear_model(signal_id, predict_tick, target_tick, history, config):
        last_val = history[-1] if history else 0.0
        slope = (history[-1] - history[0]) / (len(history) - 1) if len(history) > 1 else 0.0
        predicted = last_val + slope * config.horizon_ticks
        return {"predicted_value": predicted}

    config = PredictorConfig(
        model_id="linear_model",
        model_version="1.0.0",
        horizon_ticks=3,
        input_window_ticks=10,
    )
    svc.register_model(config, linear_model)

    # Simulate historical data and make predictions
    history = [10.0, 12.0, 14.0, 16.0, 18.0]
    predictions = []
    actuals = [20.0, 22.0, 24.0, 26.0, 28.0]

    for i in range(5):
        result = svc.predict("signal_1", predict_tick=100 + i, target_tick=100 + i + 3, history=history)
        if result:
            predictions.append((result.predicted_value, actuals[i]))
            history.append(actuals[i])  # Add actual to history for next prediction

    # Score the predictor
    score = scorer.score_predictor(
        predictor_id="linear_model",
        model_version="1.0.0",
        horizon_ticks=3,
        signal_id="signal_1",
        predictions=predictions,
    )

    assert score.n_samples == 5
    assert score.mae is not None
    assert score.mae >= 0


__all__ = []
