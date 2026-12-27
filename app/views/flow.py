import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import visuals
from common import C, UNIT_COLOURS, chart, footer, page, q, section

page("Patient flow", "Which routes do patients take, and how long do they stay?")

steps = q("select * from fact_pathway_step")
adm = q("select * from fact_admission")
steps = steps[~steps.unit.isin(["Unknown"])]

k = st.columns(4)
k[0].metric("Admissions", len(adm))
k[1].metric("Emergency admissions", f"{adm.is_emergency.mean():.0%}")
k[2].metric("Used intensive care", f"{adm.uses_icu.astype(bool).mean():.0%}")
k[3].metric("Median stay", f"{adm.los_h.median() / 24:.1f} days")

section("Common routes", "Six routes that cover most stays")
beds_only = steps[steps.unit != "Discharge Lounge"]
covered = visuals.routes(beds_only)
st.html(visuals.key([(UNIT_COLOURS[u], u) for u in C.UNIT_ORDER]))
st.markdown(f"<div class='small'>These six routes cover {covered} of {beds_only.hadm_id.nunique()} hospital stays. "
            f"Bar length is the typical (median) time in each unit.</div>", unsafe_allow_html=True)

section("Journeys", "Every route, move by move")
max_steps = st.select_slider("Steps to show", options=[2, 3, 4, 5], value=3, width=420)
paths = steps.sort_values(["hadm_id", "step"]).groupby("hadm_id").unit.apply(list)
ENDS = ("Discharge", "More moves")
links = {}
for p in paths:
    p = [u for u in p if u != "Discharge Lounge"]
    p = p[:max_steps] + ["More moves" if len(p) > max_steps else "Discharge"]
    for i in range(len(p) - 1):
        key = (f"{p[i]}|{i + 1}", p[i + 1] if p[i + 1] in ENDS else f"{p[i + 1]}|{i + 2}")
        links[key] = links.get(key, 0) + 1
nodes = sorted({n for k_ in links for n in k_}, key=lambda n: (n in ENDS, n.split("|")[-1], n))
idx = {n: i for i, n in enumerate(nodes)}


def tint(node, alpha=0.26):
    """Band colour: the unit the patients are leaving."""
    c = UNIT_COLOURS.get(node.split("|")[0], "#4B5563").lstrip("#")
    return f"rgba({int(c[:2], 16)},{int(c[2:4], 16)},{int(c[4:], 16)},{alpha})"


fig = go.Figure(go.Sankey(
    arrangement="snap",
    node=dict(label=[n.split("|")[0] for n in nodes], color=[UNIT_COLOURS.get(n.split("|")[0], "#4B5563") for n in nodes],
              pad=16, thickness=14, line=dict(width=0)),
    link=dict(source=[idx[a] for a, b in links], target=[idx[b] for a, b in links], value=list(links.values()),
              color=[tint(a) for a, b in links],
              hovertemplate="%{source.label} to %{target.label}: %{value} stays<extra></extra>")))
chart(fig, height=430, legend_below=False)
st.markdown("<div class='small'>Read left to right: each column is the next move. Thicker bands mean more admissions, "
            "and the colour shows the unit they are leaving. "
            "Time in the discharge lounge is left out because it needs no bed.</div>", unsafe_allow_html=True)

c1, c2 = st.columns(2, gap="large")
with c1:
    section("Length of stay", "Days spent in each unit")
    s = steps[steps.unit.isin(C.UNIT_ORDER)].copy()
    s["days"] = s.duration_h / 24
    fig = px.box(s, x="unit", y="days", color="unit", color_discrete_map=UNIT_COLOURS, points=False,
                 category_orders={"unit": C.UNIT_ORDER})
    fig.update_layout(showlegend=False, xaxis_title=None, yaxis_title="Days")
    fig.update_xaxes(tickvals=C.UNIT_ORDER, ticktext=[u.replace(" ", "<br>") for u in C.UNIT_ORDER], tickangle=0)
    fig.update_yaxes(range=[0, s.days.quantile(0.97)])
    chart(fig, height=330, legend_below=False)
    med = s.groupby("unit").days.median()
    st.markdown(f"<div class='small'>Median: intensive care {med['Intensive Care']:.1f} days, medical ward "
                f"{med['Medical Ward']:.1f}, emergency department {med['Emergency Department'] * 24:.0f} hours.</div>",
                unsafe_allow_html=True)
with c2:
    section("Arrivals", "When admissions start")
    a = adm.assign(hour=adm.arrival_hour_of_day.astype(int))
    a["type"] = a.is_emergency.astype(bool).map({True: "Emergency or urgent", False: "Planned or observation"})
    g = a.groupby(["hour", "type"]).size().reset_index(name="admissions")
    fig = px.bar(g, x="hour", y="admissions", color="type", color_discrete_sequence=["#B91C1C", "#CBD5E1"])
    fig.update_layout(xaxis_title="Hour of day", yaxis_title="Admissions", bargap=0.15)
    chart(fig, height=330)
    st.markdown("<div class='small'>Most admissions start between noon and 10 pm.</div>", unsafe_allow_html=True)

section("Equipment needs", "Share of stays needing each item")
need = steps[steps.unit.isin(C.BEDDED_UNITS)].groupby("unit")[["needs_ventilator", "needs_monitor", "needs_pump"]] \
    .mean().reindex(C.BEDDED_UNITS) * 100
need.columns = ["Ventilator", "Cardiac monitor", "Infusion pump"]
fig = px.bar(need.reset_index().melt(id_vars="unit", var_name="Equipment", value_name="share"), x="unit", y="share",
             color="Equipment", barmode="group", color_discrete_sequence=["#475569", "#B91C1C", "#60A5FA"])
fig.update_layout(xaxis_title=None, yaxis_title="% of stays", legend_title=None)
chart(fig, height=300)
st.markdown("<div class='small'>Ventilator use comes from the records. Monitor and pump needs follow simple stated "
            "rules (see Data and limits).</div>", unsafe_allow_html=True)

footer(("views/resources.py", "Resources over time", "When do beds, nurses or equipment run short?"))
