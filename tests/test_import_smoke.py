"""The page import chain, and the lock that keeps two startups from colliding."""

import subprocess
import sys
import textwrap
import threading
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


def _saved_package():
    import invalid_agent.fresh as fresh

    modules = {
        name: sys.modules[name]
        for name in list(sys.modules)
        if name == "invalid_agent" or name.startswith("invalid_agent.")
    }
    return fresh, modules, dict(fresh._STAMPS), fresh._NOTED


def _restore_package(fresh, modules, stamps, noted) -> None:
    fresh._NOTED = noted
    fresh._STAMPS.clear()
    fresh._STAMPS.update(stamps)
    for loaded in list(sys.modules):
        if loaded == "invalid_agent" or loaded.startswith("invalid_agent."):
            del sys.modules[loaded]
    sys.modules.update(modules)


def test_checkout_blocks_eviction_until_the_import_block_ends():
    """A second session cannot drop a module while checkout is still open.

    This is the guard. The eight-thread test below is only a smoke check.
    """
    fresh, modules, stamps, noted = _saved_package()
    name = "invalid_agent.metrics.rates"
    try:
        module = types.ModuleType(name)
        module.__file__ = str(ROOT / "src" / "invalid_agent" / "metrics" / "rates.py")
        called = threading.Event()
        finished = threading.Event()
        with fresh.checkout(ROOT / "src"):
            fresh.ensure_checkout(ROOT / "src")
            fresh.note_imports()
            sys.modules[name] = module
            fresh._STAMPS.pop(name, None)
            probed: dict[str, bool] = {}

            def probe() -> None:
                probed["acquired"] = fresh._LOCK.acquire(blocking=False)
                if probed["acquired"]:
                    fresh._LOCK.release()

            def evict() -> None:
                called.set()
                fresh.ensure_checkout(ROOT / "src")
                finished.set()

            watcher = threading.Thread(target=probe)
            watcher.start()
            watcher.join()
            rival = threading.Thread(target=evict)
            rival.start()
            assert called.wait(5)
            rival.join(0.3)
            assert probed["acquired"] is False
            assert rival.is_alive()
            assert not finished.is_set()
            assert sys.modules.get(name) is module
        rival.join(5)
        assert finished.is_set()
        assert name not in sys.modules
    finally:
        _restore_package(fresh, modules, stamps, noted)


def test_overlapping_page_imports_do_not_raise_keyerror():
    """Non-deterministic smoke. Eight threads start the page imports together.

    A pass does not prove the race is gone. test_checkout_blocks_eviction_until_the_import_block_ends does.
    """
    script = textwrap.dedent(
        f"""
        import sys, threading
        from pathlib import Path
        sys.path.insert(0, {str(ROOT / "src")!r})
        errors = []
        src = Path({str(ROOT / "src")!r})

        def run():
            try:
                from invalid_agent.fresh import checkout, ensure_checkout, note_imports
                with checkout(src):
                    ensure_checkout(src)
                    from invalid_agent.sim.generate import load_scenario
                    from invalid_agent.metrics.rates import overall_rate
                    assert callable(load_scenario)
                    assert callable(overall_rate)
                    note_imports()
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
