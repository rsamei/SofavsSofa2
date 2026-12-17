"""Run the rule tests: each test builds small made-up tables, runs one pipeline query on them and checks the answer.

Usage: BQ_PROJECT=<project> python tests/run_tests.py [name ...]
  TEST_DATASET  scratch dataset for the made-up tables and the query output (default sofa2_test).

A test is a file tests/cases/<rule>_<case>.py, named after the spec rule and example case it checks (e.g.
s15_e1.py), with:
  TARGET    path of the pipeline SQL file under test, relative to the repository root;
  FIXTURES  {table name: SELECT statement with literal rows}, created as TEST_DATASET.<table name>;
  CHECK     a SELECT over the tables the target builds, returning one row with `passed` (BOOL) and `detail` (STRING).
The target runs with both @UPSTREAM@ and @BUILD@ pointing at TEST_DATASET, so it reads the fixtures in place of the
real tables. Rule logic under test should therefore read only @UPSTREAM@ and @BUILD@ tables, never physionet-data
directly. No patient data is used.
"""
import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEST_DATASET = os.environ.get("TEST_DATASET", "sofa2_test")
sys.path.insert(0, str(ROOT / "pipeline"))
import bq_client as bq  # noqa: E402

# Compared with the configured datasets, not bq's attributes, which an earlier run in this process may have changed.
if TEST_DATASET in (os.environ.get("UPSTREAM_DATASET", "sofa2_upstream"), os.environ.get("BUILD_DATASET", "sofa2_build")):
    sys.exit("TEST_DATASET must differ from the pipeline datasets, or a test would overwrite real tables")
# Set on the module, not through the environment: bq_client may already be imported, and resolve() reads these
# attributes at call time, so every query of a test run goes to the scratch dataset whatever the import order.
bq.UPSTREAM_DATASET = bq.BUILD_DATASET = TEST_DATASET


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for attr in ("TARGET", "FIXTURES", "CHECK"):
        if not hasattr(mod, attr):
            raise ValueError(f"{path.name}: missing {attr}")
    return mod


def run_case(mod):
    for table, select in mod.FIXTURES.items():
        bq.execute(bq.PROJECT, f"CREATE OR REPLACE TABLE `{bq.BUILD}.{table}` AS\n{select}")
    bq.execute(bq.PROJECT, (ROOT / mod.TARGET).read_text(encoding="utf-8"))
    fields, rows, _ = bq.query(bq.PROJECT, mod.CHECK)
    if len(rows) != 1:
        raise ValueError(f"CHECK returned {len(rows)} rows, expected 1")
    row = dict(zip(fields, rows[0]))
    return str(row["passed"]).lower() == "true", row.get("detail")


def main(names):
    cases = sorted((ROOT / "tests" / "cases").glob("*.py"))
    if names:
        cases = [c for c in cases if c.stem in names]
    if not cases:
        print("no tests found")
        return 0
    bq.ensure_dataset(bq.PROJECT, TEST_DATASET)
    failed = 0
    for path in cases:
        try:
            ok, detail = run_case(load(path))
        except (bq.BQError, ValueError) as e:
            ok, detail = False, f"error: {e}"
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {path.stem}" + (f"  ({detail})" if detail else ""))
    print(f"{len(cases) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
