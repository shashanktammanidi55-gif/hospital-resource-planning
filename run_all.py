"""Rebuild the whole prototype from the raw MIMIC-IV Demo files.

    python run_all.py            # ETL + simulated resources + all simulation runs + update-delay test
    python run_all.py --quick    # skip the 3-minute update-delay test
"""
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C  # noqa: E402
import etl  # noqa: E402
import run_experiments  # noqa: E402

t0 = time.time()
C.WAREHOUSE.parent.mkdir(parents=True, exist_ok=True)
if C.WAREHOUSE.exists():
    C.WAREHOUSE.unlink()
with sqlite3.connect(C.WAREHOUSE) as con:
    con.execute("pragma journal_mode=WAL")
    print("1/3 ETL and quality checks ...", flush=True)
    res = etl.run(con)
    print(f"    {len(res['admissions'])} admissions, {len(res['pathway'])} pathway steps, "
          f"{(res['checks'].result == 'PASS').sum()}/{len(res['checks'])} checks passed", flush=True)
    print("2/3 Simulated resources and simulation runs ...", flush=True)
    summ = run_experiments.run(con)
    C.OUTPUTS.mkdir(exist_ok=True)
    summ.to_csv(C.OUTPUTS / "simulation_run_summary.csv", index=False)
if "--quick" not in sys.argv:
    import measure_update_delay
    print("3/3 Update-delay test (about 3 minutes) ...", flush=True)
    measure_update_delay.run()
print(f"Done in {time.time() - t0:.0f} s. Start the dashboard with:  streamlit run app/main.py")
