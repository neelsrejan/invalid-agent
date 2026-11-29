"""The ranking comparison follows the protocol's decision rule."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals" / "ab"))

from run_ab import ALPHA, decision, exact_p, median_reached


def test_six_one_sided_pairs_separate_and_five_do_not():
    assert exact_p(6, 0) < ALPHA
    assert exact_p(5, 0) > ALPHA
    assert exact_p(5, 1) > ALPHA
    assert exact_p(0, 0) is None


def test_the_decision_follows_the_pre_registration():
    assert decision(22, 9, exact_p(13, 0)).startswith("The evidence policy wins")
    assert decision(9, 22, exact_p(0, 13)).startswith("The keyword policy wins")
    assert decision(22, 18, exact_p(4, 0)) == "The test does not separate the two policies."
    assert decision(10, 10, None) == "The test does not separate the two policies."


def test_the_median_uses_the_two_central_weeks_when_they_differ():
    assert median_reached([1, 1, 2, 2]) == "1 and 2"
    assert median_reached([1, 1, 1]) == "1"
    assert median_reached([]) == "no case reached a correct call"


def test_the_committed_report_matches_a_fresh_run():
    import subprocess

    result = subprocess.run(
        [sys.executable, "evals/ab/run_ab.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
