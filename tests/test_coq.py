"""Quality cost is synthetic unit costs times file counts."""

from invalid_agent.metrics.coq import quality_cost
from invalid_agent.ui.plain import unexplained_jargon


def test_spike_and_stop_costs_follow_the_unit_table():
    result = quality_cost(
        runs=100,
        invalids=10,
        spec_rate=0.02,
        held_runs=20,
        internal_per_invalid_usd=85,
        priced=True,
    )
    assert result.expected_invalids == 2
    assert result.inside == 2
    assert result.spike == 8
    assert result.prevention_usd == 200
    assert result.appraisal_usd == 400
    assert result.internal_failure_usd == 170
    assert result.external_failure_usd == 2000
    assert result.spike_usd == 2000
    assert result.containment_usd == 800
    text = "\n".join(result.lines)
    assert "synthetic planning costs" in text
    assert "not a company valuation" in text
    assert "$2000" in text
    assert "$800" in text
    assert "The recommendation still comes from the counts." in text
    assert unexplained_jargon(text) == []


def test_no_spike_and_no_held_group_are_zero_dollars():
    result = quality_cost(
        runs=100,
        invalids=1,
        spec_rate=0.02,
        held_runs=0,
        internal_per_invalid_usd=85,
        priced=True,
    )
    assert result.expected_invalids == 2
    assert result.spike == 0
    assert result.spike_usd == 0
    assert result.inside == 1
    assert result.internal_failure_usd == 85
    assert result.containment_usd == 0
    assert "No leading group is held, so the cost of stopping a group is $0." in result.lines


def test_problem_reports_are_not_priced():
    result = quality_cost(
        runs=25000,
        invalids=1,
        spec_rate=0.02,
        held_runs=100,
        internal_per_invalid_usd=85,
        priced=False,
    )
    assert result.priced is False
    assert result.spike_usd == 0
    assert result.containment_usd == 0
    assert result.prevention_usd == 0
    assert result.lines == ("This file counts problem reports. It does not price a quality cost.",)
    assert "per invalid" not in result.lines[0]
    assert " of runs" not in result.lines[0]
