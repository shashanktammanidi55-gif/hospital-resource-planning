"""Central configuration for the hospital BI prototype.

Every assumption used to generate simulated data or run the simulation is
kept here, so it can be read, reported and changed in one place. Values are
modelling assumptions for a simulated setting, not real hospital figures.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MIMIC_DIR = ROOT / "data" / "mimic-iv-demo-2.2"
WAREHOUSE = ROOT / "warehouse" / "hospital_bi.sqlite"
OUTPUTS = ROOT / "outputs"

# ---------------------------------------------------------------- timeline
SIM_START = "2030-01-07 00:00"      # arbitrary label for the shared simulated timeline (a Monday)
WINDOW_DAYS = 35                    # admissions are placed across this many days
WARMUP_DAYS = 7                     # first week fills the empty hospital; excluded from metrics
BASE_SEED = 20260                   # seed used to size capacity and build the demonstration runs

# ---------------------------------------------------------------- units
# MIMIC-IV care units are grouped into five planning units.
UNIT_MAP = {
    "Emergency Department": "Emergency Department",
    "Emergency Department Observation": "Emergency Department",
    "Observation": "Emergency Department",
    "Medical Intensive Care Unit (MICU)": "Intensive Care",
    "Surgical Intensive Care Unit (SICU)": "Intensive Care",
    "Medical/Surgical Intensive Care Unit (MICU/SICU)": "Intensive Care",
    "Cardiac Vascular Intensive Care Unit (CVICU)": "Intensive Care",
    "Trauma SICU (TSICU)": "Intensive Care",
    "Coronary Care Unit (CCU)": "Intensive Care",
    "Neuro Surgical Intensive Care Unit (Neuro SICU)": "Intensive Care",
    "Neuro Stepdown": "High Dependency",
    "Neuro Intermediate": "High Dependency",
    "Hematology/Oncology Intermediate": "High Dependency",
    "Cardiology Surgery Intermediate": "High Dependency",
    "Medicine/Cardiology Intermediate": "High Dependency",
    "Medicine": "Medical Ward",
    "Medicine/Cardiology": "Medical Ward",
    "Neurology": "Medical Ward",
    "Hematology/Oncology": "Medical Ward",
    "Cardiology": "Medical Ward",
    "Transplant": "Medical Ward",
    "Psychiatry": "Medical Ward",
    "Med/Surg": "Surgical Ward",
    "Med/Surg/Trauma": "Surgical Ward",
    "Med/Surg/GYN": "Surgical Ward",
    "Cardiac Surgery": "Surgical Ward",
    "Vascular": "Surgical Ward",
    "Surgery/Trauma": "Surgical Ward",
    "PACU": "Surgical Ward",
    "Discharge Lounge": "Discharge Lounge",
    "Unknown": "Unknown",
}
BEDDED_UNITS = ["Intensive Care", "High Dependency", "Medical Ward", "Surgical Ward"]
UNIT_ORDER = ["Emergency Department"] + BEDDED_UNITS

# ---------------------------------------------------------------- staffing
# Patients one registered nurse can look after in each unit (simulation assumption).
NURSE_RATIO = {"Intensive Care": 1, "High Dependency": 2, "Medical Ward": 6, "Surgical Ward": 6}
DAY_SHIFT = (7, 19)                 # 07:00-19:00 day shift, 19:00-07:00 night shift
# Night roster as a share of the day roster. Critical care keeps the same staffing at night.
NIGHT_STAFF_FACTOR = {"Intensive Care": 1.0, "High Dependency": 1.0, "Medical Ward": 0.85, "Surgical Ward": 0.85}
ABSENCE_RATE = 0.05                 # chance that a rostered nurse is absent for a shift

# ---------------------------------------------------------------- equipment
EQUIPMENT_TYPES = ["Ventilator", "Cardiac monitor", "Infusion pump"]
# Units whose patients always need a cardiac monitor / infusion pump.
MONITOR_UNITS = {"Intensive Care", "High Dependency"}
PUMP_UNITS = {"Intensive Care", "High Dependency"}
# Ward care units treated as cardiac telemetry beds (monitor needed).
TELEMETRY_CAREUNITS = {"Medicine/Cardiology", "Cardiology", "Cardiac Surgery"}

# ---------------------------------------------------------------- capacity sizing
# Capacity is sized from the unconstrained demand of the base layout:
# the given percentile of the hourly census, after warm-up.
CAPACITY_PERCENTILE = 85

# ---------------------------------------------------------------- scenarios
SCENARIOS = {
    "Normal": {"demand_factor": 1.0, "bed_factor": 1.0, "staff_factor": 1.0, "equipment_factor": 1.0,
               "description": "Demand and resources as sized from the base layout."},
    "Demand surge": {"demand_factor": 1.4, "bed_factor": 1.0, "staff_factor": 1.0, "equipment_factor": 1.0,
                     "description": "40% more admissions arrive in the same period; resources unchanged."},
    "Resource shortage": {"demand_factor": 1.0, "bed_factor": 0.8, "staff_factor": 0.8, "equipment_factor": 0.75,
                          "description": "Normal demand with 20% fewer beds and nurses and 25% less equipment."},
}

# ---------------------------------------------------------------- policies
POLICIES = {
    "FCFS": "First-come-first-served: waiting requests are served in order of the time they became ready.",
    "Priority rule": ("Requests are grouped into four priority classes and served class by class "
                      "(critical, step-down, urgent, routine); within a class, the longest-waiting request is served first."),
}
PRIORITY_CLASSES = {
    1: "Critical: transfer into intensive care",
    2: "Step-down: move out of intensive care, which frees an intensive care bed",
    3: "Urgent: emergency or urgent admission, or transfer into high dependency",
    4: "Routine: elective, same-day surgical or observation admission",
}
EMERGENCY_TYPES = {"EW EMER.", "DIRECT EMER.", "URGENT"}

# ---------------------------------------------------------------- metrics
DELAY_THRESHOLD_H = 4               # waits above this are counted as delayed
UNMET_THRESHOLD_H = 12              # requests not placed within this time count as unmet demand
# A new admission still waiting after UNMET_THRESHOLD_H is diverted to another hospital and leaves the
# simulation. Patients already in a bed keep waiting in that bed for their next move.
DIVERT_NEW_ADMISSIONS = True
N_RUNS = 30                         # repeated runs (seeds) per scenario and policy

# ---------------------------------------------------------------- dashboard
ALERT_BED_AMBER = 0.90              # bed occupancy share that triggers an amber alert
ALERT_EQUIPMENT_FREE = 1            # equipment items free at or below this triggers an alert
DASHBOARD_REFRESH_S = 1.0           # live replay refresh interval
