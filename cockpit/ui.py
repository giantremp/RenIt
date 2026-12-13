"""Shared look, data access, filters and building blocks of the FLFG RenIt cockpit (Corporate Design v3).

Rules: key KPI top left; KPI cards of one row have the same size and differ only in colour; widgets of one row have
the same height; legends below the chart; green = upside, red = downside; every widget explains its benchmark and scale;
no model codes in the interface; one fact appears once per page; nothing is cut: text shrinks or wraps inside its widget.
One type scale (TYPE) for the whole cockpit: CSS and every chart use it."""
from pathlib import Path
import functools
import json
import re
import sys

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
DATA_XLSX = ROOT / "output" / "data.xlsx"          # the only data source of the cockpit, written by 04_quality_gate
SETTINGS = ROOT / "data" / "cockpit_settings.json"
GEOJSON = ROOT / "assets" / "zh_municipalities.geojson"
APARTMENT_PAGE = "cockpit/views/apartment.py"
NOTIFICATION_PAGE = "cockpit/views/notifications.py"
PM, FAMILY = "Portfolio management", "Family"
sys.path.insert(0, str(ROOT))
import renit as rn  # noqa: E402  (same rules as the pipeline)
import plotly.tools as _ptools  # noqa: E402

_return_figure = _ptools.return_figure_from_figure_or_data


def _no_second_check(figure_or_data, validate_figure=False):
    """Streamlit checks every figure again before sending it (about 10 ms per chart). The cockpit's figures are built with
    plotly.graph_objects, which already checked them, so the second check is skipped."""
    return _return_figure(figure_or_data, validate_figure=False)


_ptools.return_figure_from_figure_or_data = _no_second_check
import store  # noqa: E402  (write layer)

# design tokens
AUBERGINE, VIOLETT, LAVENDEL, FLIEDER = "#240846", "#681EB5", "#9747FF", "#C9A8FF"
NEBEL, PAPIER, GRAU, PRUEFEN = "#F1EAFD", "#FCFCFC", "#5C5C5C", "#B4580A"
POSITIV, NEGATIV = "#12805C", "#B3261E"
NEUTRAL, LIGHT, PALE = "#D9CFEA", "#776D8C", "#EEEAF4"
# one palette for good, fair and poor (rating A to E, condition 5 to 1), soft tones of the Corporate Design signal colours:
# charts use the soft fill, tables the status style (light background, coloured text)
TRAFFIC = {5: "#7CB9A5", 4: "#B3D6CB", 3: "#F0CF97", 2: "#D6A378", 1: "#D58883"}
TRAFFIC_TEXT = {5: AUBERGINE, 4: AUBERGINE, 3: AUBERGINE, 2: AUBERGINE, 1: AUBERGINE}
TRAFFIC_TABLE = {5: ("#DDF2E8", POSITIV), 4: ("#EAF5EF", "#3E8C6F"), 3: ("#FDF2DC", "#946512"), 2: ("#FBE6D3", PRUEFEN),
                 1: ("#F8DAD7", NEGATIV)}
TYPE = {"page": 28, "section": 21, "widget": 17, "kpi": 28, "mini": 19, "body": 14, "small": 12}   # px, one scale everywhere
COND_CLASS = {1: "Poor", 2: "Poor", 3: "Fair", 4: "Good", 5: "Good"}
COND_COLORS = {"Good": TRAFFIC[5], "Fair": TRAFFIC[3], "Poor": TRAFFIC[1], "Not rated": PALE}
COND_TEXT_COLOR = {"Good": AUBERGINE, "Fair": AUBERGINE, "Poor": AUBERGINE, "Not rated": AUBERGINE}
COND_TABLE = {"Good": TRAFFIC_TABLE[5], "Fair": TRAFFIC_TABLE[3], "Poor": TRAFFIC_TABLE[1]}
COND_TEXT = "Condition from 1 (poor) to 5 (new): good 4 to 5, fair 3, poor 1 to 2"
RATING_COLORS = {"A": TRAFFIC[5], "B": TRAFFIC[4], "C": TRAFFIC[3], "D": TRAFFIC[2], "E": TRAFFIC[1]}
RATING_TABLE = {"A": TRAFFIC_TABLE[5], "B": TRAFFIC_TABLE[4], "C": TRAFFIC_TABLE[3], "D": TRAFFIC_TABLE[2], "E": TRAFFIC_TABLE[1]}
RATINGS = list(RATING_COLORS)
RATING_TEXT = ("Rating from the condition of the apartment: kitchen and bathroom count double, floors, walls and appliances once. "
               "A = as new (4.5 to 5), B = good (3.75 to 4.5), C = fair (3 to 3.75), D = worn (2.25 to 3), E = poor (below 2.25)")
REGION_COLORS = {"City of Zürich": AUBERGINE, "Agglomeration": VIOLETT, "Lake Zürich": LAVENDEL, "Winterthur": FLIEDER, "Rural": NEUTRAL}
ROOM_COLORS = {"1.5 rooms": NEUTRAL, "2.5 rooms": FLIEDER, "3.5 rooms": LAVENDEL, "4.5 rooms": VIOLETT, "5.5 rooms": AUBERGINE}
BASE_COLORS = {"region": REGION_COLORS, "type": ROOM_COLORS, "rating": RATING_COLORS}   # legend colours (not paled by a filter)
STATUS_STYLE = {"Occupied": ("#DDF2E8", POSITIV), "Notice given": ("#FBE6D3", PRUEFEN), "Vacant": ("#F8DAD7", NEGATIV)}
OPTION_LABEL = {"O0": "No renovation recommended", "O1": "Interiors", "O2": "Kitchen", "O3": "Bathroom", "O4": "Kitchen and bath",
                "O5": "Light kitchen", "O6": "Full renovation"}
STATUS_LABEL = {"occupied": "Occupied", "notice_given": "Notice given", "vacant": "Vacant"}
REASON_LABEL = {"passed": "Clears the hurdle", "G2 no eligible value adding measure": "No part needs renewal",
                "G2 not feasible with tenant": "Only at tenant change", "G4 NPV not positive": "Does not pay off",
                "G4 NRY below hurdle": "Return below hurdle"}
OCCUPIED_PASS = "Positive NPV, occupied (no return hurdle)"
DECISION_LABEL = {"renovate": "Renovate", "wait for tenant change": "Wait for tenant change", "relet as is": "Relet as is"}
PARTS = {"kitchen_condition": "Kitchen", "bathroom_condition": "Bathroom", "flooring_condition": "Floors",
         "walls_ceilings_condition": "Walls", "appliances_condition": "Appliances"}
GROUP_LABEL = {"city_of_winterthur": "Winterthur", "agglomeration": "Agglomeration", "lake": "Lake Zürich", "rural": "Rural"}
USE_LABEL = {"living": "Living", "bedroom": "Bedroom", "kitchen": "Kitchen", "bathroom": "Bathroom", "wc_shower": "Shower",
             "entry": "Entry", "storage": "Storage", "balcony": "Balcony", "cellar": "Cellar"}
T = TYPE
CSS = f"""
<style>
:root {{ --fs-page:{T['page']}px; --fs-section:{T['section']}px; --fs-widget:{T['widget']}px; --fs-kpi:{T['kpi']}px;
        --fs-mini:{T['mini']}px; --fs-body:{T['body']}px; --fs-small:{T['small']}px; }}
html, body, [class*="css"], .stMarkdown, .stDataFrame, button, input {{ font-family: 'Saira', sans-serif; }}
.block-container {{ padding-top: 2.0rem; max-width: 1320px; }}
.page-title {{ font-size: var(--fs-page); line-height: 1.25; font-weight: 700; color: {AUBERGINE}; margin: 0; }}
.section {{ font-size: var(--fs-section); line-height: 1.3; font-weight: 700; color: {AUBERGINE}; margin: 22px 0 10px 0; }}
.kpi {{ container-type: inline-size; background: {NEBEL}; border-radius: 12px; padding: 14px 16px; height: var(--h, 130px);
       display: flex; flex-direction: column; overflow: hidden; }}
.kpi .l {{ font-size: min(var(--fs-small), calc(100cqi / (var(--lchars, 20) * 0.56))); font-weight: 600; color: {GRAU}; line-height: 16px;
          height: 16px; white-space: nowrap; }}
.kpi .v {{ font-size: min(var(--fs-kpi), calc(100cqi / (var(--chars, 9) * 0.6))); font-weight: 700; line-height: 34px; height: 34px;
          color: {AUBERGINE}; white-space: nowrap; font-variant-numeric: tabular-nums; margin-top: 6px; }}
.kpi .c {{ height: 24px; margin-top: 8px; display: flex; align-items: center; gap: 6px; white-space: nowrap; }}
.kpi .c .chip {{ line-height: 22px; }}
.kpi .n {{ font-size: var(--fs-small); line-height: 18px; color: {GRAU}; margin-top: 8px; display: -webkit-box; -webkit-line-clamp: 2;
          -webkit-box-orient: vertical; overflow: hidden; }}
.kpi .c + .n {{ margin-top: 6px; }}
.kpi.key {{ background: {AUBERGINE}; }} .kpi.key .l, .kpi.key .n {{ color: {FLIEDER}; }} .kpi.key .v {{ color: #FFFFFF; }}
.kpi.accent {{ background: {VIOLETT}; }} .kpi.accent .l, .kpi.accent .n {{ color: #E9DCFF; }} .kpi.accent .v {{ color: #FFFFFF; }}
.chip {{ display: inline-block; border-radius: 6px; padding: 0 7px; font-weight: 600; font-size: var(--fs-small); line-height: 18px;
         white-space: nowrap; }}
.up {{ background: #DDF2E8; color: {POSITIV}; }} .down {{ background: #F8DAD7; color: {NEGATIV}; }}
.panel-title {{ font-size: var(--fs-widget); font-weight: 700; color: {AUBERGINE}; margin: 0; line-height: 1.35; }}
.panel-sub {{ font-size: var(--fs-body); font-weight: 700; color: {AUBERGINE}; margin: 0 0 2px 0; }}
.panel-note {{ font-size: var(--fs-small); line-height: 18px; color: {GRAU}; margin: 2px 0 8px 0; }}
.panel-note.head {{ min-height: 36px; }}   /* two lines reserved: charts of one row start at the same height */
.card {{ border: 1px solid #E4DAF7; border-radius: 12px; padding: 16px 20px; background: #FFFFFF; }}
.text {{ font-size: var(--fs-body); line-height: 1.6; color: {AUBERGINE}; margin: 0; }}
.badge {{ display: inline-block; border-radius: 6px; padding: 2px 10px; font-size: var(--fs-small); font-weight: 700; color: #fff; }}
.mini {{ container-type: inline-size; background: {NEBEL}; border-radius: 10px; padding: 10px 12px; height: 72px; overflow: hidden; }}
.mini .l {{ font-size: var(--fs-small); font-weight: 600; color: {GRAU}; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.mini .v {{ font-size: min(var(--fs-mini), calc(100cqi / (var(--chars, 9) * 0.6))); font-weight: 700; color: {AUBERGINE}; white-space: nowrap; font-variant-numeric: tabular-nums; margin-top: 2px; }}
.row {{ display: flex; justify-content: space-between; gap: 12px; border-bottom: 1px solid #ECE4F8; padding: 6px 0; font-size: var(--fs-body); }}
.rows-fill {{ display: flex; flex-direction: column; }} .rows-fill .row {{ flex: 1 1 0; align-items: center; }}
.row span {{ color: {GRAU}; }} .row b {{ font-variant-numeric: tabular-nums; text-align: right; color: {AUBERGINE}; white-space: nowrap; }}
table.t {{ width: 100%; table-layout: fixed; border-collapse: collapse; font-size: var(--fs-body); color: {AUBERGINE}; }}
table.t th {{ word-break: keep-all; overflow-wrap: normal; hyphens: none; background: #E4DAF7; font-size: var(--fs-small); font-weight: 600; text-align: left; padding: 6px 8px; line-height: 1.3; }}
table.t td {{ padding: 6px 8px; border-bottom: 1px solid #ECE4F8; overflow-wrap: normal; font-variant-numeric: tabular-nums; }}
table.t td.n, table.t th.n {{ text-align: right; }}
.fchip {{ display: inline-block; background: {VIOLETT}; color: #fff; border-radius: 14px; padding: 2px 10px; margin: 0 6px 4px 0; font-size: var(--fs-small); font-weight: 600; }}
.filterbar {{ background: {NEBEL}; border-radius: 10px; padding: 8px 12px; margin: 0 0 12px 0; font-size: var(--fs-small); color: {AUBERGINE}; }}
[data-testid="stSidebarHeader"] {{ padding-top: 2.2rem; padding-bottom: 1.4rem; }}
[data-testid="stSidebarHeader"] img, [data-testid="stLogo"] {{ height: 3.4rem !important; max-width: 12rem; }}
[data-testid="stSidebarContent"] {{ display: flex; flex-direction: column; }}
[data-testid="stSidebarUserContent"] {{ margin-top: auto; padding-bottom: 1.8rem; }}
[data-testid="stSidebarCollapseButton"], [data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"] {{ display: none !important; }}
/* bell: only the number of checks due, in a red circle */
.st-key-bell button {{ position: relative; overflow: visible; }}
.st-key-titlebar {{ justify-content: space-between; flex-wrap: nowrap; }}
.st-key-titlebar > div:first-child {{ flex: 1 1 auto; }}
.st-key-bell {{ flex: 0 0 auto; width: auto !important; margin-left: auto; }}
/* clickable legend under every donut: two columns, a click filters the page, a second click shows all again */
.stElementContainer:has(.css-only) {{ display: none; }}           /* style blocks take no room */
[class*="st-key-leg_"] {{ width: 100% !important; margin-top: -6px; }}
.st-key-types [data-testid="stButtonGroup"] > div {{ flex-wrap: wrap !important; overflow: visible !important; }}
.st-key-map_switch [data-testid="stButtonGroup"] > div {{ flex-wrap: nowrap !important; }}
.st-key-map_switch [data-testid="stButtonGroup"] button {{ padding-left: 12px; padding-right: 12px; white-space: nowrap; }}
[class*="st-key-leg_"] [data-testid="stButtonGroup"], [class*="st-key-leg_"] [data-testid="stButtonGroup"] > div {{ width: 100% !important; }}
[class*="st-key-leg_"] [data-testid="stButtonGroup"] > div {{ display: grid !important; grid-template-columns: 1fr 1fr; gap: 2px 8px; padding: 0 6% 0 14%; }}
[class*="st-key-leg_"] button {{ border: 0 !important; background: transparent !important; box-shadow: none !important; display: flex;
    justify-content: flex-start !important; padding: 0 2px !important; min-height: 24px !important; height: 24px; color: {AUBERGINE}; }}
[class*="st-key-leg_"] button > div {{ justify-content: flex-start !important; }}
[class*="st-key-leg_"] button p {{ font-size: var(--fs-small); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
[class*="st-key-leg_"] button::before {{ content: ""; flex: 0 0 auto; width: 12px; height: 12px; border-radius: 3px; margin-right: 8px;
    background: var(--c, {VIOLETT}); }}
[class*="st-key-leg_"] button:hover p {{ color: {VIOLETT}; }}
[class*="st-key-leg_"] button[aria-pressed="true"] p {{ font-weight: 700; }}
.st-key-bell [data-testid="stPopoverButton"] > div > div[aria-hidden="true"] {{ display: none; }}   /* no chevron */
/* donuts: clicks pass through the slices to the click points below (Streamlit only reports clicks on points) */
.js-plotly-plot .pielayer, .js-plotly-plot .pielayer * {{ pointer-events: none !important; }}
</style>
"""


def setup(title, notifications=True):
    """CSS, page title and, for portfolio management, the notification bell top right."""
    st.markdown(CSS, unsafe_allow_html=True)
    st.session_state["_chart_n"] = 0
    st.session_state["page_key"] = title.replace(" ", "_").lower()
    if not title:
        return
    if role() == PM and notifications:
        with st.container(horizontal=True, vertical_alignment="center", key="titlebar"):
            st.markdown(f'<div class="page-title">{title}</div>', unsafe_allow_html=True)
            bell()
    else:
        st.markdown(f'<div class="page-title">{title}</div>', unsafe_allow_html=True)
    st.write("")


def section(title):
    st.markdown(f'<div class="section">{title}</div>', unsafe_allow_html=True)


def role():
    return st.session_state.get("auth_role") or st.session_state.get("role") or PM


# data
def _stamp():
    """Changes with every pipeline run, so the cache is renewed after each new data.xlsx."""
    return f"xlsx:{DATA_XLSX.stat().st_mtime_ns}" if DATA_XLSX.exists() else None


def _read_xlsx(path):
    try:                                                  # python-calamine reads the file about 7 times faster
        return pd.read_excel(path, sheet_name=None, dtype={"postal_code": str}, engine="calamine")
    except ImportError:
        return pd.read_excel(path, sheet_name=None, dtype={"postal_code": str})


@st.cache_data(show_spinner="Loading data", max_entries=2)
def _load(stamp):
    D = _read_xlsx(DATA_XLSX)
    u = D["units"]
    if u["legal_review"].dtype != object:                # Excel keeps True as 1, empty stays empty
        u["legal_review"] = u["legal_review"].map({1: True, 0: False})
    u["postal_code"] = u["postal_code"].astype(str)
    u["status"] = u["occupancy_status"].map(STATUS_LABEL)
    u["option"] = u["recommended_option"].map(OPTION_LABEL)
    u["is_candidate"] = u["recommended_option"] != "O0"
    u["region"] = region(u)
    u["location"] = np.where(u["location_class"].str.startswith("zurich_k"),
                             "Zürich Kreis " + u["location_class"].str[-2:].str.lstrip("0"), u["municipality"])
    u["type"] = u["rooms"].map(lambda r: f"{r:.1f} rooms")
    u["decision_text"] = u["decision"].map(DECISION_LABEL)
    u["reason_text"] = u["best_reason"].map(REASON_LABEL)
    for c in PARTS:
        u[c] = u[c].astype("Int64")
    D["kpi"] = D["kpis"].set_index("kpi")["value"]
    k = D["kpi"]
    review_above = float(k.get("nry_review_above", 0.5))
    for t in ("option_eval", "recommendation"):
        D[t]["option"] = D[t]["option_id"].map(OPTION_LABEL)
        D[t]["reason_text"] = D[t]["reason"].map(REASON_LABEL)
        occ_pass = (D[t]["occupancy_status"] == "occupied") & (D[t]["reason"] == "passed")
        D[t].loc[occ_pass, "reason_text"] = OCCUPIED_PASS     # occupied: no return hurdle (legal rent increase), NPV decides
        D[t]["yield_review"] = D[t]["nry"] > review_above      # implausibly high yield: check the rent assumptions first
    D["period"] = f"{int(k['asking_period_year'])}-Q{int(k['asking_period_quarter'])}" if "asking_period_year" in k else ""
    return D


def data():
    stamp = _stamp()
    if stamp is None:
        st.error("No data yet. Run python run_pipeline.py first.")
        st.stop()
    return _load(stamp)


@st.cache_data
def geojson():
    """Municipality and lake shapes, coordinates rounded to about 10 m (smaller page, same picture)."""
    g = json.loads(GEOJSON.read_text())
    for f in g["features"]:
        geom = f["geometry"]
        polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        f["rings"] = [[(round(c[0], 4), round(c[1], 4)) for c in p[0]] for p in polys]
    return g


def region(u):
    return np.where(u["location_class"].str.startswith("zurich_k"), "City of Zürich", u["location_class"].map(GROUP_LABEL))


def _settings():
    try:
        return json.loads(SETTINGS.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def get_capital(default):
    try:
        return float(_settings()["capital_chf"])
    except (KeyError, ValueError):
        return float(default)


def get_required_return(default):
    """Required return released by the family together with the capital (base case: the 4 % of model_parameters)."""
    try:
        return float(_settings()["required_return"])
    except (KeyError, ValueError):
        return float(default)


def set_capital(value, year, required_return=None):
    s = {"capital_chf": float(value), "year": int(year)}
    if required_return is not None:
        s["required_return"] = float(required_return)
    SETTINGS.write_text(json.dumps(s, indent=2))


def reprice(option_eval, rate):
    """The options at another required return: NPV (G3) discounted at this rate, hurdle (G4) at the same rate.
    Same formulas as 02_processing; data.xlsx keeps the base case."""
    e = option_eval.copy()
    occ = e["occupancy_status"] == "occupied"
    e["npv_chf"] = rn.npv(e["C_chf"], e["D_chf"], e["A_chf_year"], e["RV_chf"], rate, e["T_years"])
    e["npv_per_chf"] = e["npv_chf"] / e["C_chf"]
    e["passed"] = e["g2_eligible"].astype(bool) & (e["npv_chf"] > 0) & (occ | (e["nry"] >= rate))
    return e


def rule_note(rec, rate):
    """Which rule the recommended apartments pass: vacant and with notice the required return, occupied a positive NPV."""
    n_occ = int((rec["occupancy_status"] == "occupied").sum())
    if not n_occ:
        return f"clear the {pct(rate)} required return"
    return f"{len(rec) - n_occ} clear {pct(rate)}, {n_occ} occupied: NPV > 0"


def fund(option_eval, capital, options=None):
    ev = option_eval if options is None else option_eval[option_eval["option_id"].isin(options)]
    rec = rn.select_and_rank(ev)
    rec["funded"] = rec["cum_capex_chf"] <= capital
    return rec


def kpis(u, k):
    """Performance KPIs of the selection (same function as the pipeline)."""
    return rn.portfolio_kpis(u, float(k["opex_share_non_recoverable"]))


def upside(u):
    """Rent upside to market rent (L1) per year: all apartments (as in the rent chart), and the part that comes with
    the upcoming tenant changes (vacant apartments and apartments with notice); the rest waits for a tenant change."""
    rent = u["current_rent_chf_month"].fillna(0)
    gap = 12 * (u["l1_chf_month"] - rent)
    soon = u["occupancy_status"].isin(["vacant", "notice_given"])
    return {"total": float(gap.sum()), "upcoming": float(gap[soon].sum()), "later": float(gap[~soon].sum())}


def vacant_days(u, today=None):
    """Days since the move out of each vacant apartment."""
    today = pd.Timestamp(today or pd.Timestamp.today().normalize())
    v = u[u["occupancy_status"] == "vacant"]
    return (today - pd.to_datetime(v["move_out"])).dt.days


def due_state(d, today=None):
    """overdue, soon (within 30 days) or later, for a decision date."""
    if pd.isna(d):
        return None
    days = (pd.Timestamp(d) - pd.Timestamp(today or pd.Timestamp.today().normalize())).days
    return "overdue" if days < 0 else "soon" if days <= 30 else "later"


# filters (one state for all pages)
FILTERS = {"region": "Location", "municipality": "Municipality", "building_id": "Building", "type": "Apartment type",
           "rating": "Rating", "status": "Status"}


def filters():
    return st.session_state.setdefault("flt", {f: [] for f in FILTERS})


def set_filter(field, values):
    filters()[field] = list(values)
    st.session_state["flt_v"] = st.session_state.get("flt_v", 0) + 1       # new chart keys: old clicks do not stick


def reset_filters():
    st.session_state["flt"] = {f: [] for f in FILTERS}
    st.session_state["flt_v"] = st.session_state.get("flt_v", 0) + 1


def apply_filters(u, skip=()):
    """Units of the selection. skip: fields not applied (the chart that sets a field shows all values, the chosen ones strong)."""
    m = pd.Series(True, index=u.index)
    for f, vals in filters().items():
        if vals and f not in skip:
            m &= u[f].isin(vals)
    return u[m]


def is_filtered():
    return any(filters().values())


def filter_text():
    return ", ".join(f"{FILTERS[f]}: {', '.join(map(str, v))}" for f, v in filters().items() if v)


def filter_bar(u, note="Click a bar, a slice or a building on the map to filter the page"):
    """Active filters as chips, a popover to change them and Reset."""
    flt = filters()
    c = st.columns([5.6, 1.2, 1.2], vertical_alignment="center")
    if is_filtered():
        chips = "".join(f'<span class="fchip">{FILTERS[f]}: {", ".join(map(str, v))}</span>' for f, v in flt.items() if v)
        n = len(apply_filters(u))
        c[0].markdown(f'<div class="filterbar">{chips}<span style="margin-left:4px">{n} of {len(u)} apartments</span></div>',
                      unsafe_allow_html=True)
    else:
        pass                                                   # no explanation: charts and legends are clickable
    with c[1].popover("Filter", icon=":material/filter_list:", width="stretch"):
        v = st.session_state.get("flt_v", 0)
        opts = {"region": [r for r in REGION_COLORS if r in set(u["region"])], "municipality": sorted(u["municipality"].unique()),
                "building_id": sorted(u["building_id"].unique()), "type": sorted(u["type"].unique()),
                "rating": sorted(u["rating"].unique()), "status": list(STATUS_LABEL.values())}
        for f, label in FILTERS.items():
            sel = st.multiselect(label, opts[f], default=[x for x in flt[f] if x in opts[f]], key=f"fsel_{f}_{v}")
            if sel != flt[f]:
                set_filter(f, sel)
                st.rerun()
    if c[2].button("Reset", icon=":material/close:", disabled=not is_filtered(), width="stretch"):
        reset_filters()
        st.rerun()


def selected_values(event, attr="x"):
    """Values of the clicked points of a chart event (bar label, pie label or custom data)."""
    if not event:
        return []
    sel = event.get("selection") if isinstance(event, dict) else getattr(event, "selection", None)
    pts = (sel or {}).get("points", []) if sel else []
    out = []
    for p in pts:
        if attr == "customdata":
            cd = p.get("customdata")
            v = cd[0] if isinstance(cd, (list, tuple)) and cd else cd
        else:
            v = p.get(attr, p.get("label"))
        if v is not None:
            out.append(v)
    return out


def click_to_filter(event, field, attr="x"):
    vals = selected_values(event, attr)
    if vals and sorted(set(vals)) != sorted(filters()[field]):
        set_filter(field, sorted(set(vals)))
        st.rerun()


def highlight(categories, field, base_colors):
    """Colours of a chart that sets a filter: chosen values keep their colour, the others turn pale."""
    chosen = filters()[field]
    return {c: (base_colors.get(c, VIOLETT) if not chosen or c in chosen else PALE) for c in categories}


def unfiltered_note():
    if is_filtered():
        st.markdown('<div class="panel-note">Portfolio total: this widget does not follow the filter.</div>', unsafe_allow_html=True)


# formatting
def chf(x, unit="auto"):
    if x is None or pd.isna(x):
        return "–"
    if unit == "m" or (unit == "auto" and abs(x) >= 1e6):
        return f"CHF {x / 1e6:,.2f}m"
    if unit == "k" or (unit == "auto" and abs(x) >= 1e4):
        return f"CHF {x / 1e3:,.0f}k"
    return f"CHF {x:,.0f}"


def pct(x, d=1, sign=False):
    return "–" if x is None or pd.isna(x) else f"{x * 100:{'+' if sign else ''}.{d}f} %"


def day(x):
    return "–" if x is None or pd.isna(x) else pd.Timestamp(x).strftime("%d.%m.%Y")


def floor_text(storey):
    if storey == "EG":
        return "ground floor"
    n = int(str(storey)[2:])
    return f"{n}{'st' if n == 1 else 'nd' if n == 2 else 'rd' if n == 3 else 'th'} floor"


def chip(text, good):
    """Green chip for upside, red chip for downside."""
    return f'<span class="chip {"up" if good else "down"}">{text}</span>'


def status_chip(status):
    bg, fg = STATUS_STYLE[status]
    return f'<span class="chip" style="background:{bg};color:{fg}">{status}</span>'


# building blocks
def _chars(values):
    """Longest value of a row in characters: all values of a row get one font size that fits the longest (nothing cut)."""
    return max([len(re.sub(r"<[^>]+>", "", str(v))) for v in values] + [5])


def kpi_row(cards):
    """cards: (label, value, note, kind); kind '' tile, 'key' (most important) or 'accent'.
    Layout of every card: value, then the chip (target or upside) on its own line, then the note below (up to two lines).
    When one card of the row has a chip, all cards keep that line, so the notes stay aligned."""
    chip_re = r'<span class="chip[^>]*>.*?</span>'
    parts = [(re.findall(chip_re, str(c[2])), re.sub(chip_re, "", str(c[2])).strip()) for c in cards]
    with_chips = any(ch for ch, _ in parts)
    cols = st.columns(len(cards))
    n = _chars([c[1] for c in cards])
    nl = max(_chars([c[0] for c in cards]), 18)
    longest = max((len(re.sub(r"<[^>]+>", "", t)) for _, t in parts), default=0)
    lines = 0 if not longest else 1 if longest <= 26 else 2   # a longer note gets a second line instead of being cut
    h = 98 + (32 if with_chips else 0) + (8 + 18 * lines if lines else 0)
    for col, (lab, value, _, kind), (chips, text) in zip(cols, cards, parts):
        line = f'<div class="c">{" ".join(chips)}</div>' if with_chips else ""
        plain = re.sub(r"<[^>]+>", "", text)
        col.markdown(f'<div class="kpi {kind}" style="--chars:{n};--lchars:{nl};--h:{h}px"><div class="l">{lab}</div><div class="v">{value}</div>'
                     f'{line}<div class="n" title="{plain}">{text}</div></div>', unsafe_allow_html=True)


def widget_head(title, note=None):
    st.markdown(f'<div class="panel-title">{title}</div>' + (f'<div class="panel-note head">{note}</div>' if note else
                '<div style="height:8px"></div>'), unsafe_allow_html=True)


def sub_head(title):
    st.markdown(f'<div class="panel-sub">{title}</div>', unsafe_allow_html=True)


def rows(items, height=None):
    """Label and value per line. With a height the lines share it evenly, so a widget has no empty space at the bottom."""
    body = "".join(f'<div class="row"><span>{a}</span><b>{b}</b></div>' for a, b in items)
    if height:
        body = f'<div class="rows-fill" style="height:{height}px">{body}</div>'
    st.markdown(body, unsafe_allow_html=True)


def minis(items):
    cols = st.columns(len(items))
    n = _chars([v for _, v in items])
    for col, (lab, val) in zip(cols, items):
        col.markdown(f'<div class="mini" style="--chars:{n}"><div class="l" title="{lab}">{lab}</div><div class="v">{val}</div></div>',
                     unsafe_allow_html=True)


def html_table(df, numeric=(), colours=None, widths=None):
    """Table that always fits its widget: fixed layout, long text wraps (no horizontal scrolling)."""
    colours = colours or {}
    cols = list(df.columns)
    head = "".join(f'<th class="{"n" if c in numeric else ""}" style="{f"width:{widths[c]}" if widths and c in widths else ""}">{c}</th>'
                   for c in cols)
    body = ""
    for i, r in df.iterrows():
        tds = ""
        for c in cols:
            style = colours.get(c, {}).get(i, "")
            tds += f'<td class="{"n" if c in numeric else ""}" style="{style}">{r[c]}</td>'
        body += f"<tr>{tds}</tr>"
    st.markdown(f'<table class="t"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>', unsafe_allow_html=True)


def style(fig, height=320, legend=True, hover=None):
    fig.update_layout(font_family="Saira, sans-serif", font_color=AUBERGINE, font_size=T["small"], height=height,
                      margin=dict(l=8, r=8, t=12, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      showlegend=legend, uniformtext=dict(minsize=T["small"] - 1, mode="hide"), clickmode="event+select",
                      legend=dict(orientation="h", yanchor="top", y=-0.14, x=0, title=None, font_size=T["small"]))
    fig.update_xaxes(showgrid=False, linecolor="#E4DAF7", title_font_color=GRAU, tickfont=dict(color=GRAU, size=T["small"]),
                     tickangle=0, automargin=True)
    fig.update_yaxes(gridcolor="#EFE9F8", zeroline=False, title_font_color=GRAU, tickfont=dict(color=GRAU, size=T["small"]),
                     automargin=True)
    fig.update_traces(selector=dict(type="bar"), textangle=0, cliponaxis=False, textfont_size=T["small"],
                      unselected=dict(marker=dict(opacity=0.25)), selected=dict(marker=dict(opacity=1)))
    for t in fig.data:                                    # tooltip shows the exact value only
        if t.type == "bar" and (hover or "=%{" in (t.hovertemplate or "")):
            t.hovertemplate = (hover or ("%{x:,.0f}" if t.orientation == "h" else "%{y:,.0f}")) + "<extra></extra>"
    fig.update_layout(hoverlabel=dict(bgcolor="#FFFFFF", bordercolor="#E4DAF7", font=dict(color=AUBERGINE, size=T["small"])))
    return fig


# speed: finished figures are cached per data run and filter
def fkey():
    """The filter state as a hashable key (part of every chart cache key)."""
    return tuple(sorted((f, tuple(v)) for f, v in filters().items() if v))


def finish(fig, height=320, legend=True, hover=None, layout=None):
    """Style a figure and return it as a plain dict (cacheable, sent to the browser without a second check)."""
    fig = style(fig, height, legend, hover)
    if layout:
        fig.update_layout(**layout)
    return fig.to_dict()


def cached_chart(fn):
    """Decorator for chart builders fn(stamp, fkey, *args) that return finish(...): built once per data run, filter and arguments.
    A click or a page switch with the same state reuses the figure instead of building it again (about 50 ms per chart)."""
    cached = st.cache_data(show_spinner=False, max_entries=400)(fn)

    @functools.wraps(fn)
    def run(*args):
        return cached(_stamp(), fkey(), *args)
    return run


def show(fig, height=320, legend=True, select=True, hover=None, layout=None, key=None):
    """Plotly chart; a click on a column highlights it (and can set a filter). Returns the selection event.
    fig: a finished dict (from a cached builder) or a plotly Figure (styled here)."""
    n = st.session_state.get("_chart_n", 0) + 1
    st.session_state["_chart_n"] = n
    k = key or f"chart_{st.session_state.get('page_key', '')}_{n}"
    kw = dict(on_select="rerun", selection_mode="points", key=f"{k}_{st.session_state.get('flt_v', 0)}") if select else {}
    if not isinstance(fig, dict):
        fig = finish(fig, height, legend, hover, layout)
    return st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, **kw)


@st.cache_data(show_spinner=False, max_entries=200)
def _pie_fig(labels, values, colors, height, clickable, texts=None):
    total = sum(values) or 1
    fig = go.Figure(go.Pie(labels=list(labels), values=list(values), hole=0.58, sort=False, direction="clockwise", rotation=0,
                           marker=dict(colors=list(colors), line=dict(color="#FFFFFF", width=2)),
                           text=[f"{v / total * 100:.0f} %" if v / total >= 0.04 else "" for v in values], textinfo="text",
                           textposition="inside", insidetextorientation="horizontal", textfont_size=T["small"],
                           hovertemplate="%{label}: %{value}<extra></extra>", domain=dict(x=[0, 1], y=[0, 1]), showlegend=False))
    if clickable:
        # Plotly sends no select event for pie slices: the whole ring is covered with invisible click points
        share = np.array(values, dtype=float) / total
        start = np.concatenate([[0], np.cumsum(share)[:-1]])
        xs, ys, cd = [], [], []
        for lab, val, s0, sh, tx in zip(labels, values, start, share, texts or [f"{v:,.0f}" for v in values]):
            if sh <= 0:
                continue
            steps = max(2, int(sh * 64))
            for f in np.linspace(s0 + sh * 0.03, s0 + sh * 0.97, steps):
                ang = np.radians(90 - 360 * f)
                for r in (0.68, 0.88):
                    xs.append(r * np.cos(ang)); ys.append(r * np.sin(ang)); cd.append([lab, tx])
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", customdata=cd, marker=dict(size=26, color="rgba(0,0,0,0)"),
                                 hovertemplate="%{customdata[0]}: %{customdata[1]}<extra></extra>", showlegend=False,
                                 selected=dict(marker=dict(opacity=0)), unselected=dict(marker=dict(opacity=0))))
        axis = dict(range=[-1.05, 1.05], visible=False, fixedrange=True)
        fig.update_layout(xaxis=dict(**axis, domain=[0, 1]), yaxis=dict(**axis, domain=[0, 1], scaleanchor="x"), dragmode=False)
    fig = style(fig, height, False)
    fig.update_layout(hovermode="closest", margin=dict(l=8, r=8, t=8, b=8))
    return fig.to_dict()


LEGEND_TEXT = {"rating": lambda l: f"{l}-rated"}          # legend text where the value alone is too short


def legend_filter(labels, colors, field):
    """Legend in two columns under a donut. A click on an entry filters the page to it, a second click shows all again."""
    key = f"leg_{field}_{st.session_state.get('page_key', '')}"
    st.session_state[key] = [l for l in filters()[field] if l in labels]

    def changed():
        set_filter(field, [l for l in labels if l in (st.session_state.get(key) or [])])

    chosen = st.session_state[key]
    css = "".join(f'.st-key-{key} [data-testid="stButtonGroup"] button:nth-of-type({i + 1}) {{ --c: {colors.get(l, VIOLETT)};'
                  f'{" opacity: .45;" if chosen and l not in chosen else ""} }}' for i, l in enumerate(labels))
    st.markdown(f'<span class="css-only"></span><style>{css}</style>', unsafe_allow_html=True)
    st.pills(FILTERS.get(field, field), list(labels), selection_mode="multi", key=key, on_change=changed, label_visibility="collapsed",
             format_func=LEGEND_TEXT.get(field, str))


def pie(df, names, values, colors=None, height=300, key=None, order=None, value_text=None, field=None):
    """Donut for shares, all donuts the same size, with a clickable legend in two columns below (field: the filter it sets).
    With a key, a click on a slice returns its label (used as filter). order: all categories in this order, also those with 0
    (the legend always shows the whole scale, e.g. A to E). value_text: how the tooltip shows a value (default: apartments)."""
    t = df.groupby(names)[values].sum()
    labels = order if order is not None else list(t.index)
    vals = tuple(float(t.get(l, 0)) for l in labels)
    cols = tuple((colors or {}).get(l, VIOLETT) for l in labels)
    texts = tuple((value_text or (lambda v: f"{v:,.0f} apartments"))(v) for v in vals)
    ev = show(_pie_fig(tuple(labels), vals, cols, height, True, texts), height, select=key is not None, key=key)
    legend_filter(list(labels), BASE_COLORS.get(field, colors or {}), field or names)
    return ev


def _hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


@st.cache_resource(show_spinner=False)
def _map_base():
    """Static map shapes once per process: all rings per municipality, the rest as one shape, lakes, click grid per municipality."""
    from matplotlib.path import Path as MPath
    feats = geojson()["features"]
    rings, lakes = {}, ([], [])
    for f in feats:
        p = f["properties"]
        for ring in f["rings"]:
            xs, ys = [c[0] for c in ring] + [None], [c[1] for c in ring] + [None]
            if p["layer"] == "lake":
                lakes[0].extend(xs); lakes[1].extend(ys)
            else:
                rx, ry = rings.setdefault(p["bfs_nr"], ([], []))
                rx.extend(xs); ry.extend(ys)
    grid = {}
    for f in feats:
        p = f["properties"]
        if p["layer"] != "municipality":
            continue
        pts = []
        for ring in f["rings"]:
            arr = np.array(ring)
            path = MPath(arr)
            gx = np.arange(arr[:, 0].min() + 0.004, arr[:, 0].max(), 0.011)
            gy = np.arange(arr[:, 1].min() + 0.003, arr[:, 1].max(), 0.0075)
            if len(gx) == 0 or len(gy) == 0:
                continue
            G = np.array(np.meshgrid(gx, gy)).reshape(2, -1).T
            inside = G[path.contains_points(G)]
            pts.extend(inside.tolist() or [arr.mean(axis=0).tolist()])
        grid[p["bfs_nr"]] = pts
    return rings, lakes, grid


@st.cache_data(show_spinner=False, max_entries=200)
def _map_fig(fill, fill_title, points, height, colorscale, zmid, tickformat, focus, clickable):
    from plotly.colors import sample_colorscale
    rings, lakes, grid = _map_base()
    vals = {b: v for b, v, _ in fill if v is not None and not (isinstance(v, float) and np.isnan(v))}
    texts = {b: t for b, _, t in fill}
    colorscale = [list(c) for c in colorscale]
    if vals and zmid is not None:
        span = max(abs(max(vals.values()) - zmid), abs(min(vals.values()) - zmid)) or 1
        cmin, cmax = zmid - span, zmid + span
    elif vals:
        cmin, cmax = min(vals.values()), max(vals.values())
        cmax = cmax if cmax > cmin else cmin + 1
    else:
        cmin, cmax = 0, 1
    fig = go.Figure()
    rest_x, rest_y = [], []
    for nr, (rx, ry) in rings.items():
        if nr not in vals:
            rest_x += rx; rest_y += ry
    fig.add_trace(go.Scatter(x=rest_x, y=rest_y, mode="lines", fill="toself", fillcolor="#F3EEF9", line=dict(color="#FFFFFF", width=0.8),
                             hoverinfo="skip", showlegend=False))
    by_colour = {}                                   # municipalities with the same colour in one shape (fewer traces)
    for nr, v in vals.items():
        colour = sample_colorscale(colorscale, [round((v - cmin) / (cmax - cmin) * 24) / 24])[0]
        if focus and nr not in set(focus):
            colour = "#E9E3F2"
        bx, byy = by_colour.setdefault(colour, ([], []))
        bx += rings[nr][0]; byy += rings[nr][1]
    for colour, (bx, byy) in by_colour.items():
        fig.add_trace(go.Scatter(x=bx, y=byy, mode="lines", fill="toself", fillcolor=colour, line=dict(color="#FFFFFF", width=1.2),
                                 hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=lakes[0], y=lakes[1], mode="lines", fill="toself", fillcolor="#D6E9F8", line=dict(width=0),
                             hoverinfo="skip", showlegend=False))
    gx, gy, gcd = [], [], []                          # invisible click points over every coloured municipality
    for nr in vals:
        for x, y in grid.get(nr, []):
            gx.append(x); gy.append(y); gcd.append([texts[nr].split(":")[0], texts[nr]])
    fig.add_trace(go.Scatter(x=gx, y=gy, mode="markers", customdata=gcd, hovertemplate="%{customdata[1]}<extra></extra>",
                             marker=dict(size=17, color="rgba(0,0,0,0)"), showlegend=False,
                             selected=dict(marker=dict(opacity=0)), unselected=dict(marker=dict(opacity=0))))
    if points:
        px_, py_, size, text, mun = zip(*points)
        fig.add_trace(go.Scatter(x=list(px_), y=list(py_), mode="markers", text=list(text), hoverinfo="text",
                                 customdata=[[m, t] for m, t in zip(mun, text)],
                                 marker=dict(size=list(size), color=AUBERGINE, opacity=0.9, line=dict(color="#FFFFFF", width=1)),
                                 showlegend=False, selected=dict(marker=dict(opacity=1)), unselected=dict(marker=dict(opacity=0.9))))
    fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", hoverinfo="skip", showlegend=False,     # colour bar only
                             marker=dict(colorscale=colorscale, cmin=cmin, cmax=cmax, color=[cmin], showscale=len(set(vals.values())) > 1,
                                         colorbar=dict(orientation="h", y=-0.02, yanchor="top", x=0.5, len=0.7, thickness=10,
                                                       title=dict(text=fill_title, side="top", font=dict(size=T["small"], color=GRAU)),
                                                       tickfont=dict(size=T["small"] - 1, color=GRAU), tickformat=tickformat,
                                                       outlinewidth=0))))
    axis = dict(visible=False, showgrid=False, zeroline=False)
    # the first view shows the whole canton and is also the widest one: zoom in and move, but never out beyond it
    fig.update_xaxes(**axis, range=[8.34, 9.0], minallowed=8.34, maxallowed=9.0, constrain="domain")
    fig.update_yaxes(**axis, range=[47.15, 47.71], minallowed=47.15, maxallowed=47.71, constrain="domain",
                     scaleanchor="x", scaleratio=1 / np.cos(np.radians(47.4)))
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=0, b=60), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font_family="Saira, sans-serif", dragmode="pan", hovermode="closest", showlegend=False, clickmode="event+select",
                      hoverlabel=dict(bgcolor="#FFFFFF", bordercolor="#E4DAF7", font=dict(color=AUBERGINE, size=T["small"])))
    return fig.to_dict()


def zh_map(fill, fill_title, points=None, height=480, colorscale=None, zmid=None, tickformat=None, key=None, focus=None):
    """Interactive map of the municipalities of Kanton Zürich (drag to move, scroll to zoom), drawn as plain shapes:
    no map tiles, no internet, no WebGL. A click anywhere in a coloured municipality or on a building returns the
    municipality (used as filter). fill: bfs_nr, value, text; points: our buildings (lat, lon, size, text, municipality)."""
    fl = tuple((int(r.bfs_nr), None if pd.isna(r.value) else float(r.value), str(r.text)) for r in fill.itertuples())
    pts = tuple((float(r.lon), float(r.lat), float(r.size), str(r.text), str(r.municipality)) for r in points.itertuples()) \
        if points is not None and len(points) else ()
    cs = tuple(tuple(c) for c in (colorscale or [[0, FLIEDER], [1, VIOLETT]]))
    fig = _map_fig(fl, fill_title, pts, height, cs, zmid, tickformat, tuple(focus or ()), key is not None)
    kw = dict(on_select="rerun", selection_mode="points", key=f"{key}_{st.session_state.get('flt_v', 0)}") if key else {}
    return st.plotly_chart(fig, width="stretch", config={"displayModeBar": False, "scrollZoom": True}, **kw)


def building_points(b):
    return b.assign(size=8 + b["units"] / 2, text=b["building_id"] + ", " + b["municipality"] + ", " + b["units"].astype(str) + " apartments")


# tables
MAIN_COLUMNS = ["Postal code", "Rooms", "m²", "Status", "Rent per month", "Net yield", "Recommended", "Renovation", "Investment",
             "Yield", "NPV", "Recommendation"]


def styled(df):
    """Important columns in Aubergine, the others in grey; status coloured green, orange or red."""
    sty = df.style
    sec = [c for c in df.columns if c not in MAIN_COLUMNS and c != "Apartment"]
    if sec:
        sty = sty.set_properties(subset=sec, **{"color": LIGHT})
    imp = [c for c in df.columns if c in MAIN_COLUMNS or c == "Apartment"]
    sty = sty.set_properties(subset=imp, **{"color": AUBERGINE})
    if "Status" in df.columns:
        sty = sty.map(lambda s: f"background-color: {STATUS_STYLE[s][0]}; color: {STATUS_STYLE[s][1]}" if s in STATUS_STYLE else "",
                      subset=["Status"])
    fmt = {"Rent per month": "CHF {:,.0f}", "Net yield": "{:.1f} %", "m²": "{:.0f}", "Rooms": "{:.1f}", "Investment": "CHF {:,.0f}",
           "NPV": "CHF {:,.0f}", "Yield": "{:.1f} %", "Kitchen": "{:.0f}", "Bath": "{:.0f}", "Floors": "{:.0f}", "Walls": "{:.0f}",
           "Appliances": "{:.0f}", "Rank": "{:.0f}", "Postal code": "{}"}
    fmt["Decision due"] = lambda d: "–" if pd.isna(d) else pd.Timestamp(d).strftime("%d.%m.%Y")
    if "Decision due" in df.columns:                      # overdue red, due within 30 days orange
        due_style = {"overdue": TRAFFIC_TABLE[1], "soon": TRAFFIC_TABLE[2]}
        sty = sty.map(lambda d: (lambda st_: f"background-color: {due_style[st_][0]}; color: {due_style[st_][1]}" if st_ in due_style else "")(due_state(d)),
                      subset=["Decision due"])
    sty = sty.format({k: v for k, v in fmt.items() if k in df.columns}, na_rep="–")   # one call: a second call resets the others
    for c in ("Recommended", "Recommendation"):
        if c in df.columns:
            sty = sty.map(lambda s: f"background-color: {TRAFFIC_TABLE[2][0]}; color: {TRAFFIC_TABLE[2][1]}"
                          if isinstance(s, str) and s.startswith("Review required") else
                          f"color: {VIOLETT}" if isinstance(s, str) and s not in (OPTION_LABEL["O0"], "Watchlist")
                          else f"color: {LIGHT}", subset=[c])
    cond = [c for c in ("Kitchen", "Bath", "Floors", "Walls", "Appliances") if c in df.columns]
    if cond:                                              # traffic light: 5 green to 1 red
        sty = sty.map(lambda v: "" if pd.isna(v) else
                      f"background-color: {TRAFFIC_TABLE[int(v)][0]}; color: {TRAFFIC_TABLE[int(v)][1]}", subset=cond)
    if "Rating" in df.columns:
        sty = sty.map(lambda r: f"background-color: {RATING_TABLE[r][0]}; color: {RATING_TABLE[r][1]}; font-weight: 600"
                      if r in RATING_TABLE else "", subset=["Rating"])
    return sty


def clickable_table(df, key, height, column_config=None):
    """Table where a click on any cell of a row opens the apartment profile."""
    ev = st.dataframe(styled(df), hide_index=True, height=height, width="stretch", on_select="rerun", selection_mode="single-cell",
                      key=key, column_config=column_config or {})
    cells = ev.selection.get("cells", []) if hasattr(ev.selection, "get") else ev.selection.cells
    if cells:
        row = cells[0][0] if isinstance(cells[0], (list, tuple)) else cells[0]["row"]
        open_apartment(df.iloc[int(row)]["Apartment"])


def open_apartment(unit_id):
    st.session_state["unit"] = unit_id
    st.switch_page(APARTMENT_PAGE)


def apartment_list(D, key, rating_note=True, units=None):
    """List of the apartments of the selection with its own detail filter (top right). Here scrolling is fine."""
    u = (units if units is not None else D["units"]).copy()
    head = st.columns([3, 1], vertical_alignment="top")
    with head[1].popover("More filters", icon=":material/tune:", width="stretch"):
        f_plz = st.multiselect("Postal code", sorted(u["postal_code"].unique()))
        f_opt = st.multiselect("Recommended", list(OPTION_LABEL.values()))
        f_kb = st.slider("Kitchen and bath condition", 1, 5, (1, 5))
        ny = D["units"]["net_yield"].dropna() * 100           # range from the data, so the default shows every apartment
        lo, hi = float(np.floor(min(ny.min(), 0) * 10) / 10), float(np.ceil(max(ny.max(), 0.1) * 10) / 10)
        f_y = st.slider("Net yield in %", lo, hi, (lo, hi), 0.1)
        y0, y1 = int(D["units"]["construction_year"].min()), int(D["units"]["construction_year"].max())
        f_year = st.slider("Built", y0, max(y1, y0 + 1), (y0, max(y1, y0 + 1)))
        f_txt = st.text_input("Search apartment", placeholder="B04.W10")
        f_cand = st.toggle("Renovation candidates only")
    m = pd.Series(True, index=u.index)
    for sel, col in [(f_plz, "postal_code"), (f_opt, "option")]:
        if sel:
            m &= u[col].isin(sel)
    m &= u["l10_condition"].between(*f_kb) & u["construction_year"].between(*f_year)
    if f_y != (lo, hi):                                   # only a narrowed range filters (vacant apartments have no yield)
        m &= (u["net_yield"] * 100).between(*f_y)
    if f_txt:
        m &= u["unit_id"].str.contains(f_txt.strip(), case=False)
    if f_cand:
        m &= u["is_candidate"]
    v = u[m].copy()
    v["net_yield_pct"] = v["net_yield"] * 100
    with head[0]:
        widget_head("Apartments", f"{len(v)} of {len(D['units'])}" if len(v) < len(D["units"]) else None)
    cols = {"unit_id": "Apartment", "postal_code": "Postal code", "rooms": "Rooms", "rentable_m2": "m²", "status": "Status",
            "current_rent_chf_month": "Rent per month", "net_yield_pct": "Net yield", "rating": "Rating", "kitchen_condition": "Kitchen",
            "bathroom_condition": "Bath", "flooring_condition": "Floors", "walls_ceilings_condition": "Walls",
            "appliances_condition": "Appliances", "option": "Recommended"}
    clickable_table(v[list(cols)].rename(columns=cols).reset_index(drop=True), f"list_{key}", 600)


# notifications (portfolio management)
def checks_due(D):
    checks = store.read_sheet("organisation", "condition_checks")
    return rn.condition_checks_due(D["units"], checks, pd.Timestamp.today(), window_days=30)


def bell():
    """Bell top right: a red circle with the number of open condition checks, overdue or due in the next 30 days (nothing when none)."""
    D = data()
    due = checks_due(D)
    late, soon = due[due["status"] == "overdue"], due[due["status"] == "due"]
    if len(due):
        st.markdown(f"""<span class="css-only"></span><style>.st-key-bell button::after {{ content: "{len(due)}"; position: absolute; top: -7px; right: -7px;
            min-width: 20px; height: 20px; padding: 0 5px; border-radius: 10px; background: {NEGATIV}; color: #FFFFFF;
            font-size: 12px; font-weight: 700; line-height: 20px; text-align: center; }}</style>""", unsafe_allow_html=True)
    with st.container(key="bell"):
        with st.popover("", icon=":material/notifications:", help="Condition checks overdue or due in the next 30 days"):
            st.markdown(f'<div class="panel-title">Condition checks</div><div class="panel-note">Every apartment is checked once a year. '
                        f'{len(late)} overdue, {len(soon)} due in the next 30 days.</div>', unsafe_allow_html=True)
            for r in due.head(6).itertuples():
                who = ", assigned" if isinstance(r.assigned_to, str) else ""
                colour = f' style="color:{NEGATIV}"' if r.status == "overdue" else ""
                st.markdown(f'<div class="row"><span>{r.unit_id}, {r.municipality}{who}</span><b{colour}>{day(r.due_date)}</b></div>',
                            unsafe_allow_html=True)
            if len(due) > 6:
                st.markdown(f'<div class="panel-note">and {len(due) - 6} more</div>', unsafe_allow_html=True)
            st.page_link(NOTIFICATION_PAGE, label="Open the notification center", icon=":material/arrow_forward:")


def selected_apartments(rec, key="selected"):
    """Ranking of the renovation candidates by expected NPV and the list behind it, funded or on the watchlist.
    Used by portfolio management (renovation cockpit) and by the family (portfolio optimization). A click opens the apartment."""
    D = data(); k = D["kpi"]; u = D["units"]
    rec = rec.copy()
    with st.container(border=True):
        n_rev = int(rec["yield_review"].sum())
        widget_head("Selected apartments", "Ranked: vacant and with notice first, then expected NPV per CHF invested" +
                    (f". {n_rev} with a yield above {pct(float(k.get('nry_review_above', 0.5)), 0)}: "
                     "check the rent assumptions before the works are ordered" if n_rev else ""))
        rec["result"] = np.where(rec["yield_review"], "Review required", np.where(rec["funded"], "Funded", "Watchlist"))
        rec["npv_text"] = rec["npv_chf"].map(lambda v: chf(v, "k"))
        fig = px.bar(rec, x="unit_id", y="npv_chf", color="result", text="npv_text",
                     color_discrete_map={"Funded": VIOLETT, "Watchlist": NEUTRAL, "Review required": TRAFFIC[2]},
                     category_orders={"unit_id": rec["unit_id"].tolist(), "result": ["Funded", "Watchlist", "Review required"]},
                     hover_data={"option": True, "npv_text": False})
        fig.update_traces(textposition="outside")
        fig.update_yaxes(title="Expected NPV in CHF", range=[0, rec["npv_chf"].max() * 1.18], tickprefix="CHF ")
        fig.update_xaxes(title=None)
        ev = show(fig, 340, hover="CHF %{y:,.0f}", layout=dict(xaxis_tickangle=-45 if len(rec) > 10 else 0,
                                                                      legend_y=-0.38 if len(rec) > 10 else -0.16))
        clicked = selected_values(ev, "x")
        if clicked:
            open_apartment(clicked[0])
        q = rec.merge(u[["unit_id", "postal_code", "rooms", "kitchen_condition", "bathroom_condition", "status", "decision_due"]],
                      on="unit_id", how="left")
        q["Yield"] = q["nry"] * 100
        q["result"] = np.where(q["legal_review"] & (q["result"] != "Review required"), q["result"] + ", check rent", q["result"])
        cols = {"rank": "Rank", "unit_id": "Apartment",
                "status": "Status", "decision_due": "Decision due", "option": "Renovation", "capex_chf": "Investment", "Yield": "Yield",
                "npv_chf": "NPV", "result": "Recommendation"}
        table = q[list(cols)].rename(columns=cols)
        widths = {"Rank": 44, "Apartment": 78, "Status": 98, "Decision due": 90, "Renovation": 108,
                  "Investment": 84, "Yield": 58, "NPV": 80, "Recommendation": 130}     # fits 1280 px without scrolling (rooms and condition: profile)
        cfg = {c: st.column_config.Column(width=w) for c, w in widths.items()}
        clickable_table(table, key, 38 + 35 * min(len(q), 20), cfg)
        st.download_button("Download list", table.to_csv(index=False).encode("utf-8"), "selected_apartments.csv", "text/csv",
                           icon=":material/download:")
