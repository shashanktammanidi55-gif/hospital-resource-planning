import time

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import live
import visuals
from common import (C, CLASS_NAMES, EQUIPMENT, FIRST_HOUR, LAST_HOUR, UNIT_COLOURS, census, chart, demo_events,
                    demo_requests, footer, hour_label, note, page, section, shift_of, sidebar_controls)

page("Hospital now", "Where is there room for the next patient, and who is waiting?")
scenario, policy = sidebar_controls()
live.ensure_tables()

with st.sidebar:
    st.markdown("**Alert levels**")
    amber = st.slider("Warn when a unit is this full (%)", 70, 100, int(C.ALERT_BED_AMBER * 100), 5) / 100
    wait_alert = st.slider("Warn when a wait passes (hours)", 1, 12, C.DELAY_THRESHOLD_H)
    equip_alert = st.slider("Warn when free equipment is at or below", 0, 5, C.ALERT_EQUIPMENT_FREE)
    unit_filter = st.multiselect("Units", C.BEDDED_UNITS, default=C.BEDDED_UNITS)


cen = census(scenario, policy)
req = demo_requests(scenario, policy)
evs = demo_events(scenario, policy)
# Pseudonymous labels: dataset admission IDs are never shown on screen.
PID = {sid: f"P{i + 1:03d}" + ("s" if sid.startswith("S") else "") for i, sid in enumerate(sorted(req.sim_id.unique()))}

# ------------------------------------------------------------ time controls
if "hour" not in st.session_state:          # open on the busiest hour after warm-up, so alerts are visible
    busy = cen[(cen.hour >= FIRST_HOUR) & cen.unit.isin(C.BEDDED_UNITS)].groupby("hour").waiting.sum()
    st.session_state.hour = int(busy.idxmax()) if busy.max() > 0 else FIRST_HOUR + 13
st.session_state.setdefault("playing", False)
st.session_state.setdefault("live_sid", None)


def set_hour(h):
    st.session_state.hour = int(min(max(h, 0), LAST_HOUR))


playing = st.session_state.playing
c1, c2, c3, c4, c5, c6 = st.columns([1.1, 1.6, .8, .8, 1, 1], vertical_alignment="bottom")
day = c1.number_input("Day", 1, C.WINDOW_DAYS, st.session_state.hour // 24 + 1, disabled=playing)
hr = c2.slider("Hour", 0, 23, st.session_state.hour % 24, disabled=playing)
if not playing:
    set_hour((day - 1) * 24 + hr)
if c3.button("Back 1 h", disabled=playing, width="stretch"):
    set_hour(st.session_state.hour - 1); st.rerun()
if c4.button("Next 1 h", disabled=playing, width="stretch"):
    set_hour(st.session_state.hour + 1); st.rerun()
speed = c5.selectbox("Speed", [1, 2, 4], format_func=lambda x: f"{x} h per second", disabled=playing)
if not playing:
    if c6.button("Play", type="primary", width="stretch", help="Replay hours as they are written to the warehouse"):
        sid = live.new_session_id()
        w = live.Writer(sid, scenario, policy, st.session_state.hour, LAST_HOUR, speed)
        w.start()
        st.session_state.update(playing=True, live_sid=sid, writer=w, delays=[])
        st.rerun()
else:
    if c6.button("Pause", width="stretch"):
        st.session_state.writer.stop_flag.set()
        st.session_state.playing = False
        st.rerun()


# ------------------------------------------------------------ state at an hour
def waiting_at(h):
    w = req[(req.ready_h <= h) & (req.placed_h.isna() | (req.placed_h > h)) &
            (req.diverted_h.isna() | (req.diverted_h > h))].copy()
    w["waiting_h"] = h - w.ready_h
    return w.sort_values("waiting_h", ascending=False)


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def alerts_at(snap):
    out = []
    for r in snap.itertuples():
        if r.unit not in C.BEDDED_UNITS or r.unit not in unit_filter:
            continue
        free = r.beds_capacity - r.beds_occupied
        if free <= 0:
            out.append(("red", f"<b>{r.unit}</b> is full."))
        elif r.beds_occupied / r.beds_capacity >= amber:
            out.append(("amber", f"<b>{r.unit}</b> is {r.beds_occupied / r.beds_capacity:.0%} full, "
                                 f"{plural(free, 'bed')} free."))
        if r.beds_occupied > r.nurse_capacity:
            out.append(("red", f"<b>{r.unit}</b> is short of nurses: {int(r.nurses_available)} on shift for "
                               f"{r.beds_occupied} patients."))
        elif r.beds_occupied >= r.nurse_capacity and r.waiting and free > 0:
            out.append(("amber", f"<b>{r.unit}</b> has free beds but no nurse capacity to fill them."))
        if r.waiting and r.longest_wait_h >= wait_alert:
            out.append(("red", f"<b>{r.unit}</b>: {plural(int(r.waiting), 'patient')} waiting, "
                               f"longest {r.longest_wait_h:.1f} h."))
    for r in snap.itertuples():
        if r.unit in EQUIPMENT:
            free = r.beds_capacity - r.beds_occupied
            if free <= 0:
                out.append(("red", f"No <b>{r.unit.lower()}</b> free."))
            elif free <= equip_alert:
                out.append(("amber", f"Only {free} <b>{r.unit.lower()}</b> free."))
    return sorted(out, key=lambda x: x[0] != "red")


def render(h, delay_ms=None):
    snap = cen[cen.hour == h]
    beds = snap[snap.unit.isin(C.BEDDED_UNITS) & snap.unit.isin(unit_filter)]
    eq = snap[snap.unit.isin(EQUIPMENT)].set_index("unit")
    w = waiting_at(h)
    w = w[w.unit.isin(unit_filter)]

    st.markdown(f"### {hour_label(h)}, {shift_of(h)}" + ("  ·  warm-up" if h < FIRST_HOUR else ""))
    k = st.columns(6)
    k[0].metric("Free beds", int((beds.beds_capacity - beds.beds_occupied).sum()),
                help=f"Out of {int(beds.beds_capacity.sum())} beds")
    k[1].metric("Waiting", len(w), help="Patients ready to move into a bed")
    k[2].metric("Longest wait", f"{w.waiting_h.max():.1f} h" if len(w) else "0 h")
    k[3].metric("Nurses on shift", int(beds.nurses_available.sum()),
                help=f"Enough for {int(beds.nurse_capacity.sum())} patients")
    k[4].metric("Ventilators free", int(eq.loc["Ventilator", "beds_capacity"] - eq.loc["Ventilator", "beds_occupied"]),
                help=f"Out of {int(eq.loc['Ventilator', 'beds_capacity'])}")
    if delay_ms is not None:
        k[5].metric("Update delay", f"{delay_ms:,.0f} ms", help="From warehouse write to screen")
    else:
        k[5].metric("Diverted so far", int(((req.diverted_h.notna()) & (req.diverted_h <= h)).sum()),
                    help="New admissions sent to another hospital")

    section("Bed map", "Every bed, unit by unit")
    if len(beds):
        visuals.bed_map(beds.set_index("unit").reindex([u for u in C.BEDDED_UNITS if u in unit_filter]).reset_index())
    else:
        st.markdown("Pick at least one unit in the sidebar.")

    left, right = st.columns([1, 1.25], gap="large")
    with left:
        section("Alerts")
        al = alerts_at(snap)
        if not al:
            st.markdown("<div class='alert-row'><span class='dot green'></span>All units have room.</div>",
                        unsafe_allow_html=True)
        for level, text in al[:7]:
            st.markdown(f"<div class='alert-row'><span class='dot {level}'></span>{text}</div>", unsafe_allow_html=True)
        if len(al) > 7:
            st.markdown(f"<div class='small'>and {len(al) - 7} more</div>", unsafe_allow_html=True)
    with right:
        section("Beds by unit")
        b = beds.set_index("unit").reindex([u for u in C.BEDDED_UNITS if u in unit_filter])
        fig = go.Figure()
        fig.add_bar(y=b.index, x=b.beds_occupied, orientation="h", name="Occupied",
                    marker_color=[UNIT_COLOURS[u] for u in b.index], text=b.beds_occupied, textposition="inside",
                    insidetextanchor="middle")
        fig.add_bar(y=b.index, x=b.beds_capacity - b.beds_occupied, orientation="h", name="Free",
                    marker_color="#E5E9EE", text=b.beds_capacity - b.beds_occupied, textposition="inside")
        fig.add_scatter(y=b.index, x=b.nurse_capacity.clip(upper=b.beds_capacity * 1.15), mode="markers",
                        name="Nurse limit", marker=dict(symbol="line-ns-open", size=24, color="#111827",
                                                        line=dict(width=3, color="#111827")))
        fig.update_layout(barmode="stack", yaxis=dict(autorange="reversed"))
        chart(fig, height=240, key=f"units{h}")
        st.markdown("<div class='small'>A free bed can only be used if it sits left of the black nurse limit.</div>",
                    unsafe_allow_html=True)

    section("Last 24 hours", "How full each unit has been")
    lo = max(h - 23, 0)
    t = cen[(cen.hour >= lo) & (cen.hour <= h) & cen.unit.isin(unit_filter) & cen.unit.isin(C.BEDDED_UNITS)].copy()
    t["pct"] = t.beds_occupied / t.beds_capacity * 100
    grid = t.pivot(index="unit", columns="hour", values="pct").reindex([u for u in C.BEDDED_UNITS if u in unit_filter])
    fig = go.Figure(go.Heatmap(z=grid.values, x=[f"{int(c) % 24:02d}" for c in grid.columns], y=grid.index,
                               zmin=40, zmax=100, colorscale=[[0, "#ECFDF5"], [0.6, "#FDE68A"], [0.85, "#F59E0B"],
                                                              [1, "#B91C1C"]],
                               colorbar=dict(title="% full", thickness=10), xgap=2, ygap=2,
                               hovertemplate="%{y}, %{x}:00<br>%{z:.0f}% full<extra></extra>"))
    fig.update_layout(xaxis_title="Hour of day", xaxis_type="category", yaxis=dict(autorange="reversed"))
    chart(fig, height=210, legend_below=False, key=f"heat{h}")

    c1, c2 = st.columns([1, 1.35], gap="large")
    with c1:
        section("Equipment", "Shared across the hospital")
        e = eq.reindex(EQUIPMENT)
        fig = go.Figure()
        fig.add_bar(x=e.index, y=e.beds_occupied, name="In use", marker_color="#475569")
        fig.add_bar(x=e.index, y=e.beds_capacity - e.beds_occupied, name="Free", marker_color="#CBD5E1")
        fig.update_layout(barmode="stack")
        chart(fig, height=250, key=f"eq{h}")
    with c2:
        section("Waiting list", "Longest wait first")
        if len(w):
            show = pd.DataFrame({"Patient": w.sim_id.map(PID), "Needs a bed in": w.unit, "Coming from": w.from_unit,
                                 "Priority": w.priority_class.map(CLASS_NAMES), "Waiting (h)": w.waiting_h.round(1)})
            st.dataframe(show.head(10), hide_index=True, height=250)
            st.markdown("<div class='small'>Patient labels are made up by the dashboard. An 's' marks an extra "
                        "surge admission.</div>", unsafe_allow_html=True)
        else:
            st.markdown("Nobody is waiting at this hour.")

    ev = evs[(evs.t_h > h - 12) & (evs.t_h <= h + 0.999)].tail(12).iloc[::-1]
    if len(ev):
        with st.expander("Event log, last 12 hours"):
            st.dataframe(pd.DataFrame({
                "Time": ev.t_h.map(lambda x: f"Day {int(x // 24) + 1}, {int(x % 24):02d}:{int((x % 1) * 60):02d}"),
                "Event": ev.event, "Patient": ev.sim_id.map(PID).fillna(""), "Unit": ev.unit, "Detail": ev.detail}),
                hide_index=True)


with st.expander("How to use this page"):
    st.markdown("""
1. Pick a day and hour, or press **Play** to watch the hours go by.
2. Read the numbers, then the bed map. Outlined tiles are beds a patient could use now.
3. Red alerts need action now. Amber alerts are early warnings.
4. Use the waiting list to see who is affected.
""")

if st.session_state.playing:
    @st.fragment(run_every=C.DASHBOARD_REFRESH_S)
    def live_view():
        row = live.latest(st.session_state.live_sid)
        if row is None:
            st.markdown("Starting replay...")
            return
        sim_hour, written_at = row
        render(int(sim_hour), st.session_state.delays[-1] if st.session_state.delays else None)
        shown = time.time()
        live.record_delay(st.session_state.live_sid, int(sim_hour), written_at, shown, C.DASHBOARD_REFRESH_S)
        st.session_state.delays.append((shown - written_at) * 1000)
        st.session_state.hour = int(sim_hour)
        d = pd.Series(st.session_state.delays)
        note(f"Live replay. Average update delay {d.mean():,.0f} ms over {len(d)} refreshes "
             f"(the screen checks for new data every {C.DASHBOARD_REFRESH_S:.0f} s).", "real")
        if sim_hour >= LAST_HOUR:
            st.session_state.playing = False
    live_view()
else:
    render(st.session_state.hour)

footer(("views/flow.py", "Patient flow", "Where do these patients come from, and where do they go?"))
