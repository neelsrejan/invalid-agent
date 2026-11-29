"""Read one KPI from the DuckDB mart. A missing file returns None."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from invalid_agent.warehouse.export import repo_root


def mart_path() -> Path:
    raw = os.environ.get("INVALID_MART_PATH", "").strip()
    if raw:
        return Path(raw)
    return repo_root() / "out" / "warehouse.duckdb"


def read_latest_week(scenario_id: str, path: Path | None = None) -> dict[str, Any] | None:
    """Latest week for this case from ``mart_invalid_rate_by_week``.

    Returns None when the file is missing, DuckDB is not installed, the
    table is absent, or this case has no rows. Callers keep their own rates.
    """
    db = path or mart_path()
    if not db.is_file():
        return None
    try:
        import duckdb
    except ImportError:
        return None
    try:
        connection = duckdb.connect(str(db), read_only=True)
    except Exception:
        return None
    try:
        row = connection.execute(
            """
            select cast(week_start as varchar), runs, invalids, invalid_rate, days
            from mart_invalid_rate_by_week
            where scenario_id = ?
            order by week_start desc
            limit 1
            """,
            [str(scenario_id)],
        ).fetchone()
    except Exception:
        return None
    finally:
        connection.close()
    if row is None:
        return None
    week, runs, invalids, rate, days = row
    return {
        "week_start": str(week)[:10],
        "runs": int(runs),
        "invalids": int(invalids),
        "invalid_rate": float(rate),
        "days": int(days),
    }
