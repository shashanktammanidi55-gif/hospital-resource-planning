import plotly.graph_objects as go
import streamlit as st

from common import C, POLICY_COLOURS, chart, footer, page, q, section, sidebar_controls

page("Hospital Resource Planning",
     "One view of patients, beds, nurses and equipment, built on a data warehouse and tested in a simulated hospital.")
sidebar_controls()

c1, c2, c3 = st.columns(3, gap="large")
with c1:
    st.markdown("##### What it is")
    st.markdown("A dashboard that shows where patients are and whether there are enough beds, nurses and equipment "
                "for the people waiting.")
with c2:
    st.markdown("##### Why it matters")
    st.markdown("Full hospitals, long waits and low staffing are linked with harm. The data to see them early often "
                "sit in separate systems.")
with c3:
    st.markdown("##### What it cannot show")
    st.markdown("Whether real patients would do better. The resources are simulated, so results hold only under the "
                "stated assumptions.")

section("How it works", "From raw records to the screen")
st.graphviz_chart("""
digraph G {
  rankdir=LR; bgcolor="transparent"; nodesep=0.35; ranksep=0.45;
  node [shape=box style="rounded,filled" fontname="Helvetica" fontsize=11 color="#CBD2D9" margin="0.18,0.1"];
  edge [color="#9AA5B1" arrowsize=0.6];
  mimic [label="MIMIC-IV Demo\\nreal, de-identified" fillcolor="#E3EDFC"];
  etl   [label="Python ETL\\n18 quality checks" fillcolor="#F3F5F7"];
  sim   [label="Simulated resources\\nbeds, shifts, equipment" fillcolor="#FDF1DC"];
  wh    [label="SQLite warehouse\\nstar schema" fillcolor="#DDF2EF"];
  eng   [label="Allocation model\\n180 simulation runs" fillcolor="#FDF1DC"];
  dash  [label="Dashboard\\nfive pages" fillcolor="#0F766E" fontcolor="white" color="#0F766E"];
  mimic -> etl -> wh; sim -> wh; wh -> eng -> dash;
}
""")
st.markdown("<div class='small'>Real records are checked and loaded first. Simulated resources are added next. "
            "The model then replays every admission against those resources, and the dashboard reads the results.</div>",
            unsafe_allow_html=True)

section("Key numbers", "The study in five figures")
n = q("select (select count(*) from dim_patient) p, (select count(*) from fact_admission) a, "
      "(select count(*) from fact_pathway_step) s, (select count(*) from dq_check_log) d, "
      "(select count(*) from fact_sim_run_summary) r").iloc[0]
k = st.columns(5)
k[0].metric("Patients", int(n.p), help="Real, de-identified")
k[1].metric("Admissions", int(n.a))
k[2].metric("Pathway steps", int(n.s), help="Moves between hospital units")
k[3].metric("Quality checks", int(n.d))
k[4].metric("Simulation runs", int(n.r), help="3 scenarios x 2 policies x 30 seeds")

section("Headline result", "Average wait for a bed")
s = q("select scenario, policy, avg(mean_wait_h) w from fact_sim_run_summary group by scenario, policy")
fig = go.Figure()
for pol in C.POLICIES:
    t = s[s.policy == pol].set_index("scenario").reindex(list(C.SCENARIOS))
    fig.add_bar(y=t.index, x=t.w, name=pol, orientation="h", marker_color=POLICY_COLOURS[pol],
                text=t.w.map(lambda v: f"{v:.1f} h"), textposition="outside")
fig.update_layout(barmode="group", xaxis_title="Mean wait (hours)", yaxis=dict(autorange="reversed"))
left, right = st.columns([1.6, 1], gap="large")
with left:
    chart(fig, height=260)
with right:
    st.markdown("Waits rise sharply when demand grows or resources shrink.")
    st.markdown("The priority rule trims the average wait in every scenario, mostly by moving patients out of "
                "intensive care sooner.")
    st.markdown("The cost is small: slightly more new admissions are sent elsewhere. Page 4 shows the detail.")

section("Where to go next", "Five pages, one story")
for path, title, line in [
    ("views/glance.py", "1  Hospital now", "Any hour of the simulated hospital, with alerts and a live replay."),
    ("views/flow.py", "2  Patient flow", "How the real patients moved and how long they stayed."),
    ("views/resources.py", "3  Resources over time", "Beds, nurses and equipment across the month."),
    ("views/compare.py", "4  Compare policies", "Priority rule against first come, first served."),
    ("views/data_limits.py", "5  Data and limits", "Sources, checks, assumptions and what the results cannot prove."),
]:
    a, b = st.columns([1, 3])
    a.page_link(path, label=title)
    b.markdown(f"<div class='small' style='padding-top:.45rem'>{line}</div>", unsafe_allow_html=True)

with st.expander("Key terms"):
    st.markdown(f"""
- **Request**: a patient is ready to move into a bed.
- **Waiting time**: hours until a bed, a nurse and any equipment are all free.
- **Unmet demand**: a request not met within {C.UNMET_THRESHOLD_H} hours. New admissions are then diverted.
- **FCFS**: first come, first served.
- **Priority rule**: critical care first, then moves out of intensive care, then urgent, then routine.
- **Update delay**: time from a new record in the warehouse to its appearance on screen.
- **Warm-up**: the first {C.WARMUP_DAYS} days, while the empty hospital fills. Left out of results.
""")

footer()
