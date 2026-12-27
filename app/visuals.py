"""HTML and SVG visuals: patient journey, bed map, common routes and the queue example."""
from base64 import b64encode
from html import escape

import pandas as pd
import streamlit as st

from common import CLASS_NAMES, UNIT_COLOURS

ICONS = {
    "person": "<circle cx='12' cy='7' r='4'/><path d='M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7'/>",
    "clock": "<circle cx='12' cy='12' r='9'/><path d='M12 7v5l3.5 2'/>",
    "bed": "<path d='M3 19V6M3 15h18v4M21 15v-2a3 3 0 0 0-3-3h-8v5'/><circle cx='6.5' cy='11.5' r='1.6'/>",
    "nurse": "<circle cx='10' cy='7' r='4'/><path d='M2.5 21c0-4.4 3.4-7 7.5-7 1.4 0 2.7.3 3.8.8M18.5 14v7M15 17.5h7'/>",
    "equipment": "<path d='M2 12h4.5l2.5-7 5 14 2.5-7H22'/>",
    "leave": "<path d='M13 4h6v16h-6M4 12h10M10.5 8.5 14 12l-3.5 3.5'/>",
}
CLASS_COLOURS = {1: "#0B4F4A", 2: "#0F766E", 3: "#5FB3AA", 4: "#CFE8E4"}


def icon(name: str, size: int = 26, colour: str = "#0F766E") -> str:
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='48' height='48' fill='none' "
           f"stroke='{colour}' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round'>{ICONS[name]}</svg>")
    return f"<img alt='' width='{size}' height='{size}' src='data:image/svg+xml;base64,{b64encode(svg.encode()).decode()}'>"


def key(items) -> str:
    """Legend row: (css class or colour, label)."""
    out = ""
    for look, label in items:
        mark = f"style='background:{look}'" if look.startswith("#") else f"class='bed {look}'"
        mark = mark.replace("class='bed", "class='key-mark bed") if "class=" in mark else f"class='key-mark' {mark}"
        out += f"<span><i {mark}></i>{escape(label)}</span>"
    return f"<div class='key'>{out}</div>"


def journey():
    """The question behind the dashboard, drawn as one patient's path."""
    def stop(ic, title, text):
        return f"<div class='stop'><div class='disc'>{icon(ic, 30)}</div><b>{title}</b><p>{text}</p></div>"

    checks = "".join(f"<div class='check'>{icon(i, 22, '#FFFFFF')}<span>{t}</span></div>" for i, t in
                     [("bed", "Is a bed free?"), ("nurse", "Is a nurse free?"), ("equipment", "Is the equipment free?")])
    st.html("<div class='journey'>"
            + stop("person", "Arrives", "A patient needs a place on a unit")
            + stop("clock", "Waits", "Joins the queue for that unit")
            + f"<div class='stop wide'><div class='checks'>{checks}</div><b>All three must be yes</b>"
              "<p>One missing item keeps the patient waiting</p></div>"
            + stop("bed", "Moves in", "Uses the bed, nurse time and equipment")
            + stop("leave", "Leaves", "Frees everything for the next patient")
            + "</div>")


def bed_map(beds: pd.DataFrame):
    """One tile per bed. A free bed is ready only when a nurse can take another patient."""
    cards = ""
    for r in beds.itertuples():
        total, used = int(r.beds_capacity), int(r.beds_occupied)
        free = max(total - used, 0)
        ready = min(free, max(int(r.nurse_capacity - used), 0))
        colour = UNIT_COLOURS[r.unit]
        tiles = f"<i class='bed' style='background:{colour}'></i>" * used + "<i class='bed ready'></i>" * ready \
            + "<i class='bed blocked'></i>" * (free - ready)
        if free == 0:
            state = "<span class='dot red'></span>Full"
        elif ready == 0:
            state = "<span class='dot amber'></span>Beds free, no nurse"
        else:
            state = f"<span class='dot green'></span>Room for {ready}"
        n = int(r.waiting)
        queue = f"<div class='queue'>{icon('person', 17, '#B45309') * min(n, 12)}<span>{n} waiting</span></div>" if n else \
            "<div class='queue none'>Nobody waiting</div>"
        cards += (f"<div class='unit' style='border-top-color:{colour}'><b>{r.unit}</b><div class='state'>{state}</div>"
                  f"<div class='beds' role='img' aria-label='{used} of {total} beds in use, {ready} ready'>{tiles}</div>"
                  f"<div class='count'>{used} of {total} beds in use</div>{queue}</div>")
    st.html(f"<div class='map'>{cards}</div>" + key([("used", "In use (unit colour)"), ("ready", "Free, with a nurse"),
                                                     ("blocked", "Free, but no nurse")]))


def duration(h: float) -> str:
    return f"{h:.0f} hours" if h < 36 else f"{h / 24:.1f} days"


def routes(steps: pd.DataFrame, top: int = 6):
    """The most common pathways, with typical (median) time in each unit."""
    s = steps.sort_values(["hadm_id", "step"])
    path = s.groupby("hadm_id").unit.agg(tuple)
    counts = path.value_counts().head(top)
    rows = []
    for route, n in counts.items():
        d = s[s.hadm_id.isin(path[path == route].index)].copy()
        d["pos"] = d.groupby("hadm_id").cumcount()
        rows.append((route, int(n), d.groupby("pos").duration_h.median().tolist()))
    longest = max(sum(t) for _, _, t in rows)
    html = ""
    for route, n, times in rows:
        bars = "".join(f"<i style='width:{t / longest * 100:.2f}%;background:{UNIT_COLOURS[u]}' "
                       f"title='{u}: {duration(t)}'></i>" for u, t in zip(route, times))
        words = " <em>then</em> ".join(f"{u} <span>{duration(t)}</span>" for u, t in zip(route, times))
        html += (f"<div class='route'><div class='n'><b>{n}</b>stays</div>"
                 f"<div class='track'><div class='words'>{words}</div><div class='bar'>{bars}</div></div></div>")
    st.html(html)
    return counts.sum()


def queue_example():
    """Same five made-up patients, two serving orders."""
    people = [("A", 4, 9), ("B", 3, 7), ("C", 2, 5), ("D", 1, 2), ("E", 3, 1)]
    orders = [("First come, first served", "Longest wait goes first", sorted(people, key=lambda p: -p[2])),
              ("Priority rule", "Most urgent class goes first, then longest wait", sorted(people, key=lambda p: (p[1], -p[2])))]
    html = ""
    for name, text, order in orders:
        chips = "".join(
            f"<div class='chip' style='background:{CLASS_COLOURS[c]};color:{'#fff' if c < 3 else '#12302D'}'>"
            f"<b>{p}</b><span>{CLASS_NAMES[c].split(' ', 1)[1]}</span><small>waited {w} h</small></div>"
            for p, c, w in order)
        html += f"<div class='line'><div class='who'><b>{name}</b><span>{text}</span></div><div class='chips'>{chips}</div></div>"
    st.html(f"<div class='queue-demo'>{html}</div>")
