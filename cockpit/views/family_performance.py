"""Family, portfolio performance: is the portfolio doing well? Income, yield, value, rents against the market and the condition.
Follows the filter: a click on a slice, a legend entry or a rating bar filters the page, a second click on the legend shows all."""
import pandas as pd
import plotly.express as px
import streamlit as st
from cockpit import ui

D = ui.data(); k = D["kpi"]; U = D["units"]
ui.setup("Portfolio performance")
if ui.is_filtered():
    ui.filter_bar(U)
u = ui.apply_filters(U)
if u.empty:
    st.info("No apartment matches the filter.")
    st.stop()
opex = float(k["opex_share_non_recoverable"])
q = ui.kpis(u, k)
up = ui.upside(u)
occ = u[u["occupancy_status"] == "occupied"]
notice = u[u["occupancy_status"] == "notice_given"]

t_yield, t_occ = float(k["target_net_yield"]), float(k["target_occupancy"])
ui.kpi_row([("Net yield", ui.pct(q["net_yield"]), ui.chip(f"target {ui.pct(t_yield)}", q["net_yield"] >= t_yield) +
             " on estimated value", "key"),
            ("Net rental income", ui.chf(q["rent_roll_chf_year"] * (1 - opex)), f"after {opex * 100:.0f} % operating costs", ""),
            ("Estimated portfolio value", ui.chf(q["portfolio_value_chf"]), "market rent capitalised at 4.0 %", ""),
            ("Occupancy", ui.pct(q["occupancy"]), ui.chip(f"target {ui.pct(t_occ, 0)}", q["occupancy"] >= t_occ) +
             f" {q['units_vacant']} vacant", "")])
st.write("")


@ui.cached_chart
def rent_vs_market(stamp, fkey):
    u = ui.apply_filters(ui.data()["units"])
    regions = [r for r in ui.REGION_COLORS if r in set(u["region"])]
    g = u.groupby("region").agg(rent=("current_rent_chf_month", "sum"), market=("l1_chf_month", "sum")).mul(12).reindex(regions)
    g = g.reset_index().melt(id_vars="region", var_name="series", value_name="chf")
    g["series"] = g["series"].map({"rent": "Rent today", "market": "Market rent (benchmark)"})
    g["text"] = g["chf"].map(lambda v: f"{v / 1e6:.2f}m" if v >= 1e6 else f"{v / 1e3:.0f}k")
    fig = px.bar(g, y="region", x="chf", color="series", barmode="group", orientation="h", text="text",
                 color_discrete_map={"Rent today": ui.AUBERGINE, "Market rent (benchmark)": ui.FLIEDER},
                 category_orders={"region": regions, "series": ["Market rent (benchmark)", "Rent today"]})
    fig.update_traces(textposition="outside")
    fig.update_xaxes(title=None, range=[0, g["chf"].max() * 1.22], tickprefix="CHF "); fig.update_yaxes(title=None)
    return ui.finish(fig, 400, hover="CHF %{x:,.0f}", layout=dict(legend=dict(traceorder="reversed"), bargap=0.25 if len(regions) > 2 else 0.55))


@ui.cached_chart
def rating_bars(stamp, fkey):
    u = ui.apply_filters(ui.data()["units"], skip=("rating",))
    t = u["rating"].value_counts().reindex(ui.RATINGS).fillna(0).astype(int).reset_index()
    t.columns = ["rating", "n"]
    t["label"] = t["rating"].map({"A": "A as new", "B": "B good", "C": "C fair", "D": "D worn", "E": "E poor"})
    t["text"] = [f"{n / max(len(u), 1) * 100:.0f} %" for n in t["n"]]
    fig = px.bar(t, y="label", x="n", orientation="h", color="rating", text="text", custom_data=["rating"],
                 color_discrete_map=ui.highlight(ui.RATINGS, "rating", ui.RATING_COLORS))
    fig.update_traces(textposition="outside")
    fig.update_xaxes(visible=False, range=[0, t["n"].max() * 1.25]); fig.update_yaxes(title=None, autorange="reversed")
    return ui.finish(fig, 290, legend=False, hover="%{x} apartments")


left, right = st.columns(2)
H = 466
with left, st.container(border=True, height=H):
    ui.widget_head("Where the income comes from")
    base = ui.apply_filters(U, skip=("region",))
    base = base[base["occupancy_status"] != "vacant"]
    regions = [r for r in ui.REGION_COLORS if r in set(U["region"])]
    ev = ui.pie(base, "region", "current_rent_chf_month", ui.highlight(regions, "region", ui.REGION_COLORS), 300, key="perf_region",
                order=regions, value_text=lambda v: f"{ui.chf(12 * v)} per year", field="region")
    ui.click_to_filter(ev, "region", "customdata")
with right, st.container(border=True, height=H):
    ui.widget_head("Rents below market price")
    ui.show(rent_vs_market(), select=False)

left, right = st.columns(2)
H = 420
with left, st.container(border=True, height=H):
    ui.widget_head("Condition of the apartments")
    ev = ui.show(rating_bars(), key="perf_rating")
    ui.click_to_filter(ev, "rating", "customdata")
    poor = u["l10_condition"] <= int(k["condition_trigger"])
    share, target = poor.mean(), float(k["target_poor_share"])
    ui.rows([("Kitchen or bath poor", f'{int(poor.sum())} ({ui.pct(share)}) ' +
              ui.chip(f"target ≤ {ui.pct(target, 0)} by {int(k['target_poor_year'])}", share <= target))])
with right, st.container(border=True, height=H):
    ui.widget_head("Key figures")
    m2 = occ["rentable_m2"].sum()
    ui.rows([("Annual rent", ui.chf(q["rent_roll_chf_year"])),
             ("Market rent of the same apartments", ui.chf(q["market_rent_l1_chf_year"])),
             ("Rent per m² and month", f"CHF {q['avg_rent_chf_m2_month']:.2f} (market CHF {occ['l1_chf_month'].sum() / m2:.2f})" if m2 else "–"),
             ("Gross yield", ui.pct(q["gross_yield"])),
             ("Operating costs (assumption)", f"{opex * 100:.0f} % of the rent"),
             ("Rent of apartments with notice", f"{ui.chf(12 * notice['current_rent_chf_month'].sum())} ({len(notice)} apartments)"),
             ("Upside to market rent, total", f'<span style="color:{ui.POSITIV}">{ui.chf(up["total"])}</span>'),
             ("of which at upcoming tenant changes", f'<span style="color:{ui.POSITIV}">{ui.chf(up["upcoming"])}</span>')],
            height=H - 96)
