"""Portfolio management, renovation cockpit: available capital, invest or hold, selected apartments."""
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from cockpit import ui

D = ui.data(); k = D["kpi"]; u = D["units"]; ev = D["option_eval"]
rate = ui.get_required_return(k["discount_rate"])               # released by the family, base case 4 %
if abs(rate - float(k["discount_rate"])) > 1e-9:
    ev = ui.reprice(ev, rate)
ui.setup("Renovation cockpit")
if ui.is_filtered():
    st.markdown(f'<div class="filterbar">The renovation plan covers the whole portfolio, the filter ({ui.filter_text()}) does not apply here.</div>',
                unsafe_allow_html=True)

family_capital = int(ui.get_capital(k["default_capital_chf"]))
TYPES = {"Kitchen": ["O2", "O5"], "Bathroom": ["O3"], "Kitchen and bath": ["O4"], "Interiors": ["O1"], "Full renovation": ["O6"]}
state = st.session_state
state.setdefault("types", list(TYPES))
state.setdefault("capital", family_capital)                  # starts with the amount the family released
chosen = [o for t in (state["types"] or []) for o in TYPES[t]]
need = float(ui.fund(ev, 1e12, chosen)["capex_chf"].sum())   # all renovations that clear the hurdle
rec = ui.fund(ev, state["capital"], chosen)
f = rec[rec["funded"]]


def nry(x):
    C = x["C_chf"].sum()
    return (x["A_chf_year"].sum() - x["B_chf_year"].sum()) / C if C else np.nan


ui.kpi_row([("Renovation candidates", f"{len(rec)}", ui.rule_note(rec, rate), "key"),
            ("Potential yield", ui.pct(nry(rec)), ui.chip(f"required {ui.pct(rate)}", nry(rec) >= rate) + " after depreciation" if len(rec) else "", "accent"),
            ("Average investment", ui.chf(rec["capex_chf"].mean()) if len(rec) else "–", "per apartment", ""),
            ("Expected additional rent", ui.chf(rec["A_chf_year"].sum()), ui.chip("per year", True), "")])
st.write("")

with st.container(border=True):
    scenario = int(state["capital"]) != family_capital
    ui.widget_head("Available capital", f"Released by the family: <b>{ui.chf(family_capital)}</b> " +
                   (f'<span class="chip down">scenario {ui.chf(state["capital"])}, not released</span>' if scenario
                    else '<span class="chip up">released budget</span>'))
    c = st.columns([2.2, 1], gap="large")
    with c[0]:
        st.number_input("Capital in CHF", min_value=0, max_value=5_000_000, step=50_000, key="capital")
        with st.container(horizontal=True):
            # rounded up, so the amount always covers the last renovation
            st.button("All profitable renovations", on_click=lambda: state.update(capital=int(np.ceil(need / 100) * 100)))
            st.button("Released by the family", on_click=lambda: state.update(capital=family_capital))
        st.pills("Type of investment", list(TYPES), selection_mode="multi", key="types")
    with c[1]:
        ui.rows([("Required return", ui.pct(rate) + (" (set by the family)" if abs(rate - float(k["discount_rate"])) > 1e-9 else "")),
                 ("Used for", "NPV and hurdle"), ("Horizon", "up to 20 years")])
st.write("")

with st.container(border=True):
    invest = len(f) > 0 and nry(f) >= rate
    h = st.columns([4, 1])
    with h[0]:
        ui.widget_head("Should we invest?")
    h[1].markdown(f'<div style="text-align:right"><span class="chip {"up" if invest else "down"}" style="font-size:var(--fs-body);padding:2px 12px">'
                  f'{"Invest" if invest else "Hold"}</span></div>', unsafe_allow_html=True)
    if len(rec) == 0:
        st.markdown('<p class="text">No apartment clears the hurdle with the chosen types of investment.</p>', unsafe_allow_html=True)
    else:
        tail = "The rest stays on the watchlist." if len(f) < len(rec) else "More capital would not add return."
        st.markdown(f'<p class="text">The funded apartments return <b>{ui.pct(nry(f))}</b> per year on the capital, against the required return of '
                    f'{ui.pct(rate)}. The capital funds <b>{len(f)} of {len(rec)}</b> apartments. {tail}</p>', unsafe_allow_html=True)
        st.write("")
        left = state["capital"] - f["capex_chf"].sum()
        ui.minis([("Funded", f"{len(f)} of {len(rec)}"), ("Capital used", ui.chf(f["capex_chf"].sum())),
                  ("Unused capital", ui.chf(left)),
                  ("Added rent per year", f'<span style="color:{ui.POSITIV}">{ui.chf(f["A_chf_year"].sum())}</span>'),
                  ("Expected NPV", f'<span style="color:{ui.POSITIV}">{ui.chf(f["npv_chf"].sum())}</span>')])
        st.write("")
        cov = f["capex_chf"].sum() / rec["capex_chf"].sum()
        st.progress(min(cov, 1.0), text=f"Share of the capital need covered: {ui.pct(cov, 0)}")
st.write("")

if len(rec):
    ui.selected_apartments(rec)
