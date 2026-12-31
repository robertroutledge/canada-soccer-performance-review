"""Command line: python -m perfreview run"""
from __future__ import annotations

import argparse
import json
import sys

from . import analysis, db, quality, transform
from .common import RESULTS, load_config


def load(config, engine) -> None:
    tables = transform.build(config)
    checks = quality.run_checks(tables, config)
    for c in checks:
        print(f"{'pass' if c.passed else 'WARN' if c.severity == 'warning' else 'FAIL'}  {c.check_name}: {c.detail}")
    run_id = db.load(engine, tables, checks)
    quality.gate(checks)
    print(f"Loaded run {run_id}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="perfreview")
    parser.add_argument("step", choices=["init-db", "load", "analyse", "report", "run", "verify"],
                        help="run = every step in order, verify = show what the database holds")
    parser.add_argument("--config", default="canada", help="file name in config/, without .yaml")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    if args.step in ("init-db", "run"):
        db.init_db(db.get_engine())
    if args.step in ("load", "run"):
        load(config, db.get_engine())
    if args.step in ("analyse", "run"):
        analysis.run(db.get_engine(), config)
        print("Wrote results/summary.json")
    if args.step in ("report", "run"):
        from . import report
        for path in report.build(json.loads((RESULTS / "summary.json").read_text())):
            print(f"Wrote {path}")
    if args.step == "verify":
        engine = db.get_engine()
        print(f"Database: {engine.dialect.name} at {engine.url.host or 'this computer'}")
        if engine.dialect.name == "mssql":
            print(db.query(engine, "SELECT @@VERSION AS v")["v"][0].splitlines()[0])
        print(db.query(engine, "SELECT * FROM v_last_run").T.to_string(header=False))
        for table in db.DATA_TABLES:
            print(f"{table.name}: {db.query(engine, f'SELECT COUNT(*) AS n FROM {table.name}')['n'][0]:,} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
