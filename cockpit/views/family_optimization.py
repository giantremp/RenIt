"""Family, portfolio optimization: how much should we invest in renovations, and what does it earn?
The family enters an amount; the cockpit funds the best renovations first (same ranking as portfolio management) and shows
yield, added rent, value created and payback. Release hands the amount to portfolio management."""
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from cockpit import ui

D = ui.data(); k = D["kpi"]; u = D["units"]; ev = D["option_eval"]
ui.setup("Portfolio optimization")
opex, base_rate = float(k["opex_share_non_recoverable"]), float(k["discount_rate"])
released = ui.get_capital(k["default_capital_chf"])
if "fam_rr" not in st.session_state:
    st.session_state["fam_rr"] = round(ui.get_required_return(base_rate) * 100, 1)
rate = st.session_state["fam_rr"] / 100                       # required return: discount rate of the NPV and return hurdle
ev = ui.reprice(ev, rate) if abs(rate - base_rate) > 1e-9 else ev
all_rec = ui.fund(ev, 1e12)                                   # every renovation that pays off, in rank order
need = float(all_rec["capex_chf"].sum())
if "fam_cap" not in st.session_state:
    st.session_state["fam_cap"] = int(released)


def set_cap(v):
    st.session_state["fam_cap"] = int(v)


cap = float(st.session_state["fam_cap"])
rec = ui.fund(ev, cap)
f = rec[rec["funded"]]
q = ui.kpis(u, k)
rent_let, value = q["rent_roll_chf_year"], q["portfolio_value_chf"]
added = f["A_chf_year"].sum()
y_now, y_plan, y_mkt = q["net_yield"], (rent_let + added) * (1 - opex) / value, q["market_rent_l1_chf_year"] * (1 - opex) / value
ret = (f["A_chf_year"].sum() - f["B_chf_year"].sum()) / f["C_chf"].sum() if len(f) else np.nan
payback = f["capex_chf"].sum() / added if added else np.nan

ui.kpi_row([("Net renovation yield", ui.pct(ret), "after depreciation", "key"),
            ("Expected NPV", ui.chf(f["npv_chf"].sum()), ui.chip(f"estimate at {ui.pct(rate)}", True), ""),
            ("Additional rent", ui.chf(added), "expected, per year", ""),
            ("Payback", f"{payback:.0f} years" if pd.notna(payback) else "–", "from the added rent", ""),
            ("New net yield", ui.pct(y_plan, 2), ui.chip(f"today {ui.pct(y_now, 2)}", y_plan >= y_now) + " after the renovations", "")])
st.write("")


@ui.cached_chart
def earn_chart(stamp, fkey, cap, rate):
    D = ui.data(); rec = ui.fund(ui.reprice(D["option_eval"], rate), 1e12)
    x = np.concatenate([[0], rec["cum_capex_chf"].values])
    y = np.concatenate([[0], rec["A_chf_year"].cumsum().values])
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x, y=y, mode="lines+markers", line=dict(color=ui.VIOLETT, width=3, shape="linear"),
                             marker=dict(size=6, color=ui.VIOLETT), name="Added rent per year",
                             hovertemplate="Invested CHF %{x:,.0f}: CHF %{y:,.0f} more rent per year<extra></extra>"))
    fund_y = np.interp(min(cap, x[-1]), x, y)
    fig.add_trace(go.Scatter(x=[min(cap, x[-1])], y=[fund_y], mode="markers", marker=dict(size=14, color=ui.AUBERGINE),
                             name="Your amount", hovertemplate="Your amount<extra></extra>"))
    fig.add_vline(x=cap, line_dash="dot", line_color=ui.AUBERGINE)
    fig.add_vrect(x0=x[-1], x1=max(cap, x[-1]) * 1.15, fillcolor=ui.PALE, line_width=0, layer="below")
    fig.add_annotation(x=x[-1], y=y[-1], text="all renovations that pay off", showarrow=False, yshift=16, xanchor="right",
                       font=dict(size=ui.T["small"], color=ui.GRAU))
    fig.update_xaxes(title="Capital invested", tickprefix="CHF ", tickformat=".3~s", range=[0, max(cap, x[-1]) * 1.15])
    fig.update_yaxes(title="Added rent per year", tickprefix="CHF ", tickformat=".3~s", range=[0, y[-1] * 1.25])
    return ui.finish(fig, 360, legend=True, layout=dict(legend=dict(y=-0.27)))


@ui.cached_chart
def compare_chart(stamp, fkey, y_now, hurdle, ret):
    t = pd.DataFrame({"case": ["Portfolio today<br>(net yield on value)", "Required return", "Renovations<br>(net yield on investment)"],
                      "y": [y_now, hurdle, ret]})
    t["text"] = t["y"].map(lambda v: f"{v * 100:.1f} %")
    fig = px.bar(t, x="case", y="y", color="case", text="text", color_discrete_sequence=[ui.FLIEDER, ui.NEUTRAL, ui.VIOLETT])
    fig.update_traces(textposition="outside")
    fig.update_yaxes(title=None, range=[0, t["y"].max() * 1.2], showticklabels=False); fig.update_xaxes(title=None)
    return ui.finish(fig, 360, legend=False, hover="%{y:.1%}")


left, right = st.columns([1, 1.25])
H = 440
with left, st.container(border=True, height=H):
    ui.widget_head("How much would you like to invest?")
    c = st.columns([1.15, 1])
    c[0].number_input("Amount in CHF", min_value=0, max_value=5_000_000, step=50_000, key="fam_cap")
    c[1].number_input("Required return in %", min_value=0.5, max_value=12.0, step=0.5, format="%.1f", key="fam_rr")
    c = st.columns([1.45, 1])
    # rounded up, so the amount always covers the last renovation
    c[0].button("All profitable renovations", on_click=set_cap, args=(int(np.ceil(need / 100) * 100),), width="stretch")
    c[1].button("Released budget", on_click=set_cap, args=(released,), width="stretch")
    ui.rows([("Released by the family", ui.chf(released)),
             ("Apartments planned for renovation", f"{len(f)} of {len(all_rec)}"),
             ("Capital used", ui.chf(f["capex_chf"].sum())),
             ("Unused capital", ui.chf(cap - f["capex_chf"].sum()))] +
            ([("Yield to review before the works", f'{int(f["yield_review"].sum())}')] if f["yield_review"].any() else []),
            height=184)
    if st.button(f"Release {ui.chf(cap)} to portfolio management", type="primary", icon=":material/check:", width="stretch"):
        ui.set_capital(cap, pd.Timestamp.today().year + 1, rate)
        st.session_state["flash"] = f"{ui.chf(cap)} released for {pd.Timestamp.today().year + 1} at {ui.pct(rate)} required return"
        st.rerun()
with right, st.container(border=True, height=H):
    more = cap > need
    ui.widget_head("What the capital earns")
    if all_rec.empty:
        st.markdown('<div class="panel-note">No renovation pays off at this required return.</div>', unsafe_allow_html=True)
    else:
        ui.show(earn_chart(cap, rate), select=False)

if len(rec):                                              # the same ranking as in the renovation cockpit, for the chosen amount
    ui.selected_apartments(rec, key="fam_selected")
st.write("")

left, right = st.columns([1, 1.25])
H = 440
with left, st.container(border=True, height=H):
    ui.widget_head("Renovations earn more than the portfolio")
    if len(f):
        ui.show(compare_chart(y_now, rate, ret), select=False)
    else:
        st.markdown('<div class="panel-note">No renovation is funded with this amount.</div>', unsafe_allow_html=True)
with right, st.container(border=True, height=H):
    ui.widget_head("Where the money goes")
    t = f.assign(renovation=f["option_id"].map(ui.OPTION_LABEL)).groupby("renovation").agg(
        n=("unit_id", "count"), C=("C_chf", "sum"), A=("A_chf_year", "sum"), B=("B_chf_year", "sum"), capex=("capex_chf", "sum"))
    t = t.sort_values("capex", ascending=False)
    show = pd.DataFrame({"Renovation": t.index, "Apartments": t["n"].values, "Investment": t["capex"].map(lambda v: ui.chf(v)).values,
                         "Added rent per year": t["A"].map(lambda v: ui.chf(v)).values,
                         "Return": ((t["A"] - t["B"]) / t["C"]).map(lambda v: ui.pct(v)).values})
    if len(show):
        tot = pd.DataFrame({"Renovation": ["<b>Total</b>"], "Apartments": [f"<b>{len(f)}</b>"], "Investment": [f"<b>{ui.chf(f['capex_chf'].sum())}</b>"],
                            "Added rent per year": [f"<b>{ui.chf(added)}</b>"], "Return": [f"<b>{ui.pct(ret)}</b>"]})
        ui.html_table(pd.concat([show, tot], ignore_index=True), numeric=["Apartments", "Investment", "Added rent per year", "Return"],
                      widths={"Renovation": "24%", "Apartments": "19%", "Investment": "19%", "Added rent per year": "22%", "Return": "16%"})
    else:
        st.markdown('<div class="panel-note">Enter an amount to see which renovations it funds.</div>', unsafe_allow_html=True)
