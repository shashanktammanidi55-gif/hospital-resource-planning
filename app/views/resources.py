import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from common import (C, EQUIPMENT, FIRST_HOUR, LAST_HOUR, UNIT_COLOURS, census, chart, footer, page, q, section,
                    sidebar_controls)

page("Resources over time", "When do beds, nurses or equipment run short?")
scenario, policy = sidebar_controls()

cen = census(scenario, policy)
section("The month at a glance", "Fullest hour of each day")
g = cen[cen.unit.isin(C.BEDDED_UNITS) & (cen.hour <= LAST_HOUR)].assign(day=lambda d: d.hour // 24 + 1,
                                              pct=lambda d: d.beds_occupied / d.beds_capacity * 100)
g = g.pivot_table(index="unit", columns="day", values="pct", aggfunc="max").reindex(C.BEDDED_UNITS)
fig = go.Figure(go.Heatmap(z=g.values, x=g.columns, y=g.index, zmin=0, zmax=100, xgap=3, ygap=3,
                           colorscale=[[0, "#F1F8F7"], [0.5, "#8CC9C2"], [0.85, "#0F766E"], [1, "#083B37"]],
                           colorbar=dict(title="% full", thickness=10),
                           hovertemplate="%{y}, day %{x}<br>%{z:.0f}% full at the fullest hour<extra></extra>"))
fig.add_vline(x=C.WARMUP_DAYS + 0.5, line=dict(color="#6B7785", width=1.5, dash="dot"))
fig.update_layout(xaxis=dict(title="Simulated day", dtick=7, tick0=7), yaxis=dict(autorange="reversed"))
chart(fig, height=230, legend_below=False)
st.markdown("<div class='small'>Darker means fuller. Days left of the dotted line are the start-up week. "
            "Pick a unit below to see its days in detail.</div>", unsafe_allow_html=True)
st.write("")

c1, c2 = st.columns([1.4, 1], vertical_alignment="bottom")
unit = c1.segmented_control("Unit", C.BEDDED_UNITS, default="Intensive Care") or "Intensive Care"
days = c2.slider("Days", 1, C.WINDOW_DAYS, (1, C.WINDOW_DAYS))
lo, hi = (days[0] - 1) * 24, min(days[1] * 24, LAST_HOUR + 1)
c = cen[(cen.unit == unit) & (cen.hour >= lo) & (cen.hour < hi)]
x = c.hour / 24 + 1

w = c[c.hour >= FIRST_HOUR]
m = st.columns(4)
m[0].metric("Average occupancy", f"{(w.beds_occupied.sum() / max(w.beds_capacity.sum(), 1)):.0%}")
m[1].metric("Hours full", f"{(w.beds_occupied >= w.beds_capacity).mean():.0%}")
m[2].metric("Hours short of nurses", f"{(w.beds_occupied > w.nurse_capacity).mean():.0%}",
            help="More patients in beds than the nurses on shift can safely care for")
m[3].metric("Hours with someone waiting", f"{(w.waiting > 0).mean():.0%}")

section(unit, "Beds, nurse limit and waiting patients")
fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.07, row_heights=[0.45, 0.3, 0.25],
                    subplot_titles=("Beds in use", "Nurse limit", "Waiting"))
col = UNIT_COLOURS[unit]
fig.add_scatter(x=x, y=c.beds_capacity, fill="tozeroy", fillcolor="rgba(203,213,225,0.45)", line=dict(width=0),
                name="Beds available", row=1, col=1)
fig.add_scatter(x=x, y=c.beds_occupied, line=dict(color=col, width=2), name="Beds in use", row=1, col=1)
fig.add_scatter(x=x, y=c.nurse_capacity, line=dict(color="#111827", width=1.4, shape="hv"),
                name="Patients the nurses can care for", row=2, col=1)
fig.add_scatter(x=x, y=c.beds_occupied, line=dict(color=col, width=1, dash="dot"), showlegend=False, row=2, col=1)
fig.add_bar(x=x, y=c.waiting, marker_color="#DC2626", name="Patients waiting", row=3, col=1)
if lo < FIRST_HOUR:
    for r in (1, 2, 3):
        fig.add_vrect(x0=lo / 24 + 1, x1=min(FIRST_HOUR, hi) / 24 + 1, fillcolor="#9CA3AF", opacity=0.12,
                      line_width=0, row=r, col=1)
fig.update_layout(bargap=0)
fig.update_annotations(font_size=12, x=0, xanchor="left")
fig.update_xaxes(title_text="Simulated day", row=3, col=1)
chart(fig, height=570, legend_y=1.06)
st.markdown("<div class='small'>When the coloured line touches the top of the grey area, the unit is full. "
            "When it rises above the black line, there are not enough nurses.</div>", unsafe_allow_html=True)

section("Equipment", "Shared pool across the hospital")
e = cen[cen.unit.isin(EQUIPMENT) & (cen.hour >= lo) & (cen.hour < hi)]
fig = make_subplots(rows=1, cols=3, subplot_titles=EQUIPMENT)
for i, name in enumerate(EQUIPMENT, start=1):
    d = e[e.unit == name]
    fig.add_scatter(x=d.hour / 24 + 1, y=d.beds_capacity, fill="tozeroy", fillcolor="rgba(203,213,225,0.45)",
                    line=dict(width=0), showlegend=(i == 1), name="Available", row=1, col=i)
    fig.add_scatter(x=d.hour / 24 + 1, y=d.beds_occupied, line=dict(color="#475569", width=1.6), showlegend=(i == 1),
                    name="In use", row=1, col=i)
fig.update_annotations(font_size=12)
chart(fig, height=280, legend_y=1.16)

section("Resources in this scenario")
cap = q("select unit, beds, day_nurses_rostered, night_nurses_rostered, nurse_ratio from fact_bed_capacity where scenario=?",
        (scenario,))
eqn = q("select equipment_type, count(*) n from fact_equipment where scenario=? group by equipment_type", (scenario,))
a, b = st.columns([1.7, 1], gap="large")
a.dataframe(cap.rename(columns={"unit": "Unit", "beds": "Beds", "day_nurses_rostered": "Day nurses",
                                "night_nurses_rostered": "Night nurses", "nurse_ratio": "Patients per nurse"}),
            hide_index=True)
b.dataframe(eqn.rename(columns={"equipment_type": "Equipment", "n": "Items"}), hide_index=True)
st.markdown(f"<div class='small'>Sized to cover {C.CAPACITY_PERCENTILE}% of hours of expected demand. "
            f"Each nurse has a {C.ABSENCE_RATE:.0%} chance of being absent on a shift.</div>", unsafe_allow_html=True)

footer(("views/compare.py", "Compare policies", "When beds run short, who should get the next one?"))
