# Hospital Resource Planning

A prototype for the MSc dissertation *Enhancing Hospital Efficiency through Business Intelligence: Data Warehousing
and Real-Time Resource Management in Healthcare* (Sheffield Hallam University).

It combines real, de-identified patient movement from the MIMIC-IV Clinical Database Demo with simulated beds, nurses
and equipment in one SQLite data warehouse. A simulation compares a priority rule with first come, first served
(FCFS), and a Streamlit dashboard shows the results.

This is a research prototype, not for clinical use.

## Run it

Download or unzip the whole folder, then double-click one file. Python and the packages are set up inside the folder on
first use, so there is nothing to install yourself.

| File | What it does |
|---|---|
| `Start (Windows).bat` or `Start (Mac).command` | Opens the dashboard with the saved results. Sets everything up the first time |
| `Run everything (Windows).bat` or `Run everything (Mac).command` | Repeats every step from the raw data (about 5 minutes), then opens the dashboard |

A copy from GitHub has no saved warehouse, so the first Start also makes the results. If a full run fails, the earlier
results stay in place. `READ ME FIRST.txt` covers security warnings and common problems.

**With your own Python 3.14**

```
python -m pip install -r requirements.txt
python run_all.py
python -m streamlit run app/main.py
python -m pytest -q
```

## What is inside

| Folder or file | What it does |
|---|---|
| `data/` | The five MIMIC-IV Demo tables used: patients, admissions, transfers, ICU stays, ICU procedure events |
| `config.py` | Every assumption in one place: units, nurse ratios, shifts, scenarios, alert levels |
| `src/etl.py` | Reads the data, runs 18 quality checks and loads the star schema |
| `src/model.py` | Builds simulated resources and runs the discrete-event simulation |
| `src/run_experiments.py` | Runs 3 scenarios x 30 runs x 2 policies |
| `src/measure_update_delay.py` | Measures the time from a new record to the screen |
| `src/results.py` | Swaps in new results only when a full run has worked |
| `run_all.py` | Runs all of the above in order |
| `launcher/` | Setup and start-up used by the one-click files |
| `app/` | The dashboard (6 pages) |
| `tests/` | 14 tests |
| `outputs/` | Results table and dashboard screenshots |

## How it works

1. **ETL.** Patients, admissions, transfers and ICU records are checked and loaded into a star schema.
2. **Simulated resources.** Each admission is placed on a random day of a 35-day timeline. Beds and equipment are
   sized to cover 85% of hours of expected demand. Nurses follow fixed patient ratios, 12-hour shifts and 5% absence.
3. **Simulation.** A patient moves only when a bed, a nurse and any needed equipment are free. Until then the patient
   keeps the current bed. A new admission still waiting after 12 hours goes to another hospital.
4. **Policies.**
   - FCFS: the request that has waited longest is served first.
   - Priority rule: critical (into intensive care), then step-down (out of intensive care), then urgent, then
     routine. Within a class, the longest wait goes first.
5. **Scenarios.** Normal, demand surge (40% more admissions) and resource shortage (20% fewer beds and nurses, 25%
   less equipment). Both policies see the same arrivals and rosters in each run.

## Dashboard pages

The dashboard follows a bed manager asking one question: is there a bed, a nurse and the right equipment for the
next patient?

| Page | Shows |
|---|---|
| Overview | The patient's path to a bed, who the dashboard helps, the main result and how it works |
| 1 Hospital now | One hour of the simulated hospital: a map of every bed, alerts, equipment and the waiting list |
| 2 Patient flow | The most common routes, every move between units, length of stay and arrival times |
| 3 Resources over time | The month at a glance, then beds, nurses, waiting and equipment for each unit |
| 4 Compare policies | How the two rules order a queue, and results over 30 runs with 95% confidence intervals |
| 5 Data and limits | Data sources, quality checks, assumptions, warehouse tables, update delay and limits |

## Results

Averages over 30 runs per scenario, after the 7-day warm-up.

| Scenario | Policy | Mean wait (h) | Unmet demand | Diverted | Bed occupancy |
|---|---|---|---|---|---|
| Normal | FCFS | 1.35 | 19.2 | 10.6 | 72% |
| Normal | Priority rule | 1.28 | 18.9 | 11.4 | 72% |
| Demand surge | FCFS | 4.99 | 104.7 | 65.5 | 86% |
| Demand surge | Priority rule | 4.46 | 96.8 | 67.0 | 86% |
| Resource shortage | FCFS | 4.21 | 61.0 | 36.7 | 81% |
| Resource shortage | Priority rule | 3.94 | 57.9 | 37.7 | 81% |

Update delay on a laptop: mean 265 ms with a 0.5 s refresh, 523 ms with 1 s and 999 ms with 2 s. These timings
change a little from machine to machine.

## Data

Johnson, A., Bulgarelli, L., Pollard, T., Horng, S., Celi, L. A., & Mark, R. (2023). *MIMIC-IV Clinical Database
Demo* (Version 2.2) [Data set]. PhysioNet. https://doi.org/10.13026/dp1f-ex47

The data are used under the [Open Data Commons Open Database License v1.0](https://opendatacommons.org/licenses/odbl/1-0/).
A copy of the licence is in `data/mimic-iv-demo-2.2/LICENSE.txt`. Dataset page:
https://physionet.org/content/mimic-iv-demo/2.2/
