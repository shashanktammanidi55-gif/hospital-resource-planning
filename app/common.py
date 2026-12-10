"""Shared data access, design helpers and wording for the dashboard pages."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import config as C  # noqa: E402

# ---------------------------------------------------------------- palette
TEAL, INK, MUTED, GRID = "#0F766E", "#1F2933", "#6B7785", "#E8ECF0"
UNIT_COLOURS = {
    "Emergency Department": "#A16207", "Intensive Care": "#B91C1C", "High Dependency": "#EA7C3C",
    "Medical Ward": "#1D4ED8", "Surgical Ward": "#60A5FA", "Discharge Lounge": "#9CA3AF", "Discharge": "#4B5563",
}
POLICY_COLOURS = {"FCFS": "#94A3B8", "Priority rule": TEAL}
CLASS_NAMES = {1: "1 Critical", 2: "2 Step-down", 3: "3 Urgent", 4: "4 Routine"}
EQUIPMENT = C.EQUIPMENT_TYPES
FIRST_HOUR = C.WARMUP_DAYS * 24
LAST_HOUR = C.WINDOW_DAYS * 24 - 1

DATASET_URL = "https://physionet.org/content/mimic-iv-demo/2.2/"
DOI_URL = "https://doi.org/10.13026/dp1f-ex47"
LICENCE_URL = "https://opendatacommons.org/licenses/odbl/1-0/"


# ---------------------------------------------------------------- data
def connect(readonly: bool = True) -> sqlite3.Connection:
    if readonly:
        return sqlite3.connect(f"file:{C.WAREHOUSE.as_posix()}?mode=ro", uri=True, check_same_thread=False)
    con = sqlite3.connect(C.WAREHOUSE, check_same_thread=False, timeout=10)
    con.execute("pragma journal_mode=WAL")
    return con


@st.cache_data(show_spinner=False)
def q(sql: str, params: tuple = ()) -> pd.DataFrame:
    with connect() as con:
        return pd.read_sql(sql, con, params=params)


def demo_run(scenario: str, policy: str) -> str:
    return f"{scenario}|{policy}|{C.BASE_SEED}"


@st.cache_data(show_spinner=False)
def census(scenario: str, policy: str) -> pd.DataFrame:
    return q("select * from fact_sim_census_hourly where scenario=? and policy=? order by hour", (scenario, policy))


@st.cache_data(show_spinner=False)
def demo_requests(scenario: str, policy: str) -> pd.DataFrame:
    return q("select * from fact_sim_request where run_id=?", (demo_run(scenario, policy),))


@st.cache_data(show_spinner=False)
def demo_events(scenario: str, policy: str) -> pd.DataFrame:
    return q("select t_h, event, sim_id, unit, detail from fact_sim_event where scenario=? and policy=? "
             "and event in ('request','placed','diverted','discharged') order by t_h", (scenario, policy))


# ---------------------------------------------------------------- formatting
def hour_label(h: float) -> str:
    h = int(h)
    return f"Day {h // 24 + 1}, {h % 24:02d}:00"


def shift_of(h: int) -> str:
    return "day shift" if C.DAY_SHIFT[0] <= h % 24 < C.DAY_SHIFT[1] else "night shift"


# ---------------------------------------------------------------- page furniture
CSS = """
<style>
.block-container {padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1220px;}
h1 {font-weight: 700; letter-spacing: -0.02em; margin-bottom: 0 !important;}
h2, h3 {font-weight: 650; letter-spacing: -0.01em;}
.lead {font-size: 1.08rem; color: #4B5563; margin: .25rem 0 1rem 0;}
.eyebrow {font-size: .72rem; font-weight: 700; letter-spacing: .09em; text-transform: uppercase; color: #0F766E;
          margin: 1.6rem 0 .15rem 0;}
.note {font-size: .88rem; color: #4B5563; border-left: 3px solid #E0A33B; padding: .15rem 0 .15rem .7rem;
       margin: .2rem 0 1.1rem 0;}
.note.real {border-left-color: #3B82F6;}
.tag {font-size: .68rem; font-weight: 700; letter-spacing: .05em; padding: .08rem .45rem; border-radius: 4px;
      margin-left: .35rem; vertical-align: middle;}
.tag.sim {background: #FDF1DC; color: #8A5A00;}
.tag.real {background: #E3EDFC; color: #1E4E9C;}
.alert-row {font-size: .92rem; padding: .32rem 0; border-bottom: 1px solid #EEF1F4;}
.dot {display: inline-block; width: .62rem; height: .62rem; border-radius: 50%; margin-right: .55rem;}
.dot.red {background: #DC2626;} .dot.amber {background: #F59E0B;} .dot.green {background: #10B981;}
.small {font-size: .85rem; color: #6B7785;}
.footer {font-size: .8rem; color: #6B7785; border-top: 1px solid #E8ECF0; margin-top: 2.5rem; padding-top: .8rem;}
.footer a, .note a, .small a {color: #0F766E;}
div[data-testid="stMetric"] {background: #F8FAFB; border-radius: 8px; padding: .6rem .8rem;}
div[data-testid="stMetricLabel"] p {font-size: .8rem; color: #6B7785;}
</style>
"""


def page(title: str, lead: str):
    st.markdown(CSS, unsafe_allow_html=True)
    st.title(title)
    st.markdown(f"<div class='lead'>{lead}</div>", unsafe_allow_html=True)


def section(label: str, heading: str | None = None):
    st.markdown(f"<div class='eyebrow'>{label}</div>", unsafe_allow_html=True)
    if heading:
        st.markdown(f"#### {heading}")


def note(text: str, kind: str = "sim"):
    st.markdown(f"<div class='note {kind}'>{text}</div>", unsafe_allow_html=True)


def footer():
    st.markdown(
        f"<div class='footer'>Patient data: <a href='{DATASET_URL}' target='_blank'>MIMIC-IV Clinical Database Demo "
        f"v2.2</a> (Johnson et al., 2023, <a href='{DOI_URL}' target='_blank'>doi:10.13026/dp1f-ex47</a>), used under the "
        f"<a href='{LICENCE_URL}' target='_blank'>Open Data Commons Open Database Licence v1.0</a>. "
        f"Beds, staff, equipment and the timeline are simulated. Research prototype, not for clinical use.</div>",
        unsafe_allow_html=True)


def chart(fig: go.Figure, height: int = 320, legend_below: bool = True, key: str | None = None):
    fig.update_layout(
        height=height, margin=dict(l=4, r=8, t=44 if legend_below else 28, b=4), paper_bgcolor="white",
        plot_bgcolor="white", font=dict(family="Inter, Segoe UI, Helvetica, Arial, sans-serif", size=12, color=INK),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title=None) if legend_below else None,
        hoverlabel=dict(bgcolor="white", font_size=12),
    )
    fig.update_xaxes(showgrid=False, linecolor="#CBD2D9", ticks="outside", tickcolor="#CBD2D9")
    fig.update_yaxes(gridcolor=GRID, zeroline=False)
    st.plotly_chart(fig, key=key, config={"displayModeBar": False})


def sidebar_controls(show_policy: bool = True):
    """Scenario and policy pickers shared by every page (kept in session state)."""
    st.session_state.setdefault("scenario", "Normal")
    st.session_state.setdefault("policy", "Priority rule")
    with st.sidebar:
        st.markdown("**Simulation settings**")
        st.selectbox("Scenario", list(C.SCENARIOS), key="scenario")
        st.caption(SCENARIO_SHORT[st.session_state.scenario])
        if show_policy:
            st.radio("Allocation policy", list(C.POLICIES), key="policy")
            st.caption(POLICY_SHORT[st.session_state.policy])
    return st.session_state.scenario, st.session_state.policy


SCENARIO_SHORT = {
    "Normal": "Usual demand and resources.",
    "Demand surge": "40% more admissions, same resources.",
    "Resource shortage": "Usual demand, fewer beds, nurses and equipment.",
}
POLICY_SHORT = {
    "FCFS": "First come, first served.",
    "Priority rule": "Critical first, then step-down, urgent, routine.",
}
