"""Tests for the ETL, the warehouse and the allocation simulation.

Run with:  python -m pytest -q
"""
import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "src"))
import config as C  # noqa: E402
import etl  # noqa: E402
import model as M  # noqa: E402


# ---------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def built():
    con = sqlite3.connect(":memory:")
    res = etl.run(con)
    res["con"] = con
    steps = res["pathway"].copy()
    res["paths"] = M.pathways(steps)
    res["base"] = M.size_resources(res["admissions"], steps)
    return res


def toy_paths():
    # admission 1: ED 1 h then medical ward 10 h; admission 2: ED 1 h then ICU 5 h then medical ward 5 h
    ed = dict(unit="Emergency Department", is_bedded=False, duration_h=1.0, needs_ventilator=False,
              needs_monitor=False, needs_pump=False, priority_class=4)
    ward = dict(unit="Medical Ward", is_bedded=True, duration_h=10.0, needs_ventilator=False,
                needs_monitor=False, needs_pump=False, priority_class=4)
    icu = dict(unit="Intensive Care", is_bedded=True, duration_h=5.0, needs_ventilator=True,
               needs_monitor=True, needs_pump=True, priority_class=1)
    return {1: [ed, ward], 2: [ed, icu, dict(ward, duration_h=5.0)], 3: [ed, dict(ward, priority_class=3)]}


def toy_resources(ward_beds=1, icu_beds=1):
    return {"beds": {"Intensive Care": icu_beds, "High Dependency": 1, "Medical Ward": ward_beds, "Surgical Ward": 1},
            "day_nurses": {u: 10 for u in C.BEDDED_UNITS},
            "equipment": {"Ventilator": 1, "Cardiac monitor": 2, "Infusion pump": 2}}


def toy_roster(res):
    r = M.roster(res["day_nurses"], 1, 200)
    r["available"] = 10
    return r


# ---------------------------------------------------------------- ETL and warehouse
def test_quality_checks_have_no_unhandled_failures(built):
    dq = built["checks"]
    flagged = dq[dq.result != "PASS"]
    # the only flagged check is the known set of ED visits without an admission
    assert set(flagged.check_name) <= {"Transfers without an admission (ED visits not admitted)"}


def test_keys_unique_and_linked(built):
    a, p, s = built["admissions"], built["patients"], built["pathway"]
    assert a.hadm_id.is_unique and p.subject_id.is_unique
    assert a.subject_id.isin(p.subject_id).all()
    assert s.hadm_id.isin(a.hadm_id).all()
    assert not s.duplicated(["hadm_id", "step"]).any()


def test_pathway_steps_are_in_time_order_and_merged(built):
    s = built["pathway"].sort_values(["hadm_id", "step"])
    assert (s.duration_h >= 0).all()
    assert (s.groupby("hadm_id").offset_h.diff().dropna() >= 0).all()
    same_unit_twice = (s.groupby("hadm_id").unit.shift() == s.unit)
    assert not same_unit_twice.any()


def test_icu_steps_match_icu_stays(built):
    s = built["pathway"]
    assert (s.unit == "Intensive Care").sum() == 140      # 140 ICU stays in MIMIC-IV Demo v2.2


# ---------------------------------------------------------------- simulated resources
def test_layout_is_reproducible_and_inside_window(built):
    a = M.layout(built["admissions"], 11)
    b = M.layout(built["admissions"], 11)
    pd.testing.assert_frame_equal(a, b)
    assert len(a) == len(built["admissions"])                      # every real admission is placed
    assert a.arrival_h.between(0, C.WINDOW_DAYS * 24).all()


def test_surge_adds_admissions(built):
    n0 = len(M.layout(built["admissions"], 3))
    n1 = len(M.layout(built["admissions"], 3, demand_factor=1.4))
    assert n1 > n0 * 1.3


def test_shortage_reduces_resources(built):
    base = built["base"]
    short = M.scale_resources(base, C.SCENARIOS["Resource shortage"])
    assert sum(short["beds"].values()) < sum(base["beds"].values())
    assert sum(short["equipment"].values()) < sum(base["equipment"].values())


# ---------------------------------------------------------------- simulation
def test_capacity_never_exceeded(built):
    lay = M.layout(built["admissions"], 2, 1.4)
    res = M.scale_resources(built["base"], C.SCENARIOS["Resource shortage"])
    ros = M.roster(res["day_nurses"], 2, 140)
    for pol in C.POLICIES:
        out = M.simulate(lay, built["paths"], res, ros, pol)
        c = out["census"]
        assert (c.beds_occupied <= c.beds_capacity).all()
        assert (c.beds_occupied >= 0).all()


def test_every_request_is_resolved_once(built):
    lay = M.layout(built["admissions"], 4)
    ros = M.roster(built["base"]["day_nurses"], 4, 140)
    r = M.simulate(lay, built["paths"], built["base"], ros, "FCFS")["requests"]
    assert not (r.placed & r.diverted).any()
    assert (r.wait_h >= 0).all()


def test_fcfs_serves_in_order_of_arrival():
    lay = pd.DataFrame({"sim_id": ["a", "b"], "hadm_id": [3, 1], "subject_id": [1, 2], "arrival_h": [10.0, 10.5],
                        "is_surge_copy": [False, False]})
    res = toy_resources(ward_beds=1)
    r = M.simulate(lay, toy_paths(), res, toy_roster(res), "FCFS")["requests"].set_index("sim_id")
    assert r.loc["a", "placed_h"] < r.loc["b", "placed_h"]


def test_priority_rule_serves_higher_class_first():
    # 'b' (class 3, urgent) becomes ready after 'c' (class 4, routine); one bed frees later
    lay = pd.DataFrame({"sim_id": ["x", "c", "b"], "hadm_id": [1, 1, 3], "subject_id": [1, 2, 3],
                        "arrival_h": [0.0, 2.0, 3.0], "is_surge_copy": [False] * 3})
    res = toy_resources(ward_beds=1)
    out = M.simulate(lay, toy_paths(), res, toy_roster(res), "Priority rule")["requests"].set_index("sim_id")
    assert out.loc["b", "placed_h"] == pytest.approx(11.0)            # first bed to free goes to the urgent request
    assert not out.loc["c", "placed_h"] < out.loc["b", "placed_h"]   # routine request is not served first
    out_f = M.simulate(lay, toy_paths(), res, toy_roster(res), "FCFS")["requests"].set_index("sim_id")
    assert out_f.loc["c", "placed_h"] == pytest.approx(11.0)          # FCFS gives the bed to the earlier request
    assert not out_f.loc["b", "placed_h"] < out_f.loc["c", "placed_h"]


def test_patient_keeps_bed_until_next_bed_is_free():
    # admission 2 moves ICU -> ward; the ward is occupied, so the patient must stay in ICU (bed blocking)
    lay = pd.DataFrame({"sim_id": ["w", "i"], "hadm_id": [1, 2], "subject_id": [1, 2], "arrival_h": [0.0, 0.0],
                        "is_surge_copy": [False, False]})
    res = toy_resources(ward_beds=1, icu_beds=1)
    out = M.simulate(lay, toy_paths(), res, toy_roster(res), "FCFS")
    r = out["requests"].set_index(["sim_id", "unit"])
    ward_ready = r.loc[("i", "Medical Ward"), "ready_h"]
    ward_placed = r.loc[("i", "Medical Ward"), "placed_h"]
    assert ward_placed > ward_ready                                   # had to wait for the ward bed
    c = out["census"]
    icu = c[(c.unit == "Intensive Care") & (c.hour > ward_ready) & (c.hour < ward_placed)]
    assert (icu.beds_occupied == 1).all()                             # ICU bed still held while waiting


def test_new_admissions_are_diverted_after_threshold():
    lay = pd.DataFrame({"sim_id": ["a", "b"], "hadm_id": [1, 1], "subject_id": [1, 2], "arrival_h": [0.0, 0.5],
                        "is_surge_copy": [False, False]})
    paths = toy_paths()
    paths[1] = [paths[1][0], dict(paths[1][1], duration_h=100.0)]
    res = toy_resources(ward_beds=1)
    r = M.simulate(lay, paths, res, toy_roster(res), "FCFS")["requests"].set_index("sim_id")
    assert r.loc["b", "diverted"] and not r.loc["b", "placed"]
    assert r.loc["b", "wait_h"] == pytest.approx(C.UNMET_THRESHOLD_H)


def test_policies_share_identical_demand(built):
    lay = M.layout(built["admissions"], 9)
    ros = M.roster(built["base"]["day_nurses"], 9, 140)
    a = M.simulate(lay, built["paths"], built["base"], ros, "FCFS")["requests"]
    b = M.simulate(lay, built["paths"], built["base"], ros, "Priority rule")["requests"]
    first = lambda r: r[r.step == r.groupby("sim_id").step.transform("min")].set_index("sim_id").ready_h.sort_index()
    pd.testing.assert_series_equal(first(a), first(b))
