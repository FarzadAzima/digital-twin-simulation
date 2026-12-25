"""Tests for SIM-55: Optimisation / what-if decision support."""

from digital_twin.twin.experiment import ExperimentRegistry
from digital_twin.twin.optimisation import (
    OptimisationConstraint,
    OptimisationObjective,
    OptimisationService,
)


def _make_registry():
    return ExperimentRegistry()


def test_optimisation_job_creation():
    reg = _make_registry()
    svc = OptimisationService(reg)

    job = svc.create_job(
        name="gate-schedule-opt",
        scenario_id="dam-scenario",
        template_id="dam-hydro",
        template_version="1.0.0",
        parameter_space={
            "gate_position": {"min": 0.0, "max": 100.0},
            "turbine_flow": {"min": 0.0, "max": 500.0},
        },
        objectives=[
            OptimisationObjective(
                objective_id="max_power",
                name="Maximise power",
                signal_id="power_w",
                direction="maximise",
                weight=1.0,
            )
        ],
        constraints=[
            OptimisationConstraint(
                constraint_id="max_level",
                name="Max reservoir level",
                signal_id="level_m",
                operator="<=",
                threshold=420.0,
                severity="hard",
            ),
        ],
        max_candidates=20,
    )

    assert job.job_id is not None
    assert job.name == "gate-schedule-opt"
    assert job.max_candidates == 20
    assert len(job.objectives) == 1
    assert len(job.constraints) == 1


def test_optimisation_constraint_evaluate_and_violation():
    c = OptimisationConstraint(
        constraint_id="c1",
        name="level limit",
        signal_id="level_m",
        operator="<=",
        threshold=100.0,
        severity="hard",
    )
    assert c.evaluate(90.0) is True
    assert c.evaluate(100.0) is True
    assert c.evaluate(110.0) is False
    assert c.violation(90.0) == 0.0
    assert c.violation(100.0) == 0.0
    assert abs(c.violation(110.0) - 10.0) < 1e-9

    c2 = OptimisationConstraint(
        constraint_id="c2",
        name="min flow",
        signal_id="flow",
        operator=">=",
        threshold=50.0,
        severity="hard",
    )
    assert c2.evaluate(60.0) is True
    assert c2.evaluate(40.0) is False
    assert abs(c2.violation(40.0) - 10.0) < 1e-9


def test_optimisation_objective_score():
    obj = OptimisationObjective(
        objective_id="o1",
        name="power",
        signal_id="power_w",
        direction="maximise",
        weight=2.0,
    )
    assert obj.score(100.0) == 200.0

    obj2 = OptimisationObjective(
        objective_id="o2",
        name="flood",
        signal_id="peak_m",
        direction="minimise",
        weight=1.0,
    )
    assert obj2.score(100.0) == -100.0


def test_optimisation_generate_and_evaluate_candidates():
    reg = _make_registry()
    svc = OptimisationService(reg)

    job = svc.create_job(
        name="turbine-policy-opt",
        scenario_id="wind-scenario",
        template_id="wind-turbine",
        template_version="1.0.0",
        parameter_space={
            "pitch": {"min": 0.0, "max": 30.0},
        },
        objectives=[
            OptimisationObjective(
                objective_id="max_power",
                name="Max power",
                signal_id="power_w",
                direction="maximise",
            )
        ],
        constraints=[
            OptimisationConstraint(
                constraint_id="vibration_limit",
                name="Vibration limit",
                signal_id="vibration_mm_s",
                operator="<=",
                threshold=12.0,
                severity="hard",
            )
        ],
        max_candidates=10,
    )

    ids = svc.generate_grid_candidates(job.job_id, max_combinations=10)
    assert len(ids) > 0
    assert len(ids) <= 10

    # Evaluate candidates: some feasible, some infeasible
    for i, cid in enumerate(ids):
        cand = svc.get_candidate(cid)
        power = 100.0 + i * 10.0
        vibration = 5.0 + i * 2.0
        feasible = vibration <= 12.0
        svc.evaluate_candidate(
            cid,
            kpis={"power_w": power, "vibration_mm_s": vibration},
            feasible=feasible,
        )

    result = svc.rank_results(job.job_id)
    assert result.total_candidates == len(ids)
    assert result.feasible_count > 0
    assert result.best_candidate is not None
    assert result.best_candidate.feasible is True

    # Infeasible candidates should have violations
    infeasible = [c for c in result.ranked_candidates if not c.feasible]
    for c in infeasible:
        assert c.constraint_violations != {}
        assert c.objective_score is None

    # Best candidate should have highest objective score among feasible
    feasible = [c for c in result.ranked_candidates if c.feasible]
    assert feasible[0].objective_score >= feasible[-1].objective_score


def test_optimisation_infeasible_candidate_flagged_explicitly():
    reg = _make_registry()
    svc = OptimisationService(reg)

    job = svc.create_job(
        name="infeasible-test",
        scenario_id="scen",
        template_id="tpl",
        template_version="1.0.0",
        parameter_space={"x": {"min": 0, "max": 1}},
        objectives=[
            OptimisationObjective(objective_id="o1", name="obj", signal_id="y",
                                  direction="maximise")
        ],
        constraints=[
            OptimisationConstraint(constraint_id="c1", name="limit",
                                   signal_id="level_m", operator="<=",
                                   threshold=100.0, severity="hard")
        ],
    )

    cid = svc.generate_candidates(job.job_id, [{"x": 0.5}])[0]
    # Mark as infeasible with explicit violations
    svc.mark_infeasible(cid, {"c1": 15.0}, reason="level exceeded crest")

    cand = svc.get_candidate(cid)
    assert cand.feasible is False
    assert cand.status == "INFEASIBLE"
    assert cand.constraint_violations["c1"] == 15.0
    assert cand.error == "level exceeded crest"
    assert cand.objective_score is None


def test_optimisation_ranking_feasible_first():
    reg = _make_registry()
    svc = OptimisationService(reg)

    job = svc.create_job(
        name="rank-test",
        scenario_id="scen",
        template_id="tpl",
        template_version="1.0.0",
        parameter_space={"x": {"min": 0, "max": 1}},
        objectives=[
            OptimisationObjective(objective_id="o1", name="obj", signal_id="y",
                                  direction="maximise")
        ],
        constraints=[],
    )

    cids = svc.generate_candidates(job.job_id, [
        {"x": 0.1}, {"x": 0.2}, {"x": 0.3},
    ])
    # Evaluate with ascending power scores
    for i, cid in enumerate(cids):
        svc.evaluate_candidate(cid, kpis={"y": float(i + 1)}, feasible=True)

    result = svc.rank_results(job.job_id)
    ranked = result.ranked_candidates
    # Highest score first
    assert ranked[0].objective_score == 3.0
    assert ranked[-1].objective_score == 1.0
    assert result.best_candidate.objective_score == 3.0


def test_optimisation_cancel_job():
    reg = _make_registry()
    svc = OptimisationService(reg)

    job = svc.create_job(
        name="cancel-test",
        scenario_id="scen",
        template_id="tpl",
        template_version="1.0.0",
        parameter_space={"x": {"values": [1, 2, 3]}},
        objectives=[],
        constraints=[],
    )
    svc.generate_candidates(job.job_id, [{"x": 1}, {"x": 2}, {"x": 3}])

    assert svc.cancel_job(job.job_id) is True
    job = svc.get_job(job.job_id)
    assert job.status == "CANCELLED"
    for c in svc.list_jobs():
        if c.job_id == job.job_id:
            assert c.status == "CANCELLED"

    # Cannot cancel already cancelled
    assert svc.cancel_job(job.job_id) is False


def test_optimisation_constraint_report():
    reg = _make_registry()
    svc = OptimisationService(reg)

    job = svc.create_job(
        name="report-test",
        scenario_id="scen",
        template_id="tpl",
        template_version="1.0.0",
        parameter_space={"x": {"values": [1]}},
        objectives=[],
        constraints=[
            OptimisationConstraint(constraint_id="c1", name="level",
                                   signal_id="level_m", operator="<=",
                                   threshold=100.0, severity="hard"),
        ],
    )
    cid = svc.generate_candidates(job.job_id, [{"x": 1}])[0]
    svc.mark_infeasible(cid, {"c1": 5.0}, reason="level too high")

    result = svc.rank_results(job.job_id)
    report = result.constraint_report
    assert "c1" in report
    assert report["c1"]["name"] == "level"
    assert report["c1"]["candidates_violated"] == 1


def test_optimisation_improvement_over_baseline():
    reg = _make_registry()
    svc = OptimisationService(reg)

    job = svc.create_job(
        name="baseline-test",
        scenario_id="scen",
        template_id="tpl",
        template_version="1.0.0",
        parameter_space={"x": {"values": [1]}},
        objectives=[
            OptimisationObjective(objective_id="o1", name="obj", signal_id="y",
                                  direction="maximise")
        ],
        constraints=[],
    )
    cid = svc.generate_candidates(job.job_id, [{"x": 1}])[0]
    svc.evaluate_candidate(cid, kpis={"y": 50.0}, feasible=True)

    result = svc.rank_results(job.job_id)
    # summary includes improvement_over_baseline key (None unless set)
    assert "improvement_over_baseline" in result.summary
    assert result.summary["best_objective_score"] == 50.0
    assert result.summary["best_parameters"] == {"x": 1}


__all__ = []
