import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import visuals
from common import C, CLASS_NAMES, POLICY_COLOURS, chart, footer, page, q, section, sidebar_controls

page("Compare policies", "Who should get the next free bed?")
scenario, _ = sidebar_controls(show_policy=False)

section("Two ways to run the queue", "Same five patients, different order")
visuals.queue_example()
st.markdown("<div class='small'>A made-up queue. Left is served first. Both rules are then tested on the same "
            "patients, beds and staff.</div>", unsafe_allow_html=True)
st.write("")
with st.expander("What each class means"):
    st.markdown("**FCFS.** Whoever has waited longest is served first.")
    st.markdown("**Priority rule.** Requests are served by class, then by waiting time:")
    st.markdown("\n".join(f"- **{CLASS_NAMES[k]}**: {v.split(': ', 1)[1]}" for k, v in C.PRIORITY_CLASSES.items()))

s = q("select * from fact_sim_run_summary")
METRICS = {"mean_wait_h": ("Mean wait (h)", 2), "p90_wait_h": ("90th percentile wait (h)", 1),
           "share_delayed": (f"Share waiting over {C.DELAY_THRESHOLD_H} h", 3), "unmet_demand": ("Unmet demand", 1),
           "diverted": ("New admissions diverted", 1), "bed_occupancy": ("Bed occupancy", 3),
           "nurse_load": ("Nurse capacity used", 3), "equipment_use": ("Equipment use", 3)}


def ci(x):
    x = np.asarray(x, float)
    m = x.mean()
    h = 1.96 * x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else 0
    return m, m - h, m + h


sc = s[s.scenario == scenario]
f = sc[sc.policy == "FCFS"].set_index("seed")
r = sc[sc.policy == "Priority rule"].set_index("seed")

section(scenario, "Priority rule compared with FCFS")
k = st.columns(4)
for col, m, unit in [(k[0], "mean_wait_h", "h"), (k[1], "p90_wait_h", "h"), (k[2], "unmet_demand", ""),
                     (k[3], "diverted", "")]:
    a, b = f[m].mean(), r[m].mean()
    col.metric(METRICS[m][0], f"{b:.2f}{' ' + unit if unit else ''}" if m == "mean_wait_h" else f"{b:.1f}",
               delta=f"{b - a:+.2f} vs FCFS", delta_color="inverse")

section("Who waits", "Mean wait by priority class")
cols = [f"mean_wait_h_class{i}" for i in (1, 2, 3, 4)]
w = sc.groupby("policy")[cols].mean().T
w.index = [CLASS_NAMES[i] for i in (1, 2, 3, 4)]
fig = go.Figure()
for pol in C.POLICIES:
    fig.add_bar(x=w.index, y=w[pol], name=pol, marker_color=POLICY_COLOURS[pol], text=w[pol].map(lambda v: f"{v:.1f}"),
                textposition="outside")
fig.update_layout(barmode="group", yaxis_title="Hours", bargroupgap=0.08)
left, right = st.columns([1.6, 1], gap="large")
with left:
    chart(fig, height=320)
with right:
    d = r[cols] - f[cols]
    lines = []
    for i, c in enumerate(cols, start=1):
        m, lo, hi = ci(d[c].dropna())
        name = CLASS_NAMES[i].split(" ", 1)[1].lower()
        if hi < 0:
            lines.append(f"- **{name.capitalize()}** patients wait **{abs(m):.1f} h less**.")
        elif lo > 0:
            lines.append(f"- **{name.capitalize()}** patients wait **{m:.1f} h more**.")
    st.markdown("**What changes under the rule**")
    st.markdown("\n".join(lines) if lines else "No class shows a clear change in this scenario.")
    st.markdown("<div class='small'>Only changes that hold across the runs (95% confidence) are listed. "
                "A priority rule moves waiting between groups; it does not create beds.</div>", unsafe_allow_html=True)

section("All scenarios", "Pick a measure")
metric = st.selectbox("Measure", list(METRICS), format_func=lambda m: METRICS[m][0], label_visibility="collapsed")
rows = []
for (scen, pol), g in s.groupby(["scenario", "policy"]):
    m, lo, hi = ci(g[metric])
    rows.append({"scenario": scen, "policy": pol, "mean": m, "lo": lo, "hi": hi})
t = pd.DataFrame(rows)
order = list(C.SCENARIOS)
c1, c2 = st.columns(2, gap="large")
with c1:
    st.markdown("**Average, with 95% interval**")
    fig = go.Figure()
    for pol in C.POLICIES:
        tt = t[t.policy == pol].set_index("scenario").reindex(order)
        fig.add_bar(x=order, y=tt["mean"], name=pol, marker_color=POLICY_COLOURS[pol],
                    error_y=dict(type="data", symmetric=False, array=tt.hi - tt["mean"], arrayminus=tt["mean"] - tt.lo,
                                 color="#374151", thickness=1.2))
    fig.update_layout(barmode="group", yaxis_title=METRICS[metric][0])
    chart(fig, height=340)
with c2:
    st.markdown("**Every run**")
    fig = px.box(s, x="scenario", y=metric, color="policy", color_discrete_map=POLICY_COLOURS, points="all",
                 category_orders={"scenario": order})
    fig.update_traces(marker=dict(size=4, opacity=0.6))
    fig.update_layout(yaxis_title=METRICS[metric][0], xaxis_title=None)
    chart(fig, height=340)

section("Paired differences", "Priority rule minus FCFS, run by run")
rows = []
for scen in order:
    a = s[(s.scenario == scen) & (s.policy == "FCFS")].set_index("seed")
    b = s[(s.scenario == scen) & (s.policy == "Priority rule")].set_index("seed")
    for m, (label, dp) in METRICS.items():
        diff = (b[m] - a[m]).dropna()
        mm, lo, hi = ci(diff)
        rows.append({"Scenario": scen, "Measure": label, "FCFS": round(a[m].mean(), dp),
                     "Priority rule": round(b[m].mean(), dp), "Difference": round(mm, dp),
                     "95% interval": f"{lo:.{dp}f} to {hi:.{dp}f}", "Clear?": "Yes" if (lo > 0 or hi < 0) else "No"})
st.dataframe(pd.DataFrame(rows), hide_index=True, height=360)
st.markdown("<div class='small'>\"Clear\" means the interval does not cross zero. With 30 runs, even very small gaps "
            "can be clear, so check the size of the difference too.</div>", unsafe_allow_html=True)
st.download_button("Download all run results (CSV)", s.to_csv(index=False).encode(), "simulation_run_summary.csv",
                   "text/csv")

footer(("views/data_limits.py", "Data and limits", "Where do the numbers come from, and what can they not prove?"))
