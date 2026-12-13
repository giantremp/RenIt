"""Apartment profile, opened from an apartment list, a chart or a notification."""
import streamlit as st
from cockpit import ui, profile

D = ui.data()
role = ui.role()
back = "cockpit/views/portfolio.py" if role == ui.PM else "cockpit/views/family_portfolio.py"
unit_id = st.session_state.get("unit")
if unit_id not in set(D["units"]["unit_id"]):
    st.switch_page(back)

ui.setup(unit_id)
with st.container(horizontal_alignment="right"):
    st.page_link(back, label="Back to the list", icon=":material/arrow_back:")
profile.apartment_profile(D, unit_id, editable=role == ui.PM)
