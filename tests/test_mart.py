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
            invalid_rate double
        )
        """
    )
    connection.execute(
        """
        insert into mart_invalid_rate_by_week values
            ('bad_lot', 'bad_lot|2025-04-07', date '2025-04-07', 100, 2, 0.02),
            ('bad_lot', 'bad_lot|2025-04-14', date '2025-04-14', 80, 8, 0.1),
            ('other', 'other|2025-04-21', date '2025-04-21', 10, 1, 0.1)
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
    assert read_latest_week("missing") is None
    sentence = f"Saved rate table, week starting {row['week_start']}: {row['invalids']} of {row['runs']} (10.00%)."
    assert unexplained_jargon(sentence) == []


def test_export_writes_the_seed_columns(tmp_path):
    from invalid_agent.warehouse.export import export_seed

    path = export_seed(dest=tmp_path / "runs.csv")
    text = Path(path).read_text(encoding="utf-8").splitlines()
    assert text[0] == "scenario_id,run_id,run_date,week_start,manufacturer,customer,invalid_code,reagent_lot,is_invalid"
    assert len(text) > 100
    assert text[1].startswith("bad_lot,")
