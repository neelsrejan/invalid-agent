"""Write the dbt seed from the practice generator.

Practice rows have no device manufacturer. The manufacturer column is left
blank and staging uses the customer.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from invalid_agent.sim.generate import generate, load_scenario

_ROOT = Path(__file__).resolve().parents[3]


def repo_root() -> Path:
    return _ROOT


def runs_frame(scenario_id: str = "bad_lot") -> pd.DataFrame:
    """One row per run, with the columns the staging model expects."""
    scenario = load_scenario(_ROOT / "scenarios" / f"{scenario_id}.yaml")
    frame = generate(scenario)
    dates = pd.to_datetime(frame["date"])
    week_start = (dates - pd.to_timedelta(dates.dt.day_of_week, unit="D")).dt.strftime("%Y-%m-%d")
    if "manufacturer" in frame.columns:
        manufacturer = frame["manufacturer"].fillna("").astype(str)
    else:
        manufacturer = pd.Series([""] * len(frame), index=frame.index)
    customer = frame["customer"].fillna("").astype(str) if "customer" in frame.columns else manufacturer
    return pd.DataFrame(
        {
            "scenario_id": scenario_id,
            "run_id": frame["run_id"].astype(str),
            "run_date": dates.dt.strftime("%Y-%m-%d"),
            "week_start": week_start,
            "manufacturer": manufacturer,
            "customer": customer,
            "invalid_code": frame["invalid_code"].fillna("").astype(str),
            "reagent_lot": frame["reagent_lot"].fillna("").astype(str),
            "is_invalid": frame["invalid"].astype(int),
        }
    )


def export_seed(scenario_id: str = "bad_lot", dest: Path | None = None) -> Path:
    """Write ``dbt/seeds/runs.csv``. Returns the path."""
    path = dest or (_ROOT / "dbt" / "seeds" / "runs.csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    runs_frame(scenario_id).to_csv(path, index=False)
    return path


def main() -> None:
    print(export_seed())


if __name__ == "__main__":
    main()
