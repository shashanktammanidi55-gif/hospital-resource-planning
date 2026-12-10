"""Automated test of the dashboard update delay (objective O3).

A writer thread inserts one simulated hour about once a second into the live_feed
table, as the dashboard's live replay does. The gap between writes is drawn at random
(0.5-1.5 s) so that writes do not fall into step with the reader's polling. A reader polls the warehouse at a fixed
refresh interval, and each time it sees a new hour it runs the same state query
the dashboard uses. The delay is the time from the write to the end of that query.
"""
from __future__ import annotations

import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config as C  # noqa: E402

DDL = ("create table if not exists live_feed (session_id text, seq integer, scenario text, policy text, "
       "sim_hour integer, written_at real)")


def writer(sid, n, interval, stop, seed=1):
    rng = np.random.default_rng(seed)
    con = sqlite3.connect(C.WAREHOUSE, timeout=10)
    h = C.WARMUP_DAYS * 24
    for seq in range(n):
        if stop.is_set():
            break
        con.execute("insert into live_feed values (?,?,?,?,?,?)", (sid, seq, "Normal", "Priority rule", h + seq, time.time()))
        con.commit()
        time.sleep(rng.uniform(0.5 * interval, 1.5 * interval))
    con.close()


def reader(sid, n, refresh, out):
    con = sqlite3.connect(f"file:{C.WAREHOUSE.as_posix()}?mode=ro", uri=True, timeout=10)
    seen = -1
    deadline = time.time() + n * 1.0 + 10
    while len(out) < n and time.time() < deadline:
        row = con.execute("select seq, sim_hour, written_at from live_feed where session_id=? order by seq desc limit 1",
                          (sid,)).fetchone()
        if row and row[0] > seen:
            seq, hour, written = row
            con.execute("select * from fact_sim_census_hourly where scenario='Normal' and policy='Priority rule' "
                        "and hour=?", (hour,)).fetchall()
            done = time.time()
            for s in range(seen + 1, seq + 1):       # rows skipped between polls are shown at the same refresh
                w = con.execute("select written_at from live_feed where session_id=? and seq=?", (sid, s)).fetchone()[0]
                out.append({"seq": s, "sim_hour": hour, "written_at": w, "displayed_at": done, "delay_ms": (done - w) * 1000})
            seen = seq
        time.sleep(refresh)
    con.close()


def run(n_events=80, refreshes=(0.5, 1.0, 2.0), write_interval=1.0):
    con = sqlite3.connect(C.WAREHOUSE)
    con.execute("pragma journal_mode=WAL")
    con.execute(DDL)
    con.commit()
    rows = []
    for refresh in refreshes:
        sid = "test-" + uuid.uuid4().hex[:8]
        out, stop = [], threading.Event()
        w = threading.Thread(target=writer, args=(sid, n_events, write_interval, stop))
        r = threading.Thread(target=reader, args=(sid, n_events, refresh, out))
        r.start(); w.start(); w.join(); r.join(); stop.set()
        d = pd.DataFrame(out)
        d["refresh_s"] = refresh
        rows.append(d)
        print(f"refresh {refresh}s: mean {d.delay_ms.mean():.0f} ms, p95 {d.delay_ms.quantile(.95):.0f} ms", flush=True)
    res = pd.concat(rows)
    res.to_sql("fact_update_delay_test", con, if_exists="replace", index=False)
    con.execute("delete from live_feed where session_id like 'test-%'")
    con.commit()
    con.close()
    return res


if __name__ == "__main__":
    run()
