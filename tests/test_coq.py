"""Quality cost is synthetic unit costs times file counts."""

from invalid_agent.metrics.coq import quality_cost
from invalid_agent.ui.plain import unexplained_jargon


def test_spike_is_internal_failure_and_the_stop_cost_is_separate():
    result = quality_cost(
        runs=100,
        invalids=10,
        spec_rate=0.02,
        held_runs=20,
        internal_per_invalid_usd=85,
        priced=True,
    )
    body = result.as_dict()
    assert body["expected_invalids"] == 2
    assert body["inside"] == 2
    assert body["spike"] == 8
    assert body["prevention_usd"] == 200
    assert body["appraisal_usd"] == 400
    assert body["internal_failure_usd"] == 850
    assert body["spike_internal_usd"] == 680
    assert body["external_failure_usd"] == 0
    assert body["external_per_invalid_usd"] == 0
    assert body["containment_usd"] == 800
    assert "spike_usd" not in body
    text = "\n".join(result.lines)
    assert "synthetic planning costs" in text
    assert "not a company valuation" in text
    assert "repeat test" in text
    assert "External failure is not priced." in text
    assert "$250" not in text
    assert (
        f"The spike costs ${body['spike_internal_usd']}. "
        f"Stopping the leading group costs ${body['containment_usd']}."
    ) in text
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
    body = result.as_dict()
    assert body["expected_invalids"] == 2
    assert body["spike"] == 0
    assert body["spike_internal_usd"] == 0
    assert body["inside"] == 1
    assert body["internal_failure_usd"] == 85
    assert body["containment_usd"] == 0
    assert "No leading group is held, so the cost of stopping a group is $0." in result.lines
    assert "The spike costs $0. Stopping the leading group costs $0." in result.lines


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
    assert result.spike_internal_usd == 0
    assert result.containment_usd == 0
    assert result.prevention_usd == 0
    assert result.external_failure_usd == 0
    assert result.lines == ("This file counts problem reports. It does not price a quality cost.",)
    assert "per invalid" not in result.lines[0]
    assert " of runs" not in result.lines[0]
