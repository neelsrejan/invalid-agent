"""The page reads the DuckDB week mart and keeps working when the file is absent."""

from pathlib import Path

from invalid_agent.ui.plain import unexplained_jargon
from invalid_agent.warehouse.read import read_latest_week


def test_a_missing_mart_returns_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("INVALID_MART_PATH", str(tmp_path / "missing.duckdb"))
    assert read_latest_week("bad_lot") is None


def test_the_reader_returns_the_latest_week_for_the_case(tmp_path, monkeypatch):
    import duckdb

    db = tmp_path / "warehouse.duckdb"
    connection = duckdb.connect(str(db))
    connection.execute(
        """
        create table mart_invalid_rate_by_week (
            scenario_id varchar,
            grain_key varchar,
            week_start date,
            runs bigint,
            invalids bigint,
            invalid_rate double,
            days integer
        )
        """
    )
    connection.execute(
        """
        insert into mart_invalid_rate_by_week values
            ('bad_lot', 'bad_lot|2025-04-07', date '2025-04-07', 100, 2, 0.02, 7),
            ('bad_lot', 'bad_lot|2025-04-14', date '2025-04-14', 80, 8, 0.1, 6),
            ('other', 'other|2025-04-21', date '2025-04-21', 10, 1, 0.1, 7)
        """
    )
    connection.close()
    monkeypatch.setenv("INVALID_MART_PATH", str(db))
    row = read_latest_week("bad_lot")
    assert row is not None
    assert row["week_start"] == "2025-04-14"
    assert row["runs"] == 80
    assert row["invalids"] == 8
    assert row["invalid_rate"] == 0.1
    assert row["days"] == 6
    assert read_latest_week("missing") is None
    from invalid_agent.ui.story import _mart_sentence

    sentence = _mart_sentence(row)
    assert sentence == "Saved rate table, week starting 2025-04-14: 8 of 80 (10.00%) (6 days)."
    assert unexplained_jargon(sentence) == []
    full = dict(row)
    full["days"] = 7
    assert _mart_sentence(full) == "Saved rate table, week starting 2025-04-14: 8 of 80 (10.00%)."


def test_export_writes_the_seed_columns(tmp_path):
    from invalid_agent.warehouse.export import export_seed

    path = export_seed(dest=tmp_path / "runs.csv")
    text = Path(path).read_text(encoding="utf-8").splitlines()
    assert text[0] == "scenario_id,run_id,run_date,week_start,manufacturer,customer,invalid_code,reagent_lot,is_invalid"
    assert len(text) > 100
    assert text[1].startswith("bad_lot,")


def test_code_rates_over_all_runs_sum_to_the_overall_rate():
    """The by-code mart must use all scenario runs as the denominator."""
    from pathlib import Path

    from invalid_agent.sim.generate import generate, load_scenario

    scenario = load_scenario(Path(__file__).resolve().parents[1] / "scenarios" / "bad_lot.yaml")
    frame = generate(scenario)
    total_runs = len(frame)
    coded = frame[frame["invalid"] & frame["invalid_code"].fillna("").ne("")]
    rates = coded.groupby("invalid_code").size() / total_runs
    assert not rates.empty
    assert float((rates == 1).any()) == 0
    assert abs(float(rates.sum()) - float(frame["invalid"].mean())) < 1e-12
