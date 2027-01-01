"""Database access. SQLite by default, Azure SQL Database when AZURE_SQL_SERVER is set.

Azure sign-in uses a short-lived Microsoft Entra token. There is no password to store, and
the connection refuses to run without encryption and certificate validation.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import subprocess
import time
import uuid

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, event, insert, inspect, text, update
from sqlalchemy.engine import URL, Engine
from sqlalchemy.exc import DBAPIError

from .common import ROOT
from .quality import Check
from .schema import DATA_TABLES, metadata, pipeline_run, quality_result

VIEWS = ROOT / "sql" / "views.sql"


def _azure_engine(server: str, database: str) -> Engine:
    if not re.fullmatch(r"[a-z0-9-]+\.database\.windows\.net", server):
        raise ValueError("AZURE_SQL_SERVER must look like myserver.database.windows.net")
    # ActiveDirectoryDefault picks up the current "az login", or a managed identity inside Azure.
    url = URL.create("mssql+mssqlpython", host=server, port=1433, database=database, query={
        "authentication": "ActiveDirectoryDefault", "Encrypt": "yes", "TrustServerCertificate": "no"})
    return wake(create_engine(url, pool_pre_ping=True))


def wake(engine: Engine, tries: int = 6, pause: float = 15) -> Engine:
    """The free tier pauses after 15 idle minutes and refuses connections while it restarts."""
    for attempt in range(tries):
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return engine
        except DBAPIError as error:
            if attempt == tries - 1 or not re.search(r"40613|not currently available|timeout|timed out", str(error), re.I):
                raise
            time.sleep(pause)


def get_engine(path=None) -> Engine:
    server = os.environ.get("AZURE_SQL_SERVER")
    if server and path is None:
        return _azure_engine(server, os.environ["AZURE_SQL_DATABASE"])
    path = path or ROOT / "data" / "review.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(engine, "connect")
    def _foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys = ON")
    return engine


def view_statements() -> list[str]:
    body = re.sub(r"--[^\n]*", "", VIEWS.read_text())
    return [s.strip() for s in body.split(";") if s.strip()]


def init_db(engine: Engine) -> None:
    """Create tables and views. In Azure this needs the admin, not the pipeline's identity."""
    found = inspect(engine)
    stale = [t for t in DATA_TABLES if found.has_table(t.name)
             and {c["name"] for c in found.get_columns(t.name)} != {c.name for c in t.columns}]
    if stale:       # the design changed: rebuild the data tables and keep the run history
        metadata.drop_all(engine, tables=DATA_TABLES)
    metadata.create_all(engine)
    with engine.begin() as connection:
        for statement in view_statements():
            connection.execute(text(statement))


def fingerprint(tables: dict[str, pd.DataFrame]) -> str:
    """Hash of the loaded content. Two runs on the same source data give the same value."""
    digest = hashlib.sha256()
    for name in sorted(tables):
        digest.update(name.encode())
        digest.update(tables[name].to_csv(index=False, float_format="%.6f").encode())
    return digest.hexdigest()


def _records(frame: pd.DataFrame) -> list[dict]:
    clean = frame.astype(object).where(frame.notna(), None)
    return [{k: v.item() if isinstance(v, np.generic) else v for k, v in row.items()}
            for row in clean.to_dict("records")]


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _code_version() -> str:
    done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else "uncommitted"


def load(engine: Engine, tables: dict[str, pd.DataFrame], checks: list[Check]) -> str:
    """Log the run, then swap every table in ONE transaction. Re-running is always safe."""
    run_id = str(uuid.uuid4())
    ok = all(c.passed for c in checks if c.severity == "error")
    with engine.begin() as connection:       # the audit record survives even if the load fails
        connection.execute(insert(pipeline_run), dict(
            run_id=run_id, started_at=_now(), status="running" if ok else "rejected",
            code_version=_code_version(), source_fingerprint=fingerprint(tables)))
        connection.execute(insert(quality_result), [
            dict(run_id=run_id, check_name=c.check_name, severity=c.severity,
                 passed=int(c.passed), detail=c.detail) for c in checks])
    if not ok:
        return run_id
    try:
        with engine.begin() as connection:
            for table in reversed(DATA_TABLES):
                connection.execute(table.delete())
            total = 0
            for table in DATA_TABLES:
                rows = _records(tables[table.name])
                for start in range(0, len(rows), 5000):
                    connection.execute(insert(table), rows[start:start + 5000])
                total += len(rows)
            connection.execute(update(pipeline_run).where(pipeline_run.c.run_id == run_id).values(
                status="succeeded", finished_at=_now(), rows_loaded=total))
    except Exception:
        with engine.begin() as connection:
            connection.execute(update(pipeline_run).where(pipeline_run.c.run_id == run_id).values(
                status="failed", finished_at=_now()))
        raise
    return run_id


def query(engine: Engine, sql: str, **params) -> pd.DataFrame:
    """Read-only helper. Values are always bound parameters, never pasted into the SQL."""
    with engine.connect() as connection:
        return pd.read_sql(text(sql), connection, params=params)
