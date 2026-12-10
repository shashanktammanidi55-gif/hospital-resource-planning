import pandas as pd
import plotly.express as px
import streamlit as st

from common import C, DATASET_URL, DOI_URL, LICENCE_URL, chart, connect, footer, page, q, section, sidebar_controls

page("Data and limits", "Where the numbers come from, how they were checked, and what they cannot prove.")
sidebar_controls()

SECTIONS = ["Sources", "Quality checks", "Assumptions", "Warehouse", "Update delay", "Limits"]
part = st.segmented_control("Section", SECTIONS, default="Sources", label_visibility="collapsed") or SECTIONS[0]

if part == "Sources":
    section("Dataset", "MIMIC-IV Clinical Database Demo, version 2.2")
    a, b = st.columns([1.5, 1], gap="large")
    with a:
        st.markdown(f"""
De-identified records for **100 patients** from one academic medical centre in Boston, United States.
Dates are shifted for each patient to protect privacy.

- Dataset page: [physionet.org/content/mimic-iv-demo/2.2]({DATASET_URL})
- DOI: [10.13026/dp1f-ex47]({DOI_URL})
- Licence: [Open Data Commons Open Database Licence v1.0]({LICENCE_URL})
""")
        st.markdown("<div class='small'>Johnson, A., Bulgarelli, L., Pollard, T., Horng, S., Celi, L. A., & Mark, R. "
                    "(2023). <i>MIMIC-IV Clinical Database Demo</i> (Version 2.2) [Data set]. PhysioNet.</div>",
                    unsafe_allow_html=True)
    with b:
        st.markdown("**Tables used**")
        st.markdown("- patients\n- admissions\n- transfers\n- ICU stays\n- ICU procedure events (ventilation)")

    section("Origin of each table", "Real or simulated")
    src = q("select * from meta_data_source")
    src["Origin"] = src.data_origin.map(lambda o: "Real" if o.startswith("REAL") else "Simulated")
    st.dataframe(src.rename(columns={"table_name": "Table", "source": "Source"})[["Table", "Origin", "Source"]],
                 hide_index=True)

    section("About the data", "What each page shows")
    st.markdown("This is a research prototype, not for clinical use.")
    pages = [
        ("Overview", "Real patient movement, simulated beds, staff, equipment and timeline."),
        ("1 Hospital now", f"Simulated hospital for the scenario and policy chosen in the sidebar. "
                           f"Days 1 to {C.WARMUP_DAYS} are warm-up and are left out of results."),
        ("2 Patient flow", "Real, de-identified records of 100 patients from one US hospital. Dates are shifted, "
                           "so only times of day and lengths of stay are used."),
        ("3 Resources over time", "Simulated hospital. The grey band on the charts is the warm-up period."),
        ("4 Compare policies", f"Simulated results from {C.N_RUNS} runs per scenario. Both policies saw the same "
                               f"arrivals, beds and rosters in every run, so any gap comes from the policy alone."),
        ("5 Data and limits", "Data checks, assumptions and test results."),
    ]
    st.table(pd.DataFrame(pages, columns=["Page", "Data shown"]).set_index("Page"))

    section("Units", "How MIMIC-IV care units were grouped")
    st.dataframe(q("select unit as 'Planning unit', careunit as 'MIMIC-IV care unit' from dim_careunit order by unit"),
                 hide_index=True, height=300)

elif part == "Quality checks":
    dq = q("select * from dq_check_log")
    k = st.columns(3)
    k[0].metric("Checks run", len(dq))
    k[1].metric("Passed", int((dq.result == "PASS").sum()))
    k[2].metric("Flagged and handled", int((dq.result != "PASS").sum()))
    st.dataframe(dq.rename(columns={"check_name": "Check", "table_name": "Table", "rows_checked": "Rows checked",
                                    "rows_failed": "Rows flagged", "result": "Result", "action_taken": "Action"}),
                 hide_index=True, height=520)
    st.markdown("<div class='small'>The one flagged check is 54 emergency visits that never became admissions. "
                "They are kept out of bed demand.</div>", unsafe_allow_html=True)

elif part == "Assumptions":
    rows = [
        ("Timeline", f"Each admission lands on a random day within {C.WINDOW_DAYS} days. Its time of day and stay "
                     f"lengths are kept."),
        ("Warm-up", f"The first {C.WARMUP_DAYS} days are left out of results."),
        ("Units", "Care units are grouped into five: emergency, intensive care, high dependency, medical, surgical."),
        ("Emergency department", "No bed limit. Patients wait there until a bed is free."),
        ("Bed sizing", f"Enough beds for {C.CAPACITY_PERCENTILE}% of hours of expected demand."),
        ("Nurses", ", ".join(f"{u}: 1 nurse per {r} patient{'s' if r > 1 else ''}" for u, r in C.NURSE_RATIO.items()) + "."),
        ("Shifts", f"07:00 to 19:00 and 19:00 to 07:00. Ward nights have "
                   f"{C.NIGHT_STAFF_FACTOR['Medical Ward']:.0%} of the day staff."),
        ("Absence", f"Each nurse has a {C.ABSENCE_RATE:.0%} chance of missing a shift."),
        ("Ventilators", "Used in intensive care when the records show invasive ventilation."),
        ("Monitors and pumps", "All intensive care and high dependency stays. Monitors also on cardiac wards."),
        ("Moving", "A patient moves only when a bed, a nurse and any equipment are free. Until then they keep their bed."),
        ("Diversion", f"A new admission still waiting after {C.UNMET_THRESHOLD_H} hours goes to another hospital."),
        ("Surge", "40% more admissions, copied at random from the real ones."),
        ("Shortage", "20% fewer beds and nurses, 25% less equipment."),
        ("Runs", f"{C.N_RUNS} runs per scenario. Both policies share the same arrivals and rosters in each run."),
    ]
    st.table(pd.DataFrame(rows, columns=["Area", "Rule"]).set_index("Area"))
    st.markdown("<div class='small'>Every value lives in <code>config.py</code> and can be changed in one place.</div>",
                unsafe_allow_html=True)

elif part == "Warehouse":
    st.markdown("One SQLite file with a star schema. "
                "Blue tables hold real records, orange ones simulated data, green ones logs.")
    st.graphviz_chart("""
digraph W { rankdir=LR; bgcolor="transparent"; node [shape=record fontname="Helvetica" fontsize=10 style=filled
 color="#CBD2D9"]; edge [color="#9AA5B1" arrowsize=0.6];
 dp [label="dim_patient|subject_id\\lgender\\lage_group\\l" fillcolor="#E3EDFC"];
 du [label="dim_unit|unit\\lis_bedded\\lnurse_ratio\\l" fillcolor="#F3F5F7"];
 dc [label="dim_careunit|careunit\\lunit\\l" fillcolor="#F3F5F7"];
 dpc [label="dim_priority_class|priority_class\\ldescription\\l" fillcolor="#F3F5F7"];
 ds [label="dim_scenario, dim_policy|settings\\l" fillcolor="#F3F5F7"];
 fa [label="fact_admission|hadm_id\\ladmission_type\\llos_h\\l" fillcolor="#E3EDFC"];
 fs [label="fact_pathway_step|hadm_id, step\\lunit, duration_h\\lequipment needs\\l" fillcolor="#E3EDFC"];
 fb [label="fact_bed_capacity|scenario, unit\\lbeds, nurses\\l" fillcolor="#FDF1DC"];
 fr [label="fact_staff_roster|shift, unit\\lrostered, absent\\l" fillcolor="#FDF1DC"];
 fe [label="fact_equipment|item, type\\l" fillcolor="#FDF1DC"];
 frs [label="fact_sim_run_summary|run, scenario\\lpolicy, results\\l" fillcolor="#FDF1DC"];
 frq [label="fact_sim_request|run, unit, class\\lready, placed\\l" fillcolor="#FDF1DC"];
 fch [label="fact_sim_census_hourly|hour, unit\\loccupancy\\l" fillcolor="#FDF1DC"];
 dq [label="dq_check_log|check, result\\l" fillcolor="#DDF2EF"];
 lf [label="live_feed, ui_update_delay|written, shown\\l" fillcolor="#DDF2EF"];
 dp -> fa; fa -> fs; dc -> fs; du -> fs; du -> fb; du -> fr; dpc -> frq; ds -> frs; frs -> frq; ds -> fch; du -> fch;
}""")
    with connect() as con:
        names = pd.read_sql("select name from sqlite_master where type='table' order by name", con).name
        counts = [(n, con.execute(f'select count(*) from "{n}"').fetchone()[0]) for n in names]
    st.dataframe(pd.DataFrame(counts, columns=["Table", "Rows"]), hide_index=True, height=360)

elif part == "Update delay":
    st.markdown("**Update delay** is the time from a new record in the warehouse to its appearance on screen.")
    st.markdown("It was measured by a test script, and is also logged whenever someone presses Play on page 1.")
    try:
        t = q("select * from fact_update_delay_test")
        g = t.groupby("refresh_s").delay_ms.describe(percentiles=[.5, .95])[["count", "mean", "50%", "95%", "max"]]
        g.columns = ["Events", "Mean (ms)", "Median (ms)", "95th percentile (ms)", "Max (ms)"]
        a, b = st.columns([1.2, 1], gap="large")
        with a:
            fig = px.box(t, x=t.refresh_s.map(lambda v: f"every {v:g} s"), y="delay_ms", points="all",
                         color_discrete_sequence=["#0F766E"])
            fig.update_traces(marker=dict(size=4, opacity=0.5))
            fig.update_layout(xaxis_title="Screen refresh", yaxis_title="Delay (ms)")
            chart(fig, height=320, legend_below=False)
        with b:
            st.table(g.round(0).astype(int).reset_index().rename(columns={"refresh_s": "Refresh (s)"})
                     .set_index("Refresh (s)"))
            st.markdown("<div class='small'>Most of the delay is waiting for the next refresh. On average it is about "
                        "half the refresh time. The database query itself takes only a few milliseconds.</div>",
                        unsafe_allow_html=True)
    except Exception:
        st.markdown("Run `python src/measure_update_delay.py` to create the test results.")
    try:
        live = q("select * from ui_update_delay where source='dashboard'")
        if len(live):
            st.markdown(f"Live sessions so far: {len(live)} refreshes, average {live.delay_ms.mean():,.0f} ms.")
    except Exception:
        pass

else:
    a, b = st.columns(2, gap="large")
    with a:
        section("This prototype can show")
        st.markdown("""
- How patient flow and resources can sit in one warehouse and one dashboard.
- How two allocation policies behave on the same simulated hospital.
- How fast new data reach the screen on a laptop.
""")
    with b:
        section("It cannot show")
        st.markdown("""
- That real patients would wait less or be safer.
- That results hold for an NHS hospital. The records come from one US hospital.
- Real weekly or seasonal patterns, because dates are shifted.
- That the priority classes are clinically right. They are a simple stated rule.
- How it would perform with live hospital systems.
- What hospital managers think. The questionnaire involves students and recent graduates.
""")
    section("Other simplifications")
    st.markdown("The emergency department has no bed limit. Equipment is held for a whole stay. "
                "There is no theatre scheduling, cleaning time or single-room matching.")
    st.markdown(f"With {C.N_RUNS} runs, even tiny differences can look clear. Always check the size of a difference, "
                "not only whether it exists.")

footer()
