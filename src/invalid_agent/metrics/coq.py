"""Cost of quality for one file.

Prevention, appraisal, internal failure, and external failure are the four
quality-cost buckets. Each dollar is a synthetic planning cost times a count
already on the file. This is not an invoice, a quote, or a company valuation.

The promised count is ``round(runs * spec_rate)``. Every lab invalid is
internal failure: a repeat test, reagent, and tech time. The spike is the
lab invalids above the promised count, so it is part of internal failure.
External failure is delayed results, repeat patient draws, and complaints.
This file does not count those, so external failure is not priced.
Stopping the leading group prices each run in that group. The dollar
comparison does not choose the recommendation.
"""

from __future__ import annotations

from dataclasses import dataclass

PREVENTION_PER_RUN_USD = 2
APPRAISAL_PER_RUN_USD = 4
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
    spike_internal_usd: int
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
            "spike_internal_usd": self.spike_internal_usd,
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
            external_per_invalid_usd=0,
            containment_per_held_run_usd=CONTAINMENT_PER_HELD_RUN_USD,
            prevention_usd=0,
            appraisal_usd=0,
            internal_failure_usd=0,
            external_failure_usd=0,
            spike_internal_usd=0,
            containment_usd=0,
            lines=_UNPRICED,
        )
    fields = {
        "runs": run_count,
        "invalids": invalid_count,
        "expected_invalids": expected,
        "inside": inside,
        "spike": spike,
        "held_runs": held,
        "prevention_per_run_usd": PREVENTION_PER_RUN_USD,
        "appraisal_per_run_usd": APPRAISAL_PER_RUN_USD,
        "internal_per_invalid_usd": internal_unit,
        "external_per_invalid_usd": 0,
        "containment_per_held_run_usd": CONTAINMENT_PER_HELD_RUN_USD,
        "prevention_usd": PREVENTION_PER_RUN_USD * run_count,
        "appraisal_usd": APPRAISAL_PER_RUN_USD * run_count,
        "internal_failure_usd": internal_unit * invalid_count,
        "external_failure_usd": 0,
        "spike_internal_usd": internal_unit * spike,
        "containment_usd": CONTAINMENT_PER_HELD_RUN_USD * held,
    }
    if held == 0:
        stop_line = "No leading group is held, so the cost of stopping a group is $0."
    else:
        stop_line = (
            f"Stopping the leading group is ${fields['containment_per_held_run_usd']} on each run in that group, "
            f"${fields['containment_usd']} on {fields['held_runs']} runs."
        )
    lines = (
        "Quality cost on this practice file. These dollars are synthetic planning costs. "
        "They are not an invoice and not a company valuation.",
        (
            f"The promised count is {fields['expected_invalids']} invalids. "
            f"The file has {fields['invalids']} invalids. The spike is {fields['spike']}."
        ),
        (
            f"Prevention is ${fields['prevention_per_run_usd']} on each run, "
            f"${fields['prevention_usd']} on {fields['runs']} runs."
        ),
        (
            f"Appraisal is ${fields['appraisal_per_run_usd']} on each run, "
            f"${fields['appraisal_usd']} on {fields['runs']} runs."
        ),
        (
            f"Internal failure is ${fields['internal_per_invalid_usd']} on each lab invalid, "
            f"${fields['internal_failure_usd']} on {fields['invalids']} invalids. "
            "That is the repeat test, the reagent, and tech time."
        ),
        (
            "External failure is not priced. It would cover delayed results, repeat patient draws, "
            "and complaints. This file does not count those."
        ),
        stop_line,
        (
            f"The spike costs ${fields['spike_internal_usd']}. "
            f"Stopping the leading group costs ${fields['containment_usd']}."
        ),
        "The recommendation still comes from the counts. The dollar comparison does not replace it.",
    )
    return QualityCost(priced=True, lines=lines, **fields)
