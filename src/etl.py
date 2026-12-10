"""Extract, check, transform and load the MIMIC-IV Demo records into the warehouse.

Only the tables needed for patient flow are used: patients, admissions,
transfers, ICU stays and ICU procedure events (to find invasive ventilation).
Each quality check is written to the dq_check_log table with its outcome
and the action taken.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config as C  # noqa: E402

INVASIVE_VENT_ITEMID = 225792   # "Invasive Ventilation" in icu/d_items


# ---------------------------------------------------------------- extract
def extract(mimic_dir: Path = C.MIMIC_DIR) -> dict[str, pd.DataFrame]:
    h, i = mimic_dir / "hosp", mimic_dir / "icu"
    return {
        "patients": pd.read_csv(h / "patients.csv.gz"),
        "admissions": pd.read_csv(h / "admissions.csv.gz",
                                  parse_dates=["admittime", "dischtime", "deathtime", "edregtime", "edouttime"]),
        "transfers": pd.read_csv(h / "transfers.csv.gz", parse_dates=["intime", "outtime"]),
        "icustays": pd.read_csv(i / "icustays.csv.gz", parse_dates=["intime", "outtime"]),
        "procedureevents": pd.read_csv(i / "procedureevents.csv.gz", parse_dates=["starttime", "endtime"],
                                       usecols=["subject_id", "hadm_id", "stay_id", "starttime", "endtime", "itemid"]),
    }


# ---------------------------------------------------------------- checks
class CheckLog:
    def __init__(self):
        self.rows = []

    def add(self, check, table, n_checked, n_failed, action):
        self.rows.append({"check_name": check, "table_name": table, "rows_checked": int(n_checked),
                          "rows_failed": int(n_failed), "result": "PASS" if n_failed == 0 else "FLAGGED",
                          "action_taken": action})

    def frame(self):
        return pd.DataFrame(self.rows)


def run_checks(raw: dict[str, pd.DataFrame], log: CheckLog) -> dict[str, pd.DataFrame]:
    p, a, t = raw["patients"].copy(), raw["admissions"].copy(), raw["transfers"].copy()

    # keys
    log.add("Unique key: subject_id", "patients", len(p), p.subject_id.duplicated().sum(), "None needed")
    log.add("Unique key: hadm_id", "admissions", len(a), a.hadm_id.duplicated().sum(), "None needed")
    log.add("Unique key: transfer_id", "transfers", len(t), t.transfer_id.duplicated().sum(), "None needed")
    log.add("Duplicate rows", "transfers", len(t), t.duplicated().sum(), "Duplicates dropped if any found")
    t = t.drop_duplicates()

    # referential integrity
    bad = ~a.subject_id.isin(p.subject_id)
    log.add("Foreign key: admissions.subject_id in patients", "admissions", len(a), bad.sum(), "Unmatched rows dropped")
    a = a[~bad]
    no_hadm = t.hadm_id.isna()
    log.add("Transfers without an admission (ED visits not admitted)", "transfers", len(t), no_hadm.sum(),
            "Kept for emergency department arrivals only; not used for bed demand")
    bad = ~no_hadm & ~t.hadm_id.isin(a.hadm_id)
    log.add("Foreign key: transfers.hadm_id in admissions", "transfers", len(t), bad.sum(), "Unmatched rows dropped")
    t = t[~bad]

    # missing values in fields the warehouse depends on
    for col in ["admittime", "dischtime", "admission_type"]:
        log.add(f"Missing value: {col}", "admissions", len(a), a[col].isna().sum(), "Rows dropped if any found")
    a = a.dropna(subset=["admittime", "dischtime", "admission_type"])
    stays = t[t.eventtype != "discharge"]
    log.add("Missing value: careunit (non-discharge events)", "transfers", len(stays), stays.careunit.isna().sum(),
            "Mapped to 'Unknown'")
    log.add("Missing value: outtime (non-discharge events)", "transfers", len(stays), stays.outtime.isna().sum(),
            "Rows dropped if any found")

    # time order
    log.add("Time order: admittime before dischtime", "admissions", len(a), (a.admittime >= a.dischtime).sum(),
            "Rows dropped if any found")
    ed = a.dropna(subset=["edregtime", "edouttime"])
    log.add("Time order: edregtime before edouttime", "admissions", len(ed), (ed.edregtime > ed.edouttime).sum(),
            "Rows dropped if any found")
    log.add("Time order: transfer intime before outtime", "transfers", len(stays),
            (stays.intime > stays.outtime).sum(), "Rows dropped if any found")

    # continuity of each admission's transfer chain
    s = t.dropna(subset=["hadm_id"]).sort_values(["hadm_id", "intime"])
    nxt = s.groupby("hadm_id").intime.shift(-1)
    gap = (nxt - s.outtime).dt.total_seconds().abs() / 60
    log.add("Continuity: each transfer ends when the next one starts (within 1 minute)", "transfers",
            gap.notna().sum(), (gap > 1).sum(), "Next segment starts when the previous ends")

    unmapped = set(t.careunit.dropna()) - set(C.UNIT_MAP)
    log.add("Care unit mapped to a planning unit", "transfers", t.careunit.notna().sum(),
            t.careunit.isin(unmapped).sum(), "Unmapped units set to 'Unknown'")
    return {"patients": p, "admissions": a, "transfers": t}


# ---------------------------------------------------------------- transform
def priority_class(unit: str, admission_type: str) -> int:
    if unit == "Intensive Care":
        return 1
    if unit == "High Dependency" or admission_type in C.EMERGENCY_TYPES:
        return 3
    return 4


def build_segments(clean: dict, raw: dict) -> pd.DataFrame:
    """One row per stay in a care location, with timing relative to the start of the admission."""
    a = clean["admissions"].set_index("hadm_id")
    t = clean["transfers"]
    t = t[t.hadm_id.notna() & (t.eventtype != "discharge")].copy()
    t["hadm_id"] = t.hadm_id.astype("int64")
    t = t.sort_values(["hadm_id", "intime"])
    t["careunit"] = t.careunit.fillna("Unknown")
    t["unit"] = t.careunit.map(C.UNIT_MAP).fillna("Unknown")

    vent = raw["procedureevents"]
    vent = vent[vent.itemid == INVASIVE_VENT_ITEMID][["hadm_id", "starttime", "endtime"]]

    rows = []
    for hadm, g in t.groupby("hadm_id"):
        start = g.intime.min()
        adm_type = a.loc[hadm, "admission_type"]
        v = vent[vent.hadm_id == hadm]
        for seq, r in enumerate(g.itertuples(index=False), start=1):
            dur = (r.outtime - r.intime).total_seconds() / 3600
            needs_vent = bool(((v.starttime < r.outtime) & (v.endtime > r.intime)).any()) and r.unit == "Intensive Care"
            rows.append({
                "hadm_id": hadm, "subject_id": r.subject_id, "seq": seq, "transfer_id": r.transfer_id,
                "careunit": r.careunit, "unit": r.unit, "is_bedded": r.unit in C.BEDDED_UNITS,
                "offset_h": (r.intime - start).total_seconds() / 3600, "duration_h": max(dur, 0.0),
                "needs_ventilator": needs_vent,
                "needs_monitor": r.unit in C.MONITOR_UNITS or r.careunit in C.TELEMETRY_CAREUNITS,
                "needs_pump": r.unit in C.PUMP_UNITS,
                "priority_class": priority_class(r.unit, adm_type),
                "orig_intime": r.intime, "orig_outtime": r.outtime,
            })
    seg = pd.DataFrame(rows)
    return seg


def build_pathway(seg: pd.DataFrame) -> pd.DataFrame:
    """Merge consecutive segments in the same planning unit into one pathway step.

    A move between two care units of the same planning unit (for example from
    Medicine to Medicine/Cardiology) does not need a new bed in the simulation.
    """
    rows = []
    for hadm, g in seg.sort_values(["hadm_id", "seq"]).groupby("hadm_id"):
        cur = None
        for r in g.itertuples(index=False):
            if cur is not None and r.unit == cur["unit"]:
                cur["duration_h"] += r.duration_h
                cur["needs_ventilator"] |= r.needs_ventilator
                cur["needs_monitor"] |= r.needs_monitor
                cur["needs_pump"] |= r.needs_pump
                cur["careunits"] += f"; {r.careunit}" if r.careunit not in cur["careunits"] else ""
                continue
            if cur is not None:
                rows.append(cur)
            cur = {"hadm_id": hadm, "subject_id": r.subject_id, "unit": r.unit, "careunits": r.careunit,
                   "is_bedded": r.is_bedded, "offset_h": r.offset_h, "duration_h": r.duration_h,
                   "needs_ventilator": r.needs_ventilator, "needs_monitor": r.needs_monitor,
                   "needs_pump": r.needs_pump, "priority_class": r.priority_class}
        rows.append(cur)
    p = pd.DataFrame(rows)
    p["step"] = p.groupby("hadm_id").cumcount() + 1
    return p


def build_admissions(clean: dict, seg: pd.DataFrame) -> pd.DataFrame:
    a = clean["admissions"].copy()
    first = seg.groupby("hadm_id").agg(first_intime=("orig_intime", "min"), last_outtime=("orig_outtime", "max"),
                                       n_segments=("seq", "max"), uses_icu=("unit", lambda u: (u == "Intensive Care").any()))
    a = a.merge(first, left_on="hadm_id", right_index=True, how="inner")
    a["los_h"] = (a.last_outtime - a.first_intime).dt.total_seconds() / 3600
    a["arrival_hour_of_day"] = a.first_intime.dt.hour + a.first_intime.dt.minute / 60
    a["is_emergency"] = a.admission_type.isin(C.EMERGENCY_TYPES)
    a["died_in_hospital"] = a.hospital_expire_flag.astype(bool)
    return a[["hadm_id", "subject_id", "admission_type", "admission_location", "discharge_location",
              "is_emergency", "uses_icu", "died_in_hospital", "n_segments", "los_h", "arrival_hour_of_day",
              "first_intime", "last_outtime", "admittime", "dischtime"]]


def build_patients(clean: dict) -> pd.DataFrame:
    p = clean["patients"].copy()
    p["age_group"] = pd.cut(p.anchor_age, [17, 39, 59, 79, 120], labels=["18-39", "40-59", "60-79", "80+"]).astype(str)
    return p[["subject_id", "gender", "anchor_age", "age_group"]]


# ---------------------------------------------------------------- load
def load(con: sqlite3.Connection, patients, admissions, segments, pathway, checks):
    units = pd.DataFrame({"unit": C.UNIT_ORDER + ["Discharge Lounge", "Unknown"]})
    units["is_bedded"] = units.unit.isin(C.BEDDED_UNITS)
    units["nurse_ratio"] = units.unit.map(C.NURSE_RATIO)
    careunits = pd.DataFrame(sorted(C.UNIT_MAP.items()), columns=["careunit", "unit"])
    pc = pd.DataFrame([{"priority_class": k, "description": v} for k, v in C.PRIORITY_CLASSES.items()])
    sources = pd.DataFrame([
        {"table_name": "dim_patient", "data_origin": "REAL (de-identified)", "source": "MIMIC-IV Demo v2.2 hosp/patients"},
        {"table_name": "fact_admission", "data_origin": "REAL (de-identified)", "source": "MIMIC-IV Demo v2.2 hosp/admissions"},
        {"table_name": "fact_segment", "data_origin": "REAL (de-identified)",
         "source": "MIMIC-IV Demo v2.2 hosp/transfers, icu/procedureevents"},
        {"table_name": "fact_pathway_step", "data_origin": "REAL (de-identified), derived",
         "source": "fact_segment with consecutive stays in the same planning unit merged"},
        {"table_name": "fact_bed_capacity", "data_origin": "SIMULATED", "source": "Built by src/model.py (rules in config.py)"},
        {"table_name": "fact_staff_roster", "data_origin": "SIMULATED", "source": "Built by src/model.py (rules in config.py)"},
        {"table_name": "fact_equipment", "data_origin": "SIMULATED", "source": "Built by src/model.py (rules in config.py)"},
        {"table_name": "fact_sim_*", "data_origin": "SIMULATED", "source": "Built by src/model.py and src/run_experiments.py"},
    ])
    for name, df in [("dim_patient", patients), ("dim_unit", units), ("dim_careunit", careunits),
                     ("dim_priority_class", pc), ("fact_admission", admissions), ("fact_segment", segments), ("fact_pathway_step", pathway),
                     ("dq_check_log", checks), ("meta_data_source", sources)]:
        out = df.copy()
        for c in out.columns:
            if pd.api.types.is_datetime64_any_dtype(out[c]):
                out[c] = out[c].dt.strftime("%Y-%m-%d %H:%M:%S")
        out.to_sql(name, con, if_exists="replace", index=False)


def run(con: sqlite3.Connection) -> dict:
    raw = extract()
    log = CheckLog()
    clean = run_checks(raw, log)
    segments = build_segments(clean, raw)
    admissions = build_admissions(clean, segments)
    pathway = build_pathway(segments)
    patients = build_patients(clean)
    log.add("Segments created for every admission", "fact_segment", len(admissions),
            (~admissions.hadm_id.isin(segments.hadm_id)).sum(), "None needed")
    load(con, patients, admissions, segments, pathway, log.frame())
    return {"patients": patients, "admissions": admissions, "segments": segments, "pathway": pathway, "checks": log.frame()}


if __name__ == "__main__":
    C.WAREHOUSE.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(C.WAREHOUSE) as con:
        res = run(con)
    print(res["checks"].to_string())
    print(len(res["admissions"]), "admissions;", len(res["segments"]), "segments")
