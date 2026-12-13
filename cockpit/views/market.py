"""Portfolio management, market analysis: our rents against Wüest Partner asking rents, by municipality and room count.
Only municipalities where we own apartments appear (derived from the units); a new building in a new municipality adds it.
Follows the filter: the analysis is recalculated for the apartments of the selection."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st
from cockpit import ui

D = ui.data(); k = D["kpi"]; U = D["units"]; period = D["period"]
ui.setup("Market analysis")
ui.filter_bar(U)
u = ui.apply_filters(U)
asking = D["asking_rents"]
m = ui.rn.market_analysis(u, asking)                 # recalculated for the selection, same function as the pipeline
cov = m[m["covered"]].copy()
if cov.empty:
    st.info("No market data for the municipalities of this selection yet. Add asking rents under Data management.")
    st.stop()
rent_vs = (cov["rent_chf_m2_month"] * cov["let_m2"]).sum() / (cov["ask_q50_chf_m2_month"] * cov["let_m2"]).sum() - 1
chg = cov["ask_change_1y"].median()
top = cov.sort_values("gap_to_ask_median").iloc[0]
ui.kpi_row([("Our rent against the market", ui.pct(rent_vs, 1, True), "rent per m² vs market", "key"),
            ("Upside to market median", ui.chf(m["upside_to_ask_median_chf_year"].sum()), ui.chip("per year", True) + " at median asking rent", ""),
            ("Market rents in one year", ui.pct(chg, 1, True), ui.chip("rising" if chg >= 0 else "falling", chg >= 0) + " median asking rent", ""),
            ("Largest gap", top["municipality"], ui.chip(f"{ui.pct(top['gap_to_ask_median'], 0, True)} vs market", top["gap_to_ask_median"] < 0), "accent")])
st.write("")

@ui.cached_chart
def range_chart(stamp, fkey):
    u = ui.apply_filters(ui.data()["units"])
    c = ui.rn.market_analysis(u, ui.data()["asking_rents"])
    c = c[c["covered"]].sort_values("ask_q50_chf_m2_month")
    fig = go.Figure()
    fig.add_trace(go.Bar(y=c["municipality"], x=c["ask_q70_chf_m2_month"] - c["ask_q30_chf_m2_month"], base=c["ask_q30_chf_m2_month"],
                         orientation="h", marker_color=ui.NEBEL, marker_line_color=ui.FLIEDER, marker_line_width=1,
                         name="Market range (middle 40 % of offers)", hovertemplate="%{y}: %{base:.1f} to %{x:.1f}<extra></extra>"))
    fig.add_trace(go.Scatter(y=c["municipality"], x=c["ask_q50_chf_m2_month"], mode="markers", name="Market median (benchmark)",
                             marker=dict(symbol="line-ns", size=20, line=dict(width=3, color=ui.VIOLETT)),
                             hovertemplate="Median %{x:.1f}<extra></extra>"))
    fig.add_trace(go.Scatter(y=c["municipality"], x=c["rent_chf_m2_month"], mode="markers+text", name="Our rent today",
                             marker=dict(size=12, color=ui.AUBERGINE), text=c["rent_chf_m2_month"].map(lambda v: f"{v:.1f}"),
                             textposition="middle left", textfont=dict(size=ui.T["small"], color=ui.AUBERGINE),
                             hovertemplate="Our rent %{x:.1f}<extra></extra>"))
    lo = np.nanmin([c["rent_chf_m2_month"].min(), c["ask_q30_chf_m2_month"].min()])
    fig.update_xaxes(title=None, tickprefix="CHF ", range=[lo - 4, c["ask_q70_chf_m2_month"].max() + 1])
    fig.update_yaxes(title=None)
    for i, t in enumerate(fig.data):                      # own group per entry: one legend row each
        t.legendgroup = str(i)
    return ui.finish(fig, 440, layout=dict(legend=dict(orientation="v", x=0, xanchor="left", y=-0.08, yanchor="top", traceorder="grouped",
                                                       tracegroupgap=6, title=None), margin=dict(l=8, r=8, t=8, b=90)))


@ui.cached_chart
def rooms_chart(stamp, fkey, town):
    D = ui.data()
    mr = ui.rn.market_by_rooms(ui.apply_filters(D["units"]), D["asking_rents"])
    r = mr[mr["municipality"] == town].copy()
    r["Rooms"] = r["rooms_class"].map(lambda v: "1 room" if v == 1 else f"{v} rooms" if v < 6 else "6 or more rooms")
    bench = f"Median asking rent, Wüest Partner {D['period']} (benchmark)"
    long = pd.concat([r.assign(series=bench, value=r["q50"]), r.assign(series="Our median rent", value=r["our_median_rent"])])
    long["text"] = long["value"].map(lambda v: "" if pd.isna(v) else f"{v:,.0f}")
    fig = px.bar(long, x="Rooms", y="value", color="series", barmode="group", text="text",
                 color_discrete_map={bench: ui.FLIEDER, "Our median rent": ui.AUBERGINE},
                 category_orders={"series": ["Our median rent", bench]})
    fig.update_traces(textposition="outside")
    fig.update_yaxes(title=None, tickprefix="CHF ", range=[0, long["value"].max() * 1.2]); fig.update_xaxes(title=None, type="category")
    return ui.finish(fig, 340, hover="CHF %{y:,.0f}")


left, right = st.columns(2)
H = 500                                   # both charts are 440 high: no empty space below
with left, st.container(border=True, height=H):
    ui.widget_head("Where is the potential?")
    fill = cov.assign(value=cov["gap_to_ask_median"],
                      text=cov["municipality"] + ": " + cov["gap_to_ask_median"].map(lambda v: ui.pct(v, 0, True)) + " vs market, upside "
                      + cov["upside_to_ask_median_chf_year"].map(lambda v: ui.chf(v)) + " per year")
    pts = ui.building_points(D["buildings"][D["buildings"]["building_id"].isin(u["building_id"])])
    ev = ui.zh_map(fill, "Gap to median asking rent", pts, height=440, zmid=0, tickformat=".0%",
                   colorscale=[[0, ui.TRAFFIC[5]], [0.5, "#F4F1F8"], [1, ui.TRAFFIC[1]]], key="map_market")
    ui.click_to_filter(ev, "municipality", "customdata")
with right, st.container(border=True, height=H):
    ui.widget_head("Rent per m² against the market")
    ev = ui.show(range_chart(), key="range")
    ui.click_to_filter(ev, "municipality", "y")

with st.container(border=True):
    ui.widget_head("Potential by municipality")
    t = m.assign(_c=~m["covered"]).sort_values(["_c", "upside_to_ask_median_chf_year"], ascending=[True, False]).reset_index(drop=True)
    fmt = lambda f: (lambda v: "–" if pd.isna(v) else f(v))  # noqa: E731
    show = pd.DataFrame({
        "Municipality": t["municipality"], "Apartments": t["apartments"].astype(int),
        "Our rent per m²": t["rent_chf_m2_month"].map(fmt(lambda v: f"CHF {v:.2f}")),
        "Market median per m²": t["ask_q50_chf_m2_month"].map(fmt(lambda v: f"CHF {v:.2f}")),
        "Gap": t["gap_to_ask_median"].map(fmt(lambda v: f"{v * 100:+.0f} %")),
        "Position in market": t["percentile"].map(fmt(lambda v: "below 10 %" if v <= 5 else "above 90 %" if v >= 95 else f"{v:.0f} %")),
        "Market change 1 year": t["ask_change_1y"].map(fmt(lambda v: f"{v * 100:+.1f} %")),
        "Upside per year": t["upside_to_ask_median_chf_year"].map(fmt(lambda v: f"CHF {v:,.0f}"))})
    colours = {}
    for col, src, good in [("Gap", "gap_to_ask_median", lambda v: v < 0), ("Market change 1 year", "ask_change_1y", lambda v: v >= 0),
                           ("Upside per year", "upside_to_ask_median_chf_year", lambda v: v > 0)]:
        colours[col] = {i: "" if pd.isna(v) else f"color: {ui.POSITIV if good(v) else ui.NEGATIV}" for i, v in t[src].items()}
    ui.html_table(show, numeric=[c for c in show.columns if c not in ("Municipality", "Position in market")], colours=colours,
                  widths={"Municipality": "16%"})
    miss = m.loc[~m["covered"], "municipality"].tolist()
    if miss:
        st.markdown(f'<div class="panel-note" style="margin-top:8px">No market data yet for {", ".join(miss)}</div>', unsafe_allow_html=True)

with st.container(border=True):
    head = st.columns([3, 1])
    with head[0]:
        ui.widget_head("Rent by number of rooms")
    with head[1]:
        towns = cov.sort_values("apartments", ascending=False)["municipality"].tolist()
        town = st.selectbox("Municipality", towns, label_visibility="collapsed")
    ui.show(rooms_chart(town), select=False)
