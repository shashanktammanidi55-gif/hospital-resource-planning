"""Generate the simulated resources, run all scenarios and policies, and load the results.

For every scenario and every seed, the same arrival layout and the same nurse
roster are used for both policies (common random numbers), so differences
between FCFS and the priority rule come from the rule alone.
"""
from __future__ import annotations

import math
import sqlite3
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config as C  # noqa: E402
import model as M  # noqa: E402


def n_shifts_needed(max_days_after=30):
    end_h = (C.WINDOW_DAYS + max_days_after) * 24
    return int(math.ceil((end_h - C.DAY_SHIFT[0]) / 12)) + 2


def resource_tables(base: dict, seed: int) -> dict[str, pd.DataFrame]:
    rows_b, rows_e = [], []
    for scen, p in C.SCENARIOS.items():
        sc = M.scale_resources(base, p)
        for u in C.BEDDED_UNITS:
            rows_b.append({"scenario": scen, "unit": u, "beds": sc["beds"][u], "day_nurses_rostered": sc["day_nurses"][u],
                           "night_nurses_rostered": max(1, math.ceil(sc["day_nurses"][u] * C.NIGHT_STAFF_FACTOR[u])),
                           "nurse_ratio": C.NURSE_RATIO[u], "data_origin": "SIMULATED"})
        for e, n in sc["equipment"].items():
            for i in range(1, n + 1):
                rows_e.append({"scenario": scen, "equipment_id": f"{e[:3].upper()}-{i:02d}", "equipment_type": e,
                               "pool": "Hospital-wide shared pool", "data_origin": "SIMULATED"})
    ros = M.roster(base["day_nurses"], seed, n_shifts_needed())
    ros["scenario"] = "Normal"
    ros["data_origin"] = "SIMULATED"
    return {"fact_bed_capacity": pd.DataFrame(rows_b), "fact_equipment": pd.DataFrame(rows_e), "fact_staff_roster": ros}


def run(con: sqlite3.Connection, n_runs: int = C.N_RUNS, verbose=True) -> pd.DataFrame:
    adm = pd.read_sql("select * from fact_admission", con)
    steps = pd.read_sql("select * from fact_pathway_step", con)
    for c in ["is_bedded", "needs_ventilator", "needs_monitor", "needs_pump"]:
        steps[c] = steps[c].astype(bool)
    paths = M.pathways(steps)
    base = M.size_resources(adm, steps)

    for name, df in resource_tables(base, C.BASE_SEED).items():
        df.to_sql(name, con, if_exists="replace", index=False)
    base["census"].reset_index().to_sql("fact_unconstrained_census", con, if_exists="replace", index=False)
    pd.DataFrame([{"scenario": k, **v} for k, v in C.SCENARIOS.items()]).to_sql("dim_scenario", con, if_exists="replace", index=False)
    pd.DataFrame([{"policy": k, "description": v} for k, v in C.POLICIES.items()]).to_sql("dim_policy", con, if_exists="replace", index=False)

    summaries, all_req, demo_census, demo_events, demo_layouts = [], [], [], [], []
    t0 = time.time()
    for scen, p in C.SCENARIOS.items():
        res_s = M.scale_resources(base, p)
        for i in range(n_runs):
            seed = C.BASE_SEED + i
            lay = M.layout(adm, seed, p["demand_factor"])
            ros = M.roster(res_s["day_nurses"], seed, n_shifts_needed())
            for pol in C.POLICIES:
                demo = (i == 0)
                out = M.simulate(lay, paths, res_s, ros, pol, record_events=demo)
                run_id = f"{scen}|{pol}|{seed}"
                s = M.summarise(out)
                summaries.append({"run_id": run_id, "scenario": scen, "policy": pol, "seed": seed, **s})
                r = out["requests"]; r.insert(0, "run_id", run_id); all_req.append(r)
                if demo:
                    c = out["census"]; c.insert(0, "run_id", run_id); c.insert(1, "scenario", scen); c.insert(2, "policy", pol)
                    demo_census.append(c)
                    e = out["events"]; e.insert(0, "run_id", run_id); e.insert(1, "scenario", scen); e.insert(2, "policy", pol)
                    demo_events.append(e)
            if i == 0:
                l2 = lay.copy(); l2.insert(0, "scenario", scen); demo_layouts.append(l2)
        if verbose:
            print(f"{scen}: {n_runs} seeds x {len(C.POLICIES)} policies done ({time.time() - t0:.0f}s)", flush=True)

    summ = pd.DataFrame(summaries)
    summ["data_origin"] = "SIMULATED"
    summ.to_sql("fact_sim_run_summary", con, if_exists="replace", index=False)
    pd.concat(all_req).to_sql("fact_sim_request", con, if_exists="replace", index=False)
    pd.concat(demo_census).to_sql("fact_sim_census_hourly", con, if_exists="replace", index=False)
    pd.concat(demo_events).to_sql("fact_sim_event", con, if_exists="replace", index=False)
    pd.concat(demo_layouts).to_sql("fact_sim_arrival", con, if_exists="replace", index=False)
    con.execute("create index if not exists ix_req_run on fact_sim_request(run_id)")
    con.execute("create index if not exists ix_cen_run on fact_sim_census_hourly(scenario, policy, hour)")
    con.execute("create index if not exists ix_ev_run on fact_sim_event(scenario, policy, t_h)")
    return summ


if __name__ == "__main__":
    with sqlite3.connect(C.WAREHOUSE) as con:
        summ = run(con)
    cols = ["mean_wait_h", "median_wait_h", "p90_wait_h", "share_delayed", "diverted", "unmet_demand", "bed_occupancy", "nurse_load", "equipment_use",
            "mean_wait_h_class1", "mean_wait_h_class2", "mean_wait_h_class3", "mean_wait_h_class4"]
    print(summ.groupby(["scenario", "policy"])[cols].mean().round(2).to_string())
