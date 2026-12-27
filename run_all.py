"""Rebuild every result from the raw MIMIC-IV Demo files.

    python run_all.py            # ETL, simulated resources, all simulation runs, update-delay test
    python run_all.py --quick    # skip the 4-minute update-delay test

New results are made in a separate folder and replace the earlier ones only when every step has worked.
"""
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C  # noqa: E402
import etl  # noqa: E402
import measure_update_delay  # noqa: E402
import results  # noqa: E402
import run_experiments  # noqa: E402


def build(quick: bool):
    with closing(sqlite3.connect(C.WAREHOUSE)) as con, con:
        con.execute("pragma journal_mode=WAL")
        print("1/3 Loading and checking the data ...", flush=True)
        res = etl.run(con)
        print(f"    {len(res['admissions'])} admissions, {len(res['pathway'])} pathway steps, "
              f"{(res['checks'].result == 'PASS').sum()}/{len(res['checks'])} checks passed", flush=True)
        print("2/3 Running the simulation (about 1 minute) ...", flush=True)
        summ = run_experiments.run(con)
        expected = len(C.SCENARIOS) * len(C.POLICIES) * C.N_RUNS
        if len(summ) != expected:
            raise RuntimeError(f"expected {expected} simulation runs, got {len(summ)}")
        summ.to_csv(results.WORK / results.SUMMARY.name, index=False)
    if not quick:
        print("3/3 Update-delay test (about 4 minutes) ...", flush=True)
        measure_update_delay.run()
    with closing(sqlite3.connect(C.WAREHOUSE)) as con:
        con.execute("pragma wal_checkpoint(truncate)")
        if con.execute("pragma quick_check").fetchone()[0] != "ok":
            raise RuntimeError("the new warehouse file is damaged")


if __name__ == "__main__":
    t0 = time.time()
    results.recover()
    results.WORK.mkdir(parents=True)
    C.WAREHOUSE = results.WORK / results.WAREHOUSE.name
    try:
        build("--quick" in sys.argv)
        results.swap_in()
    except BaseException:
        results.recover()
        raise
    print(f"Finished in {time.time() - t0:.0f} seconds.")
