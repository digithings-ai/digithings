"""Explicitly loaded test-only backend fixtures."""

from __future__ import annotations

import os
import shutil
import sqlite3
from pathlib import Path

import pytest


def resolve_wrangler_runtime(root: Path) -> Path | None:
    """The Wrangler binary for the local D1 fixture: repo-relative, then PATH.

    Never a personal absolute path. ``root`` is the repository root (the
    monorepo layout installs Wrangler into ``node_modules/.bin``).
    """
    candidate = root / "node_modules" / ".bin" / "wrangler"
    if candidate.is_file():
        return candidate
    found = shutil.which("wrangler")
    return Path(found) if found else None


def sql_statements(script):
    """Keep trigger bodies intact; semicolons inside SQL are not separators."""
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            yield pending
            pending = ""
    if pending.strip():
        raise ValueError("incomplete schema statement")


@pytest.fixture(params=["sqlite", "d1"] if os.environ.get("D1_LOCAL_TEST") == "1" else ["sqlite"])
def sql_backend(request):
    if request.param == "d1":
        yield request.getfixturevalue("local_d1_backend")
        return
    connections = []

    def factory(api):
        connection = sqlite3.connect(":memory:")
        connections.append(connection)
        return api.SQLiteExecutor(connection)

    yield factory
    for connection in connections:
        connection.close()


@pytest.fixture(scope="session")
def local_d1_client():
    """Own exactly one loopback-only Wrangler process group and synthetic store."""
    import signal
    import socket
    import subprocess
    import tempfile
    import time
    from pathlib import Path

    import httpx

    root = Path(__file__).resolve().parents[3]
    fixtures = Path(__file__).resolve().parent / "fixtures"
    runtime = resolve_wrangler_runtime(root)
    if runtime is None:
        pytest.fail(
            "local D1 prerequisite: no Wrangler binary found "
            "(repo node_modules/.bin/wrangler or on PATH)"
        )
    scratch_root = root / ".agent-tmp/d1-58"
    scratch_root.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="runtime-", dir=scratch_root))
    if not runtime.is_file():
        pytest.fail("local D1 prerequisite: existing Wrangler binary absent")
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    command = [
        str(runtime),
        "dev",
        "--local",
        "--ip",
        "127.0.0.1",
        "--port",
        str(port),
        "--inspector-port",
        "0",
        "--config",
        str(fixtures / "wrangler.d1.toml"),
        "--persist-to",
        str(scratch / "persist"),
    ]
    environment = {
        "PATH": os.environ["PATH"],
        "TMPDIR": str(scratch),
        "XDG_CONFIG_HOME": str(scratch / "config"),
        "WRANGLER_SEND_METRICS": "false",
        "WRANGLER_CHECK_UPDATE": "false",
        "WRANGLER_LOG_PATH": str(scratch / "wrangler-debug.log"),
        "CI": "true",
    }
    # No inherited cloud credentials, account IDs, proxy or Supabase variables.
    log_path = scratch / "console.log"
    lifecycle = scratch_root / "lifecycle.log"
    process = None
    client = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10, trust_env=False)
    try:
        with log_path.open("w") as log:
            process = subprocess.Popen(
                command,
                cwd=root,
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            with lifecycle.open("a") as audit:
                audit.write(f"START pid={process.pid} port={port} scratch={scratch}\n")
            deadline = time.monotonic() + 30
            ready = False
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    response = client.get("/")
                    announced = f"http://127.0.0.1:{port}" in log_path.read_text()
                    if response.status_code == 405 and announced:
                        ready = True
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
            if not ready:
                # Startup contains no queries or user data, only synthetic config.
                pytest.fail(
                    f"local D1 runtime unavailable; exit={process.poll()}; startup={log_path.read_text()[-5000:]}"
                )
            with lifecycle.open("a") as audit:
                audit.write(f"READY pid={process.pid} announced=127.0.0.1:{port}\n")

            yield client
    finally:
        client.close()
        if process is not None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)
            # Kill any descendants left behind by a parent exiting first.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            with socket.socket() as probe:
                probe.settimeout(1)
                closed = probe.connect_ex(("127.0.0.1", port)) != 0
            with lifecycle.open("a") as audit:
                audit.write(
                    f"STOP pid={process.pid} exit={process.returncode} listener_closed={closed}\n"
                )
            assert closed, "test-owned local D1 listener survived teardown"


@pytest.fixture(scope="session")
def local_d1_backend(local_d1_client):
    def factory(api):
        return api.D1Executor(lambda payload: local_d1_client.post("/", json=payload))

    return factory
