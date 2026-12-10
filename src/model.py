"""Simulated resources and the discrete-event allocation model.

Three parts:
1. layout()   places every MIMIC-IV Demo admission on one shared simulated timeline.
2. size_resources() / roster() / equipment counts generate the simulated beds,
   nurse shifts and equipment, using the stated rules in config.py.
3. simulate() replays the patient pathways against those resources under a
   chosen allocation policy and records every request, placement and hourly census.

Everything produced here is SIMULATED and is labelled as such in the warehouse.
"""
from __future__ import annotations

import heapq
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config as C  # noqa: E402

EQUIP_COL = {"Ventilator": "needs_ventilator", "Cardiac monitor": "needs_monitor", "Infusion pump": "needs_pump"}


# ====================================================================== timeline
def layout(admissions: pd.DataFrame, seed: int, demand_factor: float = 1.0) -> pd.DataFrame:
    """Return one row per simulated admission with an arrival time in hours from the timeline start.

    Rules: each admission is treated as a separate episode. It keeps its recorded time
    of day and pathway, and its day is drawn at random within the window.
    A demand factor above 1 adds extra admissions drawn at random (with replacement)
    from the real ones, labelled as surge copies.
    """
    rng = np.random.default_rng(seed)
    rows = []
    adm = admissions.sort_values("hadm_id").reset_index(drop=True)
    days = rng.integers(0, C.WINDOW_DAYS, len(adm))
    for r, d in zip(adm.itertuples(index=False), days):
        rows.append({"sim_id": f"A{r.hadm_id}", "hadm_id": r.hadm_id, "subject_id": r.subject_id,
                     "arrival_h": float(d * 24 + r.arrival_hour_of_day), "is_surge_copy": False})
    n_extra = int(round((demand_factor - 1.0) * len(adm)))
    if n_extra > 0:
        pick = rng.integers(0, len(adm), n_extra)
        days = rng.integers(0, C.WINDOW_DAYS, n_extra)
        for k, (i, d) in enumerate(zip(pick, days)):
            r = adm.iloc[i]
            rows.append({"sim_id": f"S{k:04d}-{r.hadm_id}", "hadm_id": int(r.hadm_id), "subject_id": -1,
                         "arrival_h": float(d * 24 + r.arrival_hour_of_day), "is_surge_copy": True})
    out = pd.DataFrame(rows)
    out = out.sort_values("arrival_h").reset_index(drop=True)
    return out


def pathways(steps: pd.DataFrame) -> dict[int, list[dict]]:
    cols = ["unit", "is_bedded", "duration_h", "needs_ventilator", "needs_monitor", "needs_pump", "priority_class"]
    return {h: g.sort_values("step")[cols].to_dict("records") for h, g in steps.groupby("hadm_id")}


# ====================================================================== resources
def unconstrained_census(lay: pd.DataFrame, paths: dict) -> pd.DataFrame:
    """Hourly count of patients in each bedded unit if every request were met at once."""
    horizon = int(C.WINDOW_DAYS * 24 + 24 * 30)
    units = C.BEDDED_UNITS
    occ = {u: np.zeros(horizon + 1) for u in units}
    equip = {e: np.zeros(horizon + 1) for e in EQUIP_COL}
    for r in lay.itertuples(index=False):
        t = r.arrival_h
        for st in paths[r.hadm_id]:
            a, b = int(math.floor(t)), int(math.ceil(t + st["duration_h"]))
            b = min(b, horizon)
            if st["is_bedded"]:
                occ[st["unit"]][a:b] += 1
                for e, col in EQUIP_COL.items():
                    if st[col]:
                        equip[e][a:b] += 1
            t += st["duration_h"]
    df = pd.DataFrame({**occ, **equip})
    df.index.name = "hour"
    return df


def size_resources(admissions: pd.DataFrame, steps: pd.DataFrame, seed: int = C.BASE_SEED) -> dict:
    """Size beds, nurses and equipment from the base layout's unconstrained demand."""
    cen = unconstrained_census(layout(admissions, seed), pathways(steps))
    lo, hi = C.WARMUP_DAYS * 24, C.WINDOW_DAYS * 24
    window = cen.iloc[lo:hi]
    q = C.CAPACITY_PERCENTILE
    beds = {u: max(2, int(math.ceil(np.percentile(window[u], q)))) for u in C.BEDDED_UNITS}
    nurses = {u: max(1, int(math.ceil(beds[u] / C.NURSE_RATIO[u]))) for u in C.BEDDED_UNITS}
    equipment = {e: max(1, int(math.ceil(np.percentile(window[e], q)))) for e in EQUIP_COL}
    return {"beds": beds, "day_nurses": nurses, "equipment": equipment, "census": cen}


def scale_resources(base: dict, scenario: dict) -> dict:
    return {
        "beds": {u: max(1, int(round(v * scenario["bed_factor"]))) for u, v in base["beds"].items()},
        "day_nurses": {u: max(1, int(round(v * scenario["staff_factor"]))) for u, v in base["day_nurses"].items()},
        "equipment": {e: max(1, int(round(v * scenario["equipment_factor"]))) for e, v in base["equipment"].items()},
    }


def roster(day_nurses: dict, seed: int, n_shifts: int) -> pd.DataFrame:
    """Nurse roster for every 12-hour shift: rostered, absent and available nurses per unit."""
    rng = np.random.default_rng(seed + 7919)
    rows = []
    for s in range(n_shifts):
        start_h = C.DAY_SHIFT[0] - 12 + 12 * s if s else 0       # shift 0 covers 00:00-07:00 (night)
        is_day = (s % 2 == 1)
        for u, n in day_nurses.items():
            rost = n if is_day else max(1, int(math.ceil(n * C.NIGHT_STAFF_FACTOR[u])))
            absent = int(rng.binomial(rost, C.ABSENCE_RATE))
            rows.append({"shift_no": s, "shift": "Day" if is_day else "Night", "start_h": float(start_h),
                         "end_h": float(C.DAY_SHIFT[0] + 12 * s), "unit": u, "rostered": rost,
                         "absent": absent, "available": max(rost - absent, 0)})
    return pd.DataFrame(rows)


def shift_index(t: float) -> int:
    """Shift 0 runs 00:00-07:00 on day 0, then shifts change at 07:00 and 19:00."""
    return 0 if t < C.DAY_SHIFT[0] else int((t - C.DAY_SHIFT[0]) // 12) + 1


# ====================================================================== simulation
@dataclass(order=True)
class _Ev:
    t: float
    k: int
    kind: str = field(compare=False)
    data: tuple = field(compare=False, default=())


@dataclass
class Request:
    rid: int
    sim_id: str
    hadm_id: int
    step: int
    unit: str
    priority_class: int
    ready_h: float
    needs: tuple
    placed_h: float | None = None
    from_unit: str = "Emergency Department"
    diverted_h: float | None = None


def simulate(lay: pd.DataFrame, paths: dict, resources: dict, rost: pd.DataFrame, policy: str,
             record_events: bool = False, max_days_after: int = 30) -> dict:
    beds_cap = dict(resources["beds"])
    equip_cap = dict(resources["equipment"])
    nurse_av = {(r.shift_no, r.unit): r.available for r in rost.itertuples(index=False)}
    ratio = C.NURSE_RATIO
    end_h = (C.WINDOW_DAYS + max_days_after) * 24

    beds_used = {u: 0 for u in C.BEDDED_UNITS}
    equip_used = {e: 0 for e in EQUIP_COL}
    holding: dict[str, tuple] = {}        # sim_id -> (unit, needs) currently held
    queue: list[Request] = []
    requests: list[Request] = []
    events_log = []
    heap: list[_Ev] = []
    k = 0

    def push(t, kind, data=()):
        nonlocal k
        heapq.heappush(heap, _Ev(t, k, kind, data)); k += 1

    def nurse_cap(u, t):
        return nurse_av.get((shift_index(t), u), 0) * ratio[u]

    def log(t, kind, sim_id, unit, detail=""):
        if record_events:
            events_log.append((t, kind, sim_id, unit, detail))

    def release(sim_id):
        if sim_id in holding:
            u, needs = holding.pop(sim_id)
            beds_used[u] -= 1
            for e, n in zip(EQUIP_COL, needs):
                equip_used[e] -= n

    def fits(req, t):
        u = req.unit
        if beds_used[u] >= beds_cap[u] or beds_used[u] >= nurse_cap(u, t):
            return False
        return all(equip_used[e] + n <= equip_cap[e] for e, n in zip(EQUIP_COL, req.needs))

    def allocate(t):
        if not queue:
            return
        if policy == "FCFS":
            queue.sort(key=lambda r: (r.ready_h, r.rid))
        else:
            queue.sort(key=lambda r: (r.priority_class, r.ready_h, r.rid))
        placed = []
        for req in queue:
            if fits(req, t):
                release(req.sim_id)                    # leave the previous bed only when the new one is ready
                beds_used[req.unit] += 1
                for e, n in zip(EQUIP_COL, req.needs):
                    equip_used[e] += n
                holding[req.sim_id] = (req.unit, req.needs)
                req.placed_h = t
                placed.append(req)
                log(t, "placed", req.sim_id, req.unit, f"waited {t - req.ready_h:.1f} h; class {req.priority_class}")
                push(t + paths[req.hadm_id][req.step]["duration_h"], "step_end", (req.sim_id, req.hadm_id, req.step))
        for req in placed:
            queue.remove(req)

    def start_step(t, sim_id, hadm, step):
        path = paths[hadm]
        if step >= len(path):                          # pathway finished: discharge
            release(sim_id)
            log(t, "discharged", sim_id, "", "")
            return
        st = path[step]
        if not st["is_bedded"]:                        # ED, discharge lounge: time passes, no bed needed here
            if step > 0:
                release(sim_id)
            log(t, "moved", sim_id, st["unit"], "no bed needed")
            push(t + st["duration_h"], "step_end", (sim_id, hadm, step))
            return
        needs = tuple(int(bool(st[EQUIP_COL[e]])) for e in EQUIP_COL)
        prev = holding.get(sim_id, ("Emergency Department",))[0]
        pclass = 2 if (prev == "Intensive Care" and st["unit"] != "Intensive Care") else st["priority_class"]
        req = Request(len(requests), sim_id, hadm, step, st["unit"], pclass, t, needs, from_unit=prev)
        requests.append(req)
        queue.append(req)
        log(t, "request", sim_id, st["unit"], f"class {pclass}; from {prev}")
        if C.DIVERT_NEW_ADMISSIONS and sim_id not in holding:
            push(t + C.UNMET_THRESHOLD_H, "divert_check", (req.rid,))

    for r in lay.itertuples(index=False):
        push(r.arrival_h, "arrive", (r.sim_id, r.hadm_id))
    n_shifts = rost.shift_no.max() + 1
    for s in range(1, n_shifts):
        push(C.DAY_SHIFT[0] + 12 * (s - 1), "shift", (s,))
    for h in range(0, end_h + 1):
        push(float(h), "snapshot", (h,))

    census = []
    while heap:
        ev = heapq.heappop(heap)
        t = ev.t
        if t > end_h:
            break
        if ev.kind == "arrive":
            log(t, "arrived", ev.data[0], "Emergency Department", "")
            start_step(t, ev.data[0], ev.data[1], 0)
        elif ev.kind == "step_end":
            start_step(t, ev.data[0], ev.data[1], ev.data[2] + 1)
        elif ev.kind == "divert_check":
            req = requests[ev.data[0]]
            if req.placed_h is None and req in queue:
                queue.remove(req)
                req.diverted_h = t
                log(t, "diverted", req.sim_id, req.unit, f"not placed within {C.UNMET_THRESHOLD_H} h")
        elif ev.kind == "shift":
            log(t, "shift change", "", "", f"shift {ev.data[0]}")
        elif ev.kind == "snapshot":
            h = ev.data[0]
            for u in C.BEDDED_UNITS:
                census.append({"hour": h, "unit": u, "beds_capacity": beds_cap[u], "beds_occupied": beds_used[u],
                               "nurse_capacity": nurse_cap(u, t), "nurses_available": nurse_av.get((shift_index(t), u), 0),
                               "waiting": sum(1 for q in queue if q.unit == u),
                               "longest_wait_h": max([t - q.ready_h for q in queue if q.unit == u], default=0.0)})
            for e in EQUIP_COL:
                census.append({"hour": h, "unit": e, "beds_capacity": equip_cap[e], "beds_occupied": equip_used[e],
                               "nurse_capacity": None, "nurses_available": None, "waiting": None, "longest_wait_h": None})
        # allocate after every event at this time point
        if not heap or heap[0].t > t:
            allocate(t)

    req_df = pd.DataFrame([{
        "request_id": r.rid, "sim_id": r.sim_id, "hadm_id": r.hadm_id, "step": r.step + 1, "unit": r.unit,
        "from_unit": r.from_unit, "priority_class": r.priority_class, "ready_h": r.ready_h, "placed_h": r.placed_h,
        "needs_ventilator": r.needs[0], "needs_monitor": r.needs[1], "needs_pump": r.needs[2],
        "diverted_h": r.diverted_h,
    } for r in requests])
    req_df["placed"] = req_df.placed_h.notna()
    req_df["diverted"] = req_df.diverted_h.notna()
    req_df["wait_h"] = req_df.placed_h.fillna(req_df.diverted_h).fillna(end_h) - req_df.ready_h
    cen = pd.DataFrame(census)
    ev = pd.DataFrame(events_log, columns=["t_h", "event", "sim_id", "unit", "detail"]) if record_events else None
    return {"requests": req_df, "census": cen, "events": ev}


# ====================================================================== metrics
def summarise(res: dict) -> dict:
    lo, hi = C.WARMUP_DAYS * 24, C.WINDOW_DAYS * 24
    r = res["requests"]
    r = r[(r.ready_h >= lo) & (r.ready_h < hi)]
    c = res["census"]
    c = c[(c.hour >= lo) & (c.hour < hi)]
    beds = c[c.unit.isin(C.BEDDED_UNITS)]
    eq = c[c.unit.isin(EQUIP_COL)]
    unmet = (~r.placed) | (r.wait_h > C.UNMET_THRESHOLD_H)
    out = {
        "n_requests": len(r),
        "mean_wait_h": r.wait_h.mean(),
        "median_wait_h": r.wait_h.median(),
        "p90_wait_h": r.wait_h.quantile(0.9),
        "diverted": int(r.diverted.sum()),
        "share_delayed": (r.wait_h > C.DELAY_THRESHOLD_H).mean(),
        "unmet_demand": int(unmet.sum()),
        "unmet_share": unmet.mean(),
        "bed_occupancy": beds.beds_occupied.sum() / beds.beds_capacity.sum(),
        "nurse_load": beds.beds_occupied.sum() / max(beds.nurse_capacity.sum(), 1),
        "equipment_use": eq.beds_occupied.sum() / eq.beds_capacity.sum(),
    }
    for pc in (1, 2, 3, 4):
        rr = r[r.priority_class == pc]
        out[f"mean_wait_h_class{pc}"] = rr.wait_h.mean() if len(rr) else np.nan
    for u in C.BEDDED_UNITS:
        rr = r[r.unit == u]
        out[f"mean_wait_h_{u}"] = rr.wait_h.mean() if len(rr) else np.nan
        cc = beds[beds.unit == u]
        out[f"occupancy_{u}"] = cc.beds_occupied.sum() / cc.beds_capacity.sum()
    return out
