import plotly.graph_objects as go
import streamlit as st

import visuals
from common import C, POLICY_COLOURS, chart, footer, page, q, section

page("Hospital Resource Planning", "Is there a bed, a nurse and the right equipment for the next patient?")
visuals.journey()

section("Who it helps", "A bed manager, at four moments")
MOMENTS = [
    ("views/glance.py", "On shift", "Where is there room right now, and who is waiting?", "Hospital now"),
    ("views/flow.py", "Knowing the patients", "Which routes do patients take, and how long do they stay?", "Patient flow"),
    ("views/resources.py", "Planning the month", "When do beds, nurses or equipment run short?", "Resources over time"),
    ("views/compare.py", "Choosing a rule", "Who should get the next free bed?", "Compare policies"),
]
for col, (path, when, ask, label) in zip(st.columns(4, gap="medium"), MOMENTS):
    with col:
        st.markdown(f"<div class='when'>{when}</div><div class='ask'>{ask}</div>", unsafe_allow_html=True)
        st.page_link(path, label=f"{label} →")

section("Headline result", "Average wait for a bed")
s = q("select scenario, policy, avg(mean_wait_h) w from fact_sim_run_summary group by scenario, policy")
fig = go.Figure()
for pol in C.POLICIES:
    t = s[s.policy == pol].set_index("scenario").reindex(list(C.SCENARIOS))
    fig.add_bar(y=t.index, x=t.w, name=pol, orientation="h", marker_color=POLICY_COLOURS[pol],
                text=t.w.map(lambda v: f"{v:.2f} h"), textposition="outside")
fig.update_layout(barmode="group", xaxis=dict(title="Mean wait (hours)", range=[0, s.w.max() * 1.15]), yaxis=dict(autorange="reversed"))
left, right = st.columns([1.6, 1], gap="large")
with left:
    chart(fig, height=260)
with right:
    st.markdown("Waits rise sharply when demand grows or resources shrink.")
    st.markdown("The priority rule trims the average wait in every scenario, mostly by moving patients out of "
                "intensive care sooner.")
    st.markdown("The cost is small: slightly more new admissions are sent elsewhere.")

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

section("Key numbers", "What sits behind the screens")
n = q("select (select count(*) from dim_patient) p, (select count(*) from fact_admission) a, "
      "(select count(*) from fact_pathway_step) s, (select count(*) from dq_check_log) d, "
      "(select count(*) from fact_sim_run_summary) r").iloc[0]
k = st.columns(5)
k[0].metric("Patients", int(n.p), help="Real, de-identified")
k[1].metric("Admissions", int(n.a))
k[2].metric("Pathway steps", int(n.s), help="Moves between hospital units")
k[3].metric("Quality checks", int(n.d))
k[4].metric("Simulation runs", int(n.r), help="3 scenarios x 2 policies x 30 seeds")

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

st.markdown("<div class='small'>Built from the patients' real routes and simulated beds, staff and equipment. "
            "Results describe the model, not a real hospital.</div>", unsafe_allow_html=True)
st.page_link("views/data_limits.py", label="Data sources, licence and limits →")

footer()
