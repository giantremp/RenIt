"""Portfolio management, overview: first how the portfolio performs, then how we can improve it.
Part 1 follows the filter (click anywhere: a bar, a slice, a municipality or a building on the map); part 2 stays at
portfolio level. Charts are cached per data run and filter (ui.cached_chart), so clicks and page switches are fast."""
import pandas as pd
import plotly.express as px
import streamlit as st
from cockpit import ui

D = ui.data(); k = D["kpi"]; U = D["units"]; b = D["buildings"]
ui.setup("Overview")
u = ui.apply_filters(U)
if u.empty:
    st.info("No apartment matches the filter.")
    st.stop()
q = ui.kpis(u, k)


@ui.cached_chart
def rent_chart(stamp, fkey):
    u = ui.apply_filters(ui.data()["units"])
    regions = [r for r in ui.REGION_COLORS if r in set(u["region"])]
    by = "region" if len(regions) > 1 else "location"                       # one location chosen: drill down to districts
    g = u.groupby(by).agg(rent=("current_rent_chf_month", "sum"), market=("l1_chf_month", "sum")).mul(12)
    order = regions if by == "region" else g.sort_values("market", ascending=False).index.tolist()
    g = g.reindex(order).reset_index().melt(id_vars=by, var_name="series", value_name="chf")
    g["series"] = g["series"].map({"rent": "Rent today", "market": "Market rent (benchmark)"})
    g["text"] = g["chf"].map(lambda v: f"{v / 1e6:.2f}m" if v >= 1e6 else f"{v / 1e3:.0f}k")
    fig = px.bar(g, y=by, x="chf", color="series", barmode="group", orientation="h", text="text",
                 color_discrete_map={"Rent today": ui.AUBERGINE, "Market rent (benchmark)": ui.FLIEDER},
                 category_orders={by: order, "series": ["Market rent (benchmark)", "Rent today"]})   # horizontal: last trace on top
    fig.update_traces(textposition="outside")
    fig.update_xaxes(title=None, range=[0, g["chf"].max() * 1.2], tickprefix="CHF "); fig.update_yaxes(title=None)
    return by, ui.finish(fig, 470, hover="CHF %{x:,.0f}", layout=dict(bargap=0.25 if len(order) > 2 else 0.55,
                                                                       legend=dict(traceorder="reversed")))


@ui.cached_chart
def type_chart(stamp, fkey):
    base = ui.apply_filters(ui.data()["units"], skip=("type",))
    t = base.groupby("type", as_index=False)["unit_id"].count()
    fig = px.bar(t, x="type", y="unit_id", color="type", text="unit_id", color_discrete_map=ui.highlight(t["type"], "type", ui.ROOM_COLORS),
                 category_orders={"type": list(ui.ROOM_COLORS)})
    fig.update_traces(textposition="outside")
    fig.update_xaxes(title="rooms", type="category", tickvals=list(t["type"]), ticktext=[x.split()[0] for x in t["type"]])
    fig.update_yaxes(title=None, range=[0, t["unit_id"].max() * 1.2], showticklabels=False)
    return ui.finish(fig, 390, legend=False, hover="%{y} apartments")


@ui.cached_chart
def condition_chart(stamp, fkey):
    uu = ui.data()["units"].copy()
    uu["class"] = uu["l10_condition"].astype(int).map(ui.COND_CLASS)
    cnt = uu["class"].value_counts().reindex(["Good", "Fair", "Poor"]).fillna(0).astype(int).reset_index()
    cnt.columns = ["class", "apartments"]; cnt["all"] = ""
    cnt["text"] = (cnt["apartments"] / max(cnt["apartments"].sum(), 1) * 100).map(lambda v: f"{v:.0f} %")
    fig = px.bar(cnt, y="all", x="apartments", color="class", orientation="h", color_discrete_map=ui.COND_COLORS, text="text")
    fig.update_traces(textposition="inside", insidetextanchor="middle")
    for t in fig.data:
        t.textfont.color = ui.COND_TEXT_COLOR[t.name]
    fig.update_yaxes(visible=False); fig.update_xaxes(visible=False)
    return ui.finish(fig, 170, hover="%{x} apartments")


@ui.cached_chart
def urgency_chart(stamp, fkey):
    """Investment in the renovations that pay off, by the date the decision is due (overdue, within 30 days, later)."""
    D = ui.data()
    r = D["recommendation"].copy()
    days = (pd.to_datetime(r["decision_due"]) - pd.Timestamp.today().normalize()).dt.days
    order = ["Overdue", "Within<br>30 days", "In 1 to<br>3 months", "Later"]
    r["when"] = pd.cut(days, [-10_000, -1, 30, 91, 10_000], labels=order)
    t = r.groupby("when", observed=False).agg(n=("unit_id", "count"), capex=("capex_chf", "sum"),
                                               npv=("npv_chf", "sum")).reindex(order).reset_index()
    t["text"] = [ui.chf(v, "k") if n else "–" for n, v in zip(t["n"], t["capex"])]
    colors = dict(zip(order, [ui.TRAFFIC[1], ui.TRAFFIC[2], ui.VIOLETT, ui.FLIEDER]))
    fig = px.bar(t, x="when", y="capex", color="when", text="text", color_discrete_map=colors, category_orders={"when": order},
                 custom_data=["n", "npv"])
    fig.update_traces(textposition="outside")
    fig.update_xaxes(title=None, type="category")
    fig.update_yaxes(title="Investment in CHF", tickprefix="CHF ", tickformat="~s", range=[0, max(t["capex"].max(), 1) * 1.25])
    return ui.finish(fig, 350, legend=False,
                     hover="CHF %{y:,.0f} for %{customdata[0]} apartments, expected NPV CHF %{customdata[1]:,.0f}")


def share_note(field, label):
    """Note of a chart that sets a filter: it shows all values of its own field within the other filters."""
    base = ui.apply_filters(U, skip=(field,))
    chosen = ui.filters()[field]
    return (("Share of all apartments" if len(base) == len(U) else f"Share of the {len(base)} apartments of the selection") +
            (f", {', '.join(map(str, chosen))} highlighted" if chosen else "") + f". Click a {label} to filter")


# 1 portfolio performance
ui.section("Portfolio performance" + (" of the selection" if ui.is_filtered() else ""))
ui.filter_bar(U)                                          # below the heading: the filter belongs to this part only
up = ui.upside(u)
vd = ui.vacant_days(u)
t_yield, t_occ = float(k["target_net_yield"]), float(k["target_occupancy"])
ui.kpi_row([("Net yield", ui.pct(q["net_yield"]), ui.chip(f"target {ui.pct(t_yield)}", q["net_yield"] >= t_yield) +
             " on estimated value", "key"),
            ("Annual rent", ui.chf(q["rent_roll_chf_year"]), f"CHF {q['avg_rent_chf_m2_month']:.2f} per m² and month", ""),
            ("Occupancy", ui.pct(q["occupancy"]), ui.chip(f"target {ui.pct(t_occ, 0)}", q["occupancy"] >= t_occ) +
             (f" {len(vd)} vacant, ≤ {vd.max()} days" if len(vd) else " none vacant"), ""),
            ("Upside to market rent", ui.chf(up["total"]), ui.chip(f"{ui.chf(up['upcoming'])} at next lettings", True), "")])
st.write("")
left, right = st.columns(2)
H = 540
with left, st.container(border=True, height=H):
    by, fig = rent_chart()
    ui.widget_head("Rent today against market rent")
    ev = ui.show(fig, key="rent")
    if by == "region":
        ui.click_to_filter(ev, "region", "y")
with right, st.container(border=True, height=H):
    ui.widget_head("Locations")
    with st.container(key="map_switch"):                # the three options stay on one line
        metric = st.segmented_control("Colour by", ["Apartments", "Net yield", "Renovation potential"], default="Apartments",
                                      key="map_metric", label_visibility="collapsed") or "Apartments"
    g = u.assign(nv=u["net_yield"] * u["value_chf"], pays=(u["recommended_option"] != "O0").astype(int),
                 npv=u["npv_chf"].where(u["recommended_option"] != "O0", 0))
    mun = g.groupby(["bfs_nr", "municipality"], as_index=False).agg(n=("unit_id", "count"), nv=("nv", "sum"), val=("value_chf", "sum"),
                                                                    pays=("pays", "sum"), npv=("npv", "sum"))
    scale = None
    if metric == "Net yield":
        mun["value"] = mun["nv"] / mun["val"]
        mun["text"] = mun["municipality"] + ": " + mun["value"].map(lambda v: ui.pct(v)) + " net yield"
        scale = [[0, ui.TRAFFIC[1]], [0.5, ui.TRAFFIC[3]], [1, ui.TRAFFIC[5]]]
    elif metric == "Renovation potential":
        mun["value"] = mun["npv"]
        mun["text"] = mun["municipality"] + ": " + mun["pays"].astype(str) + " renovations, " + mun["npv"].map(lambda v: ui.chf(v, "k")) + " expected NPV"
    else:
        mun["value"] = mun["n"]
        mun["text"] = mun["municipality"] + ": " + mun["n"].astype(str) + " apartments"
    pts = ui.building_points(b[b["building_id"].isin(u["building_id"])])
    titles = {"Apartments": "Apartments per municipality", "Net yield": "Net yield", "Renovation potential": "Expected NPV"}
    ev = ui.zh_map(mun[["bfs_nr", "value", "text"]], titles[metric], pts, height=430, colorscale=scale,
                   tickformat=".1%" if metric == "Net yield" else None, key="map_overview")
    ui.click_to_filter(ev, "municipality", "customdata")

c = st.columns(3)
H = 460
with c[0], st.container(border=True, height=H):
    ui.widget_head("Apartments by location")
    base = ui.apply_filters(U, skip=("region",))
    regions = [r for r in ui.REGION_COLORS if r in set(U["region"])]
    ev = ui.pie(base.assign(n=1), "region", "n", ui.highlight(regions, "region", ui.REGION_COLORS), 300, key="pie_region", order=regions, field="region")
    ui.click_to_filter(ev, "region", "customdata")
with c[1], st.container(border=True, height=H):
    ui.widget_head("Apartment types")
    ev = ui.show(type_chart(), key="types")
    ui.click_to_filter(ev, "type", "x")
with c[2], st.container(border=True, height=H):
    ui.widget_head("Rating")
    base = ui.apply_filters(U, skip=("rating",))
    ev = ui.pie(base.assign(n=1), "rating", "n", ui.highlight(ui.RATINGS, "rating", ui.RATING_COLORS), 300, key="pie_rating",
                order=ui.RATINGS, field="rating")
    ui.click_to_filter(ev, "rating", "customdata")

# 2 renovation potential (portfolio level)
ui.section("Renovation potential")
ui.unfiltered_note()
trig = int(k["condition_trigger"])
rec = D["recommendation"]
now = int((rec["occupancy_status"] == "vacant").sum())
later = int((rec["occupancy_status"] == "notice_given").sum())
occupied = len(rec) - now - later
when = ("no renovation pays off now" if rec.empty else f"{now} vacant now, {later} after move out" if not occupied
        else f"{now} vacant, {later} with notice, {occupied} occupied")
released = ui.get_capital(k["default_capital_chf"])
need = float(k["capital_needed_all_positive_npv_chf"])
ui.kpi_row([("Renovation candidates", f"{int(k['units_recommended'])}", when, "key"),
            ("Capital needed", ui.chf(need), ui.chip(f"released {ui.chf(released)}", released >= need), ""),
            ("Expected NPV", ui.chf(k["npv_recommended_chf"]), ui.chip(f"estimate at {ui.pct(k['discount_rate'])}", True), ""),
            ("Expected additional rent", ui.chf(k["rent_uplift_recommended_chf_year"]),
             ui.chip(f"per year, +{k['rent_uplift_recommended_chf_year'] / k['rent_roll_chf_year'] * 100:.1f} %", True), "")])
st.write("")
left, right = st.columns(2)
H = 450
with left, st.container(border=True, height=H):
    ui.widget_head("Condition of kitchen and bath")
    ui.show(condition_chart(), select=False)
    poor = U["l10_condition"] <= trig
    free = U["occupancy_status"] != "occupied"
    share, target = poor.mean(), float(k["target_poor_share"])
    ui.rows([("Kitchen or bath poor", f'{int(poor.sum())} ({ui.pct(share)}) ' +
              ui.chip(f"target ≤ {ui.pct(target, 0)} by {int(k['target_poor_year'])}", share <= target)),
             ("Poor and vacant or with notice: assess for renovation", f"{int((poor & free).sum())}"),
             ("Poor and occupied: wait for tenant change", f"{int((poor & ~free).sum())}")], height=160)
    st.markdown('<div style="height:22px"></div>', unsafe_allow_html=True)
    st.page_link("cockpit/views/renovation.py", label="Open the renovation cockpit", icon=":material/arrow_forward:")
with right, st.container(border=True, height=H):
    ui.widget_head("Profitable renovations by deadline")
    if rec.empty:                                         # a portfolio in good condition: nothing to decide
        st.markdown('<div class="panel-note">No renovation pays off at the moment.</div>', unsafe_allow_html=True)
    else:
        ui.show(urgency_chart(), select=False)
