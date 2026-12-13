"""Portfolio management, current portfolio: KPIs and the list of the apartments of the selection (filter on top)."""
import streamlit as st
from cockpit import ui

D = ui.data(); k = D["kpi"]; U = D["units"]
ui.setup("Current portfolio")
ui.filter_bar(U)
u = ui.apply_filters(U)
q = ui.kpis(u, k)
ui.kpi_row([("Apartments", f"{q['units']}", f"in {q['buildings']} properties", "key"),
            ("Net yield", ui.pct(q["net_yield"]), f"gross {ui.pct(q['gross_yield'])}", ""),
            ("Annual rent", ui.chf(q["rent_roll_chf_year"]), f"market rent {ui.chf(q['market_rent_l1_chf_year'])}", ""),
            ("Rentable area", f"{q['rentable_m2']:,.0f} m²", f"CHF {q['avg_rent_chf_m2_month']:.2f} per m² and month", ""),
            ("Renovation candidates", f"{int(u['is_candidate'].sum())}", "renovation pays off", "accent")])
st.write("")
with st.container(border=True):
    ui.apartment_list(D, "pm", units=u)
