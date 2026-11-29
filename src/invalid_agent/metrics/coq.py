"""Cost of quality for one file.

Prevention, appraisal, internal failure, and external failure are the four
quality-cost buckets. Each dollar is a synthetic planning cost times a count
already on the file. This is not an invoice, a quote, or a company valuation.

The promised count is ``round(runs * spec_rate)``. Invalids up to that count
are internal failure. Invalids above it are the spike, priced as external
failure. Stopping the leading group prices each run in that group. The dollar
comparison does not choose the recommendation.
"""

from __future__ import annotations

from dataclasses import dataclass

PREVENTION_PER_RUN_USD = 2
APPRAISAL_PER_RUN_USD = 4
EXTERNAL_FAILURE_PER_INVALID_USD = 250
CONTAINMENT_PER_HELD_RUN_USD = 40

_UNPRICED = ("This file counts problem reports. It does not price a quality cost.",)


@dataclass(frozen=True)
class QualityCost:
    priced: bool
    runs: int
    invalids: int
    expected_invalids: int
    inside: int
    spike: int
    held_runs: int
    prevention_per_run_usd: int
    appraisal_per_run_usd: int
    internal_per_invalid_usd: int
    external_per_invalid_usd: int
    containment_per_held_run_usd: int
    prevention_usd: int
    appraisal_usd: int
    internal_failure_usd: int
    external_failure_usd: int
    spike_usd: int
    containment_usd: int
    lines: tuple[str, ...]

    def as_dict(self) -> dict[str, int]:
        """Ints the sentences print. The fidelity guard allows these numbers."""
        return {
            "runs": self.runs,
            "invalids": self.invalids,
            "expected_invalids": self.expected_invalids,
            "inside": self.inside,
            "spike": self.spike,
            "held_runs": self.held_runs,
            "prevention_per_run_usd": self.prevention_per_run_usd,
            "appraisal_per_run_usd": self.appraisal_per_run_usd,
            "internal_per_invalid_usd": self.internal_per_invalid_usd,
            "external_per_invalid_usd": self.external_per_invalid_usd,
            "containment_per_held_run_usd": self.containment_per_held_run_usd,
            "prevention_usd": self.prevention_usd,
            "appraisal_usd": self.appraisal_usd,
            "internal_failure_usd": self.internal_failure_usd,
            "external_failure_usd": self.external_failure_usd,
            "spike_usd": self.spike_usd,
            "containment_usd": self.containment_usd,
        }


def quality_cost(
    *,
    runs: int,
    invalids: int,
    spec_rate: float,
    held_runs: int,
    internal_per_invalid_usd: int,
    priced: bool,
) -> QualityCost:
    """Price one file. ``priced`` is false when the file counts problem reports."""
    run_count = max(0, int(runs))
    invalid_count = max(0, int(invalids))
    held = max(0, int(held_runs))
    spec = max(0.0, float(spec_rate))
    expected = int(round(run_count * spec))
    inside = min(invalid_count, expected)
    spike = max(0, invalid_count - expected)
    internal_unit = max(0, int(internal_per_invalid_usd))
    if not priced:
        return QualityCost(
            priced=False,
            runs=run_count,
            invalids=invalid_count,
            expected_invalids=expected,
            inside=inside,
            spike=spike,
            held_runs=held,
            prevention_per_run_usd=PREVENTION_PER_RUN_USD,
            appraisal_per_run_usd=APPRAISAL_PER_RUN_USD,
            internal_per_invalid_usd=internal_unit,
            external_per_invalid_usd=EXTERNAL_FAILURE_PER_INVALID_USD,
            containment_per_held_run_usd=CONTAINMENT_PER_HELD_RUN_USD,
            prevention_usd=0,
            appraisal_usd=0,
            internal_failure_usd=0,
            external_failure_usd=0,
            spike_usd=0,
            containment_usd=0,
            lines=_UNPRICED,
        )
    prevention = PREVENTION_PER_RUN_USD * run_count
    appraisal = APPRAISAL_PER_RUN_USD * run_count
    internal = internal_unit * inside
    external = EXTERNAL_FAILURE_PER_INVALID_USD * spike
    stop = CONTAINMENT_PER_HELD_RUN_USD * held
    if held == 0:
        stop_line = "No leading group is held, so the cost of stopping a group is $0."
    else:
        stop_line = (
            f"Stopping the leading group is ${CONTAINMENT_PER_HELD_RUN_USD} on each run in that group, "
            f"${stop} on {held} runs."
        )
    lines = (
        "Quality cost on this practice file. These dollars are synthetic planning costs. "
        "They are not an invoice and not a company valuation.",
        f"The promised count is {expected} invalids. The file has {invalid_count} invalids. The spike is {spike}.",
        f"Prevention is ${PREVENTION_PER_RUN_USD} on each run, ${prevention} on {run_count} runs.",
        f"Appraisal is ${APPRAISAL_PER_RUN_USD} on each run, ${appraisal} on {run_count} runs.",
        (
            f"Internal failure is ${internal_unit} on each invalid inside the promised count, "
            f"${internal} on {inside} invalids."
        ),
        f"External failure is ${EXTERNAL_FAILURE_PER_INVALID_USD} on each invalid in the spike, ${external}.",
        stop_line,
        "The recommendation still comes from the counts. The dollar comparison does not replace it.",
    )
    return QualityCost(
        priced=True,
        runs=run_count,
        invalids=invalid_count,
        expected_invalids=expected,
        inside=inside,
        spike=spike,
        held_runs=held,
        prevention_per_run_usd=PREVENTION_PER_RUN_USD,
        appraisal_per_run_usd=APPRAISAL_PER_RUN_USD,
        internal_per_invalid_usd=internal_unit,
        external_per_invalid_usd=EXTERNAL_FAILURE_PER_INVALID_USD,
        containment_per_held_run_usd=CONTAINMENT_PER_HELD_RUN_USD,
        prevention_usd=prevention,
        appraisal_usd=appraisal,
        internal_failure_usd=internal,
        external_failure_usd=external,
        spike_usd=external,
        containment_usd=stop,
        lines=lines,
    )
