"""Inspect both offline distributions and smoke an installed wheel in isolation."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest
from digiquant.data.store.d1_schema import schema_digest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


def test_archives_and_installed_exports(tmp_path):
    # Build from a copy so setuptools egg-info stays out of the checkout.
    # --skip-dependency-check is the build frontend's probe for the wheel
    # module. The module is not installed here or on the Linux runner.
    # The assertions below still require the produced archives.
    package = tmp_path / "package"
    shutil.copytree(
        ROOT / "digiquant",
        package,
        ignore=shutil.ignore_patterns("*.egg-info", "build", "dist", "__pycache__", ".agent-tmp"),
    )
    dist = tmp_path / "dist"
    built = subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--no-isolation",
            "--skip-dependency-check",
            "--outdir",
            str(dist),
            str(package),
        ],
        cwd=tmp_path,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
        capture_output=True,
        text=True,
    )
    assert built.returncode == 0, built.stderr
    wheels = list(dist.glob("digiquant-*.whl"))
    sources = list(dist.glob("digiquant-*.tar.gz"))
    assert len(wheels) == len(sources) == 1, built.stderr
    with zipfile.ZipFile(wheels[0]) as archive:
        sql = archive.read("digiquant/data/store/d1_schema.sql")
    with tarfile.open(sources[0]) as archive:
        members = [m for m in archive.getmembers() if m.name.endswith("/data/store/d1_schema.sql")]
        assert len(members) == 1
        assert archive.extractfile(members[0]).read() == sql
    assert hashlib.sha256(sql).hexdigest() == schema_digest()
    installed = tmp_path / "installed"
    environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    environment.pop("PYTHONPATH", None)
    install = subprocess.run(
        [
            shutil.which("uv"),
            "pip",
            "install",
            "--python",
            sys.executable,
            "--offline",
            "--no-deps",
            "--target",
            str(installed),
            str(wheels[0]),
        ],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
    )
    assert install.returncode == 0, install.stderr
    # -I ignores PYTHONPATH/cwd. Remove editable path entries before importing.
    script = """
import sys, json
from pathlib import Path
sys.path[:] = [sys.argv[1]] + [p for p in sys.path if not p.endswith('/digiquant/src')]
from digiquant.data.store import (D1MetadataClient, SQLExecutor, BoundStatement, D1Executor,
                                 SQLiteExecutor, build_persistence, PersistenceBundle)
from digiquant.ops.d1_checkpointer import D1CheckpointSaver
from digiquant.ops.checkpoint_resume import resume_graph
import digiquant.data.store as package
from digiquant.data.store.d1_schema import schema_digest, schema_sql
assert Path(package.__file__).is_relative_to(Path(sys.argv[1]))
assert 'CREATE TABLE documents' in schema_sql()
print(json.dumps({'digest': schema_digest(), 'file': package.__file__}))
"""
    smoke = subprocess.run(
        [sys.executable, "-I", "-c", script, str(installed)],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
    )
    assert smoke.returncode == 0, smoke.stderr
    assert json.loads(smoke.stdout)["digest"] == schema_digest()
