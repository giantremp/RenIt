"""Family, current portfolio: what we own and every apartment. Follows the filter: click a slice of the portfolio mix."""
import pandas as pd
import plotly.express as px
import streamlit as st
from cockpit import ui

D = ui.data(); k = D["kpi"]; U = D["units"]; ev = D["option_eval"]
ui.setup("Current portfolio")
ui.filter_bar(U)
u = ui.apply_filters(U)
if u.empty:
    st.info("No apartment matches the filter.")
    st.stop()
let = u[u["occupancy_status"] != "vacant"]
ui.kpi_row([("Apartments", f"{len(u)}", f"in {u['building_id'].nunique()} properties", "key"),
            ("Rentable area", f"{u['rentable_m2'].sum():,.0f} m²",
             f"rent CHF {let['current_rent_chf_month'].sum() / let['rentable_m2'].sum():.2f} per m² and month" if len(let) else "no let apartment", ""),
            ("Average rent", ui.chf(let["current_rent_chf_month"].mean()), "per apartment and month", ""),
            ("Average size", f"{u['rentable_m2'].mean():.0f} m²", f"{u['rooms'].mean():.1f} rooms on average", "")])
st.write("")


with st.container(border=True):
    ui.widget_head("Portfolio mix")
    c = st.columns(3)
    for col, (field, title, colors, order) in zip(c, [("region", "Location", ui.REGION_COLORS, [r for r in ui.REGION_COLORS if r in set(U["region"])]),
                                                      ("type", "Apartment type", ui.ROOM_COLORS, list(ui.ROOM_COLORS)),
                                                      ("rating", "Rating", ui.RATING_COLORS, ui.RATINGS)]):
        with col:
            ui.sub_head(title)
            base = ui.apply_filters(U, skip=(field,))
            evt = ui.pie(base.assign(n=1), field, "n", ui.highlight(order, field, colors), 260, key=f"fam_{field}", order=order, field=field)
            ui.click_to_filter(evt, field, "customdata")
st.write("")
with st.container(border=True):
    ui.apartment_list(D, "family", rating_note=False, units=u)
