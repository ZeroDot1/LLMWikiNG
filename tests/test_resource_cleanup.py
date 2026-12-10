"""Regression tests for closing resources when setup is interrupted."""

import asyncio
import sys

import pytest


class _SetupFailureConnection:
    row_factory = None

    def __init__(self):
        self.closed = False

    def execute(self, *_args, **_kwargs):
        raise OSError("simulated SQLite setup failure")

    def close(self):
        self.closed = True


@pytest.mark.parametrize("module_name", [
    "services.source_spot_checks",
    "services.maintenance_audit",
])
def test_database_setup_failure_closes_connection(monkeypatch, tmp_path, module_name):
    import importlib
    import sqlite3

    module = importlib.import_module(module_name)
    connection = _SetupFailureConnection()
    monkeypatch.setattr(sqlite3, "connect", lambda *_args, **_kwargs: connection)
    if module_name.endswith("source_spot_checks"):
        monkeypatch.setattr(module, "_db_path", lambda: tmp_path / "spot-checks.db")
    else:
        monkeypatch.setattr(module, "DB_PATH", tmp_path / "maintenance.db")

    with pytest.raises(OSError, match="simulated SQLite setup failure"):
        module._connect()

    assert connection.closed is True


@pytest.mark.asyncio
async def test_mcp_subprocess_is_reaped_when_call_is_cancelled(monkeypatch):
    import api.routes.mcp as mcp_routes

    real_create = asyncio.create_subprocess_exec
    processes = []

    async def tracking_create(*args, **kwargs):
        process = await real_create(*args, **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(mcp_routes.asyncio, "create_subprocess_exec", tracking_create)
    task = asyncio.create_task(
        mcp_routes._run_subprocess([sys.executable, "-c", "import time; time.sleep(30)"])
    )
    for _ in range(100):
        if processes:
            break
        await asyncio.sleep(0.01)
    assert processes

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert processes[0].returncode is not None
