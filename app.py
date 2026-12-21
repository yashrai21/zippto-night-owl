"""Zippto Night Owl - Streamlit entry point.   streamlit run app.py"""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent))

st.set_page_config(page_title="Zippto Night Owl", page_icon="🦉", layout="wide", initial_sidebar_state="expanded")

pages = [
    st.Page("pages/01_Executive_Overview.py", title="Executive overview", icon=":material/insights:", default=True),
    st.Page("pages/02_Data_Quality.py", title="Data quality & cleaning", icon=":material/rule:"),
    st.Page("pages/03_Revenue_Performance.py", title="Revenue & performance", icon=":material/payments:"),
    st.Page("pages/04_Unit_Economics.py", title="Unit economics", icon=":material/calculate:"),
    st.Page("pages/05_Customer_Analytics.py", title="Customer analytics", icon=":material/group:"),
    st.Page("pages/06_Experiment_Analysis.py", title="Experiment analysis", icon=":material/science:"),
    st.Page("pages/07_AI_Insights.py", title="Insights, forecast & ask the data", icon=":material/forum:"),
]
st.sidebar.markdown("## 🦉 Zippto Night Owl")
st.sidebar.caption("Are late-night orders making or losing money?")
st.navigation(pages).run()
