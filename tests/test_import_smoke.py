"""The page import chain, including two sessions starting at once."""

import importlib.machinery
import subprocess
import sys
import textwrap
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_page_import_chain_loads_rates():
    """app/streamlit_app.py reaches rates through generate and the metrics package."""
    from invalid_agent.sim.generate import load_scenario
    from invalid_agent.metrics.pareto import pareto
    from invalid_agent.metrics.rates import (
        chi_square_by,
        overall_rate,
        stratified_rates,
        wilson_interval,
    )

    assert callable(load_scenario)
    assert callable(pareto)
    assert callable(chi_square_by)
    assert callable(overall_rate)
    assert callable(stratified_rates)
    assert callable(wilson_interval)


def test_an_import_still_in_progress_is_not_evicted():
    """A module importlib is still executing must stay in sys.modules.

    Dropping it makes _load_unlocked raise KeyError on sys.modules.pop.
    """
    import invalid_agent.fresh as fresh

    saved_modules = {
        name: sys.modules[name]
        for name in list(sys.modules)
        if name == "invalid_agent" or name.startswith("invalid_agent.")
    }
    saved_stamps = dict(fresh._STAMPS)
    saved_noted = fresh._NOTED
    name = "invalid_agent.metrics.rates"
    try:
        fresh._STAMPS.clear()
        fresh._NOTED = False
        spec = importlib.machinery.ModuleSpec(name, loader=None)
        spec._initializing = True
        module = types.ModuleType(name)
        module.__file__ = str(ROOT / "src" / "invalid_agent" / "metrics" / "rates.py")
        module.__spec__ = spec
        sys.modules[name] = module
        assert fresh.ensure_checkout(ROOT / "src") is False
        assert sys.modules.get(name) is module
    finally:
        fresh._NOTED = saved_noted
        fresh._STAMPS.clear()
        fresh._STAMPS.update(saved_stamps)
        for loaded in list(sys.modules):
            if loaded == "invalid_agent" or loaded.startswith("invalid_agent."):
                del sys.modules[loaded]
        sys.modules.update(saved_modules)


def test_overlapping_page_imports_do_not_raise_keyerror():
    script = textwrap.dedent(
        f"""
        import sys, threading
        from pathlib import Path
        sys.path.insert(0, {str(ROOT / "src")!r})
        errors = []

        def run():
            try:
                from invalid_agent.fresh import ensure_checkout
                ensure_checkout(Path({str(ROOT / "src")!r}))
                from invalid_agent.sim.generate import load_scenario
                from invalid_agent.metrics.rates import overall_rate
                assert callable(load_scenario)
                assert callable(overall_rate)
            except Exception as exc:
                errors.append(type(exc).__name__ + ": " + str(exc))

        threads = [threading.Thread(target=run) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        if errors:
            raise SystemExit("\\n".join(errors))
        """
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
