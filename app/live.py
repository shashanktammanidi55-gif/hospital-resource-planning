"""Live replay feed.

A background writer thread inserts one row per simulated hour into the
live_feed table of the warehouse, at a chosen speed. The dashboard polls this
table, shows the newest hour and records how long each row took to appear on
screen (the dashboard update delay, objective O3).
"""
from __future__ import annotations

import threading
import time
import uuid

from common import connect

DDL = [
    "create table if not exists live_feed (session_id text, seq integer, scenario text, policy text, "
    "sim_hour integer, written_at real)",
    "create table if not exists ui_update_delay (session_id text, sim_hour integer, written_at real, "
    "displayed_at real, delay_ms real, refresh_s real, source text)",
]


def ensure_tables():
    con = connect(readonly=False)
    for d in DDL:
        con.execute(d)
    con.commit()
    con.close()


class Writer(threading.Thread):
    def __init__(self, session_id, scenario, policy, start_hour, end_hour, hours_per_second):
        super().__init__(daemon=True)
        self.sid, self.scen, self.pol = session_id, scenario, policy
        self.h, self.end = start_hour, end_hour
        self.interval = 1.0 / hours_per_second
        self.stop_flag = threading.Event()

    def run(self):
        con = connect(readonly=False)
        seq = 0
        while not self.stop_flag.is_set() and self.h <= self.end:
            con.execute("insert into live_feed values (?,?,?,?,?,?)",
                        (self.sid, seq, self.scen, self.pol, self.h, time.time()))
            con.commit()
            seq += 1
            self.h += 1
            self.stop_flag.wait(self.interval)
        con.close()


def new_session_id() -> str:
    return uuid.uuid4().hex[:12]


def latest(session_id):
    con = connect(readonly=True)
    row = con.execute("select sim_hour, written_at from live_feed where session_id=? order by seq desc limit 1",
                      (session_id,)).fetchone()
    con.close()
    return row


def record_delay(session_id, sim_hour, written_at, displayed_at, refresh_s, source="dashboard"):
    con = connect(readonly=False)
    con.execute("insert into ui_update_delay values (?,?,?,?,?,?,?)",
                (session_id, sim_hour, written_at, displayed_at, (displayed_at - written_at) * 1000, refresh_s, source))
    con.commit()
    con.close()
