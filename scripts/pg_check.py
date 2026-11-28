"""Run the migration and the whole suite against a real PostgreSQL 16 server.

The default test run uses in-memory SQLite so it needs no external service. This
script proves the same code and the same tests also pass on the target dialect:
it starts an embedded PostgreSQL 16 cluster (pgserver, a local binary bundle -
nothing leaves the machine), runs ``alembic upgrade head`` against it, then runs
pytest with TEST_DATABASE_URL pointing at that server and writes the output to
reports/postgres-check.txt.

Usage: python scripts/pg_check.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "reports" / "postgres-check.txt"


def run(cmd: list[str], env: dict, capture: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, env=env, capture_output=capture, text=True)


def main() -> int:
    import pgserver

    pgdata = Path(tempfile.gettempdir()) / "clawhunt-2342-pg"
    if pgdata.exists():
        shutil.rmtree(pgdata, ignore_errors=True)
    pgdata.mkdir(parents=True, exist_ok=True)

    lines: list[str] = []
    started = time.time()
    server = pgserver.get_server(pgdata)
    try:
        uri = server.get_uri()
        version = server.psql("select version();").strip().splitlines()[2].strip()
        lines.append("### PostgreSQL verification")
        lines.append("### generated: " + time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        lines.append("### server: " + version)
        lines.append("### uri: " + uri)
        lines.append("")

        db_name = "commission_pg_check"
        server.psql(f'DROP DATABASE IF EXISTS {db_name};')
        server.psql(f'CREATE DATABASE {db_name};')
        # pgserver hands back a plain postgresql:// URI; name the psycopg 3
        # driver explicitly so SQLAlchemy does not look for psycopg2.
        db_url = uri.rsplit("/", 1)[0] + "/" + db_name
        db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
        env = dict(os.environ)
        env["DATABASE_URL"] = db_url
        env["TEST_DATABASE_URL"] = db_url
        env["PYTHONIOENCODING"] = "utf-8"

        lines.append("### command: DATABASE_URL=<pg> python -m alembic upgrade head")
        up = run([sys.executable, "-m", "alembic", "upgrade", "head"], env)
        lines.append((up.stdout + up.stderr).strip())
        lines.append(f"### exit_code={up.returncode}")
        lines.append("")

        lines.append("### command: DATABASE_URL=<pg> python -m alembic current")
        cur = run([sys.executable, "-m", "alembic", "current"], env)
        lines.append((cur.stdout + cur.stderr).strip())
        lines.append("")

        lines.append("### tables created")
        tables = server.psql(
            f"\\c {db_name}\n"
            "select tablename from pg_tables where schemaname = 'public' order by 1;"
        )
        lines.append(tables.strip())
        lines.append("")

        lines.append("### command: TEST_DATABASE_URL=<pg> python -m pytest tests -q")
        test = run([sys.executable, "-m", "pytest", "tests", "-q"], env)
        lines.append((test.stdout + test.stderr).strip())
        lines.append(f"### exit_code={test.returncode}")
        lines.append("")

        lines.append(f"### elapsed_seconds={time.time() - started:.1f}")
        REPORT.parent.mkdir(exist_ok=True)
        REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\n".join(lines[-8:]))
        return 0 if test.returncode == 0 and up.returncode == 0 else 1
    finally:
        server.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
