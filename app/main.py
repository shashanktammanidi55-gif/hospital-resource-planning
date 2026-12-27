"""Entry point: streamlit run app/main.py"""
import streamlit as st

st.set_page_config(page_title="Hospital Resource Planning", layout="wide")

# keep the chosen scenario and policy when moving through pages that do not show the pickers
for name in ("scenario", "policy"):
    if name in st.session_state:
        st.session_state[name] = st.session_state[name]

pages = {
    "Introduction": [st.Page("views/home.py", title="Overview", default=True)],
    "Dashboard": [
        st.Page("views/glance.py", title="1  Hospital now"),
        st.Page("views/flow.py", title="2  Patient flow"),
        st.Page("views/resources.py", title="3  Resources over time"),
        st.Page("views/compare.py", title="4  Compare policies"),
    ],
    "Evidence": [st.Page("views/data_limits.py", title="5  Data and limits")],
}
st.navigation(pages, expanded=True).run()
