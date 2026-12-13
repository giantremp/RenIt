"""Apartment profile: KPIs, profile text, general information, layout (2D or 3D from the IFC), renovation evaluation,
condition of areas and the new condition survey."""

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from cockpit import ui
from cockpit.ui import (AUBERGINE, COND_CLASS, COND_COLORS, COND_TEXT, GRAU, NEUTRAL, OPTION_LABEL, PARTS, RATING_TEXT, USE_LABEL,
                        VIOLETT, chf, chip, day, floor_text, kpi_row, pct, rows, show, status_chip, store, widget_head)

COND_SOURCE = {"kitchen": "kitchen_condition", "bathroom": "bathroom_condition", "wc_shower": "bathroom_condition"}


def profile_text(u):
    status = {"occupied": f"Let since {pd.Timestamp(u['lease_start']).year} for {chf(u['current_rent_chf_month'], '')} per month."
              if pd.notna(u["lease_start"]) else f"Let for {chf(u['current_rent_chf_month'], '')} per month.",
              "notice_given": f"The tenant has given notice and moves out on {day(u['move_out'])}.",
              "vacant": "Currently vacant."}[u["occupancy_status"]]
    kreis = f", {u['location']}" if u["municipality"] == "Zürich" else ""
    addr = f"{u['address']}, " if isinstance(u.get("address"), str) and u["address"] else ""
    return (f"{u['rooms']:.1f} room apartment with {u['rentable_m2']:.0f} m² on the {floor_text(u['storey'])} of a building from "
            f"{int(u['construction_year'])} in {addr}{u['postal_code']} {u['municipality']}{kreis}. {status} "
            f"The market rent for it today is about {chf(u['l1_chf_month'], '')} per month.")


def room_condition(use, u):
    """Condition class of a room: kitchen and wet rooms from their part, the other rooms from the floors (as the 2D layout)."""
    if use in ("balcony", "cellar"):
        return "Not rated"
    c = u[COND_SOURCE.get(use, "flooring_condition")]
    return COND_CLASS.get(int(c)) if pd.notna(c) else "Not rated"


def room_names(r):
    r = r.sort_values("room_key").copy()
    r["n"] = r.groupby("use").cumcount() + 1
    r["count"] = r.groupby("use")["use"].transform("count")
    r["name"] = r["use"].map(USE_LABEL) + np.where(r["count"] > 1, " " + r["n"].astype(str), "")
    return r


def layout_sketch(rooms, u):
    r = room_names(rooms)
    r["condition"] = r["use"].map(lambda x: room_condition(x, u))
    fig = go.Figure(go.Treemap(labels=r["name"], parents=[""] * len(r), values=r["net_area_m2"],
                               marker=dict(colors=[COND_COLORS[c] for c in r["condition"]], line=dict(color="#FFFFFF", width=3)),
                               texttemplate="%{label}<br>%{value:.0f} m²", textfont=dict(size=ui.T["small"]),
                               insidetextfont=dict(color=[ui.COND_TEXT_COLOR[c] for c in r["condition"]]),
                               hovertemplate="%{label}: %{value:.1f} m²<extra></extra>", tiling=dict(pad=0)))
    show(fig, 380, legend=False, select=False)


def legend_chips():
    st.markdown(" ".join(f'<span class="badge" style="background:{COND_COLORS[c]};color:{ui.COND_TEXT_COLOR[c]}">{c}</span>'
                         for c in ["Good", "Fair", "Poor", "Not rated"]), unsafe_allow_html=True)


# 3D from the IFC geometry
@st.cache_data(max_entries=40)
def geometry(building_id, stamp):
    """Boxes of the IFC spaces of one building, from the sheet geometry of data.xlsx."""
    g = ui.data().get("geometry")
    if g is None:
        return None
    g = g[g["building_id"] == building_id]
    if g.empty:
        return None
    box = ["x", "y", "z", "dx", "dy", "dz"]
    spaces = g[g["kind"] == "space"][box + ["key", "unit", "storey", "use", "area"]].to_dict("records")
    cores = g[g["kind"] == "core"][box + ["storey"]].to_dict("records")
    return {"building_id": building_id, "spaces": spaces, "cores": cores}


def _box_mesh(boxes, gap=0.06):
    """Vertices and triangles of many boxes (one Mesh3d trace)."""
    X, Y, Z, I, J, K = [], [], [], [], [], []
    tri = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    for b in boxes:
        x0, y0, z0 = b["x"] + gap, b["y"] + gap, b["z"]
        x1, y1, z1 = b["x"] + b["dx"] - gap, b["y"] + b["dy"] - gap, b["z"] + b["dz"]
        n = len(X)
        X += [x0, x1, x1, x0, x0, x1, x1, x0]
        Y += [y0, y0, y1, y1, y0, y0, y1, y1]
        Z += [z0, z0, z0, z0, z1, z1, z1, z1]
        for a, c, d in tri:
            I.append(n + a); J.append(n + c); K.append(n + d)
    return X, Y, Z, I, J, K


def _edges(boxes, gap=0.06):
    xs, ys, zs = [], [], []
    for b in boxes:
        x0, y0, z0 = b["x"] + gap, b["y"] + gap, b["z"]
        x1, y1, z1 = b["x"] + b["dx"] - gap, b["y"] + b["dy"] - gap, b["z"] + b["dz"]
        for z in (z0, z1):
            xs += [x0, x1, x1, x0, x0, None]; ys += [y0, y0, y1, y1, y0, None]; zs += [z, z, z, z, z, None]
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            xs += [x, x, None]; ys += [y, y, None]; zs += [z0, z1, None]
    return xs, ys, zs


def _rooms_3d(g, unit_id, u, rooms, whole):
    spaces = [s for s in g["spaces"] if s["unit"] == unit_id and (whole or s["use"] != "cellar")]
    names = room_names(rooms).set_index("room_key")["name"]
    for s in spaces:
        s["condition"] = room_condition(s["use"], u)
        s["name"] = names.get(s["key"], USE_LABEL.get(s["use"], s["use"]))
    return spaces


def view_3d(g, unit_id, u, rooms, whole, height=470):
    """Plotly 3D: drag to rotate, scroll to zoom, right drag to move. Rooms coloured by condition, other apartments transparent."""
    mine = _rooms_3d(g, unit_id, u, rooms, whole)
    fig = go.Figure()
    if whole:
        others = [s for s in g["spaces"] if s["unit"] != unit_id]
        X, Y, Z, I, J, K = _box_mesh(others)
        fig.add_trace(go.Mesh3d(x=X, y=Y, z=Z, i=I, j=J, k=K, color="#B9AED0", opacity=0.045, hoverinfo="skip", flatshading=True,
                                name="Other apartments", showlegend=False))
        ex, ey, ez = _edges(others)
        fig.add_trace(go.Scatter3d(x=ex, y=ey, z=ez, mode="lines", line=dict(color="#D3CAE3", width=1), hoverinfo="skip", showlegend=False))
        X, Y, Z, I, J, K = _box_mesh(g["cores"], 0)
        fig.add_trace(go.Mesh3d(x=X, y=Y, z=Z, i=I, j=J, k=K, color="#E7E1EF", opacity=0.06, hoverinfo="skip", flatshading=True,
                                showlegend=False))
    for cls in ["Good", "Fair", "Poor", "Not rated"]:
        part = [s for s in mine if s["condition"] == cls]
        if not part:
            continue
        X, Y, Z, I, J, K = _box_mesh(part)
        text = [f"{s['name']}<br>{s['area']:.1f} m²<br>Condition {cls.lower()}" for s in part for _ in range(8)]
        fig.add_trace(go.Mesh3d(x=X, y=Y, z=Z, i=I, j=J, k=K, color=COND_COLORS[cls], opacity=1, flatshading=True, text=text,
                                hovertemplate="%{text}<extra></extra>", lighting=dict(ambient=0.75, diffuse=0.5, specular=0.05),
                                showlegend=False))
    ex, ey, ez = _edges(mine)
    fig.add_trace(go.Scatter3d(x=ex, y=ey, z=ez, mode="lines", line=dict(color=VIOLETT if whole else "#FFFFFF", width=4 if whole else 2),
                               hoverinfo="skip", showlegend=False))
    if not whole:
        fig.add_trace(go.Scatter3d(x=[s["x"] + s["dx"] / 2 for s in mine], y=[s["y"] + s["dy"] / 2 for s in mine],
                                   z=[s["z"] + s["dz"] + 0.3 for s in mine], mode="text", text=[s["name"] for s in mine],
                                   textfont=dict(size=ui.T["small"], color=[ui.COND_TEXT_COLOR[s["condition"]] for s in mine]), hoverinfo="skip", showlegend=False))
    ax = dict(visible=False, showbackground=False)
    xs = [s["x"] for s in mine] + [s["x"] + s["dx"] for s in mine]
    ys = [s["y"] for s in mine] + [s["y"] + s["dy"] for s in mine]
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor="rgba(0,0,0,0)",
                      scene=dict(xaxis=ax, yaxis=ax, zaxis=ax, aspectmode="data", dragmode="orbit",
                                 camera=dict(eye=dict(x=1.25, y=-1.6, z=1.1) if whole else dict(x=0.75, y=-1.35, z=1.8))),
                      hoverlabel=dict(bgcolor="#FFFFFF", bordercolor="#E4DAF7", font=dict(color=AUBERGINE, size=ui.T["small"])))
    if not whole and xs:                       # a little air around the apartment, the floor plan reads from above
        pad = 0.15 * max(max(xs) - min(xs), max(ys) - min(ys))
        fig.update_layout(scene=dict(xaxis=dict(range=[min(xs) - pad, max(xs) + pad], **ax),
                                     yaxis=dict(range=[min(ys) - pad, max(ys) + pad], **ax), zaxis=dict(range=[min(s["z"] for s in mine) - 0.5,
                                                                                                               max(s["z"] + s["dz"] for s in mine) + 1], **ax)))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False, "scrollZoom": True})


def view_iso(g, unit_id, u, rooms, whole, angle=35, height=470):
    """Compatibility view without WebGL: isometric drawing (SVG). Rotate with the slider, drag to move, scroll to zoom."""
    mine = _rooms_3d(g, unit_id, u, rooms, whole)
    others = [s for s in g["spaces"] if s["unit"] != unit_id] if whole else []
    a = np.radians(angle)
    ca, sa, tilt = np.cos(a), np.sin(a), 0.5

    def proj(x, y, z):
        return x * ca - y * sa, (x * sa + y * ca) * tilt + z

    def depth(b):
        return (b["x"] + b["dx"] / 2) * sa + (b["y"] + b["dy"] / 2) * ca - b["z"] * 0.01

    fig = go.Figure()
    if others:
        xs, ys = [], []
        for b in others:
            for (x0, y0), (x1, y1) in [((0, 0), (1, 0)), ((1, 0), (1, 1)), ((1, 1), (0, 1)), ((0, 1), (0, 0))]:
                for z in (b["z"], b["z"] + b["dz"]):
                    p0 = proj(b["x"] + x0 * b["dx"], b["y"] + y0 * b["dy"], z)
                    p1 = proj(b["x"] + x1 * b["dx"], b["y"] + y1 * b["dy"], z)
                    xs += [p0[0], p1[0], None]; ys += [p0[1], p1[1], None]
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color="#DCD4EA", width=0.7), hoverinfo="skip", showlegend=False))
    shade = {"top": 1.0, "front": 0.82, "side": 0.68}
    from plotly.colors import hex_to_rgb
    for b in sorted(mine, key=depth, reverse=True):          # far first, near last
        x0, y0, z0, x1, y1, z1 = b["x"], b["y"], b["z"], b["x"] + b["dx"], b["y"] + b["dy"], b["z"] + b["dz"]
        faces = {"top": [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
                 "front": [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)] if ca > 0 else [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)],
                 "side": [(x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)] if sa > 0 else [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]}
        rgb = hex_to_rgb(COND_COLORS[b["condition"]])
        for face, pts in faces.items():
            P = [proj(*p) for p in pts] + [proj(*pts[0])]
            col = "rgb({},{},{})".format(*[int(c * shade[face]) for c in rgb])
            fig.add_trace(go.Scatter(x=[p[0] for p in P], y=[p[1] for p in P], mode="lines", fill="toself", fillcolor=col,
                                     line=dict(color="#FFFFFF", width=1), hoveron="fills", hoverinfo="text",
                                     text=f"{b['name']}, {b['area']:.1f} m², condition {b['condition'].lower()}", showlegend=False))
        if not whole:
            c = proj((x0 + x1) / 2, (y0 + y1) / 2, z1)
            fig.add_annotation(x=c[0], y=c[1], text=b["name"], showarrow=False,
                               font=dict(size=ui.T["small"] - 1, color=ui.COND_TEXT_COLOR[b["condition"]]))
    fig.update_xaxes(visible=False); fig.update_yaxes(visible=False, scaleanchor="x")
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      dragmode="pan", hoverlabel=dict(bgcolor="#FFFFFF", font=dict(color=AUBERGINE, size=ui.T["small"])))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False, "scrollZoom": True})


def layout_widget(D, unit_id, u, rooms, height):
    with st.container(border=True, height=height):
        head = st.columns([1.4, 1], vertical_alignment="top")
        with head[0]:
            widget_head("Apartment layout")
        with head[1]:
            mode = st.segmented_control("View", ["2D", "3D"], default="3D", key=f"lay_{unit_id}", label_visibility="collapsed")
        mode = mode or "3D"
        g = geometry(u["building_id"], ui._stamp()) if mode == "3D" else None
        if mode == "3D" and g is None:
            st.info("No 3D model for this building yet. Run python run_pipeline.py --ifc")
            mode = "2D"
        if mode == "2D":
            layout_sketch(rooms, u)
        else:
            scope = st.segmented_control("Scope", ["Apartment only", "In the building"], default="Apartment only",
                                         key=f"scope_{unit_id}", label_visibility="collapsed") or "Apartment only"
            c = st.columns([1, 1.3], vertical_alignment="center")
            compat = c[0].toggle("Simple view", key=f"compat_{unit_id}", help="Drawing without WebGL, for browsers that do not show 3D")
            whole = scope == "In the building"
            if compat:
                angle = c[1].slider("Rotate", -80, 80, 35, 5, key=f"ang_{unit_id}", label_visibility="collapsed")
                view_iso(g, unit_id, u, rooms, whole, angle, height=height - 250)
            else:
                view_3d(g, unit_id, u, rooms, whole, height=height - 250)
        legend_chips()


# profile
def apartment_profile(D, unit_id, editable):
    u = D["units"].set_index("unit_id").loc[unit_id]
    rooms = D["rooms"][D["rooms"]["unit_id"] == unit_id]
    gap = (u["current_rent_chf_month"] / u["l1_chf_month"] - 1) if pd.notna(u["current_rent_chf_month"]) else np.nan
    kpi_row([("Net yield", pct(u["net_yield"]), "on estimated value", "key"),
             ("Rent per month", chf(u["current_rent_chf_month"], "") if pd.notna(u["current_rent_chf_month"]) else "–",
              status_chip(u["status"]), ""),
             ("Market rent per month", chf(u["l1_chf_month"], ""),
              (chip(f"{pct(-gap, 0)} upside", True) if gap < 0 else chip(f"{pct(gap, 0)} above", False)) + " vs rent today"
              if pd.notna(gap) else "benchmark for re-letting", ""),
             ("Rating", u["rating"], f'<span class="chip" style="background:{ui.RATING_TABLE[u["rating"]][0]};color:'
              f'{ui.RATING_TABLE[u["rating"]][1]}">{u["rating"]}</span> A as new to E poor',
              "accent" if u["is_candidate"] else "")])
    st.write("")
    st.markdown(f'<div class="card"><div class="panel-title" style="margin-bottom:6px">Profile</div><p class="text">{profile_text(u)}</p></div>',
                unsafe_allow_html=True)
    st.write("")
    H1, H2 = 680, 480
    left, right = st.columns([1, 1.25])
    with left, st.container(border=True, height=H1):
        widget_head("General information")
        addr = u["address"] if isinstance(u.get("address"), str) and u["address"] else None
        rows(([("Address", addr)] if addr else []) +
             [("Postal code and municipality", f"{u['postal_code']} {u['municipality']}"), ("Location", u["location"]),
              ("Building", u["building_id"]), ("Floor", floor_text(u["storey"]).capitalize()),
              ("Rooms", f"{u['rooms']:.1f}"), ("Living area", f"{u['rentable_m2']:.0f} m²"), ("Built", int(u["construction_year"])),
              ("Status", status_chip(u["status"])), ("Tenant", u["tenant_id"] if pd.notna(u["tenant_id"]) else "–"),
              ("Lease start", day(u["lease_start"])), ("Move out", day(u["move_out"])),
              ("Built-in wardrobes", "Yes" if u["wardrobes_present"] else "No"), ("Last survey", day(u["survey_date"])),
              ("Next condition check", day(pd.Timestamp(u["survey_date"]) + pd.DateOffset(years=1)) if pd.notna(u["survey_date"]) else "–")])
    with right:
        layout_widget(D, unit_id, u, rooms, H1)
    left, right = st.columns(2)
    with left, st.container(border=True, height=H2):
        widget_head("Renovation evaluation")
        ev = D["option_eval"][D["option_eval"]["unit_id"] == unit_id].copy()
        yes, no = (("Positive NPV", "Does not pay off") if u["occupancy_status"] == "occupied"   # occupied: no return hurdle
                   else ("Clears the hurdle", "Does not clear the hurdle"))
        ev["result"] = np.where(ev["passed"], yes, no)
        ev["npv_text"] = ev["npv_chf"].map(lambda v: chf(v, "k"))
        order = [OPTION_LABEL[o] for o in ["O1", "O2", "O3", "O4", "O5", "O6"]]
        fig = px.bar(ev, y="option", x="npv_chf", color="result", text="npv_text", orientation="h",
                     color_discrete_map={yes: VIOLETT, no: NEUTRAL},
                     category_orders={"option": order, "result": [yes, no]},
                     hover_data={"reason_text": True, "npv_text": False})
        fig.update_traces(textposition="outside")
        lo, hi = (ev["npv_chf"].min(), ev["npv_chf"].max()) if len(ev) else (0, 1)
        span = max(hi, 0) - min(lo, 0) or 1
        fig.update_xaxes(title=None, range=[min(lo, 0) - 0.3 * span, max(hi, 0) + 0.3 * span], tickprefix="CHF ")
        fig.update_yaxes(title=None)
        show(fig, 290, hover="CHF %{x:,.0f}")
        if u["is_candidate"]:
            best = ev[ev["option_id"] == u["recommended_option"]]
            check = ", review the yield" if len(best) and bool(best["yield_review"].iloc[0]) else ""
            st.markdown(f'<span class="badge" style="background:{VIOLETT}">Recommended: {u["option"]}{check}</span>', unsafe_allow_html=True)
        elif isinstance(u["reason_text"], str):
            st.markdown(f'<span class="badge" style="background:{GRAU}">{u["decision_text"]}: {u["reason_text"].lower()}</span>',
                        unsafe_allow_html=True)
    with right, st.container(border=True, height=H2):
        widget_head("Condition of areas")
        parts = pd.DataFrame({"part": list(PARTS.values()), "condition": [u[c] for c in PARTS]})
        parts["class"] = parts["condition"].map(lambda c: COND_CLASS.get(int(c)) if pd.notna(c) else "Not rated")
        fig = px.bar(parts, y="part", x="condition", orientation="h", color="class", color_discrete_map=COND_COLORS, text="condition",
                     category_orders={"part": list(PARTS.values()), "class": ["Good", "Fair", "Poor"]})
        fig.update_traces(textposition="outside")
        fig.update_xaxes(range=[0, 5.5], dtick=1, title=None); fig.update_yaxes(title=None)
        show(fig, 290, hover="%{x}")
    if editable:
        condition_form(D, unit_id)


# new condition survey (adds rows to data/portfolio.xlsx)
def condition_form(D, unit_id):
    u = D["units"].set_index("unit_id").loc[unit_id]
    wet = D["rooms"][(D["rooms"]["unit_id"] == unit_id) & D["rooms"]["use"].isin(["kitchen", "bathroom", "wc_shower"])]
    wet = room_names(wet)
    with st.expander("Record a new condition survey", icon=":material/edit_note:"):
        st.markdown('<div class="panel-note">The survey is added as new rows (the old survey stays in the history). '
                    'Saving recalculates the portfolio; if a check blocks, nothing is changed.</div>', unsafe_allow_html=True)
        with st.form(f"survey_{unit_id}"):
            new = {}
            c = st.columns(2)
            for i, r in enumerate(wet.itertuples()):
                cur = u["kitchen_condition"] if r.use == "kitchen" else u["bathroom_condition"]
                new[("room", r.room_key, "kitchen" if r.use == "kitchen" else "bathroom")] = c[i % 2].slider(
                    r.name, 1, 5, int(cur), help="1 poor, 5 new")
            for i, (cat, name) in enumerate((("flooring", "Floors"), ("walls_ceilings", "Walls"), ("appliances", "Appliances"))):
                new[("cat", None, cat)] = c[(i + len(wet)) % 2].slider(name, 1, 5, int(u[f"{cat}_condition"]), help="1 poor, 5 new")
            ward = st.checkbox("Built-in wardrobes present", value=bool(u["wardrobes_present"]))
            when = st.date_input("Survey date", value=pd.Timestamp.today().date(), format="DD.MM.YYYY")
            if st.form_submit_button("Save survey and recalculate", type="primary"):
                old = store.read_sheet("portfolio", "apartment_screening")
                latest = old[old["unit_id"] == unit_id].sort_values("survey_date").drop_duplicates(["category", "room_key"], keep="last")
                ids = iter(store.next_ids(old["screening_id"], "S", 5, len(new) + 1))
                add = []
                for (kind, key, cat), score in new.items():
                    prev = latest[(latest["category"] == cat) & ((latest["room_key"] == key) if key else latest["room_key"].isna())]
                    p = prev.iloc[0] if len(prev) else {}
                    add.append({"screening_id": next(ids), "unit_id": unit_id, "room_key": key, "category": cat, "condition_score": float(score),
                                "standard_score": p.get("standard_score", 3.0), "last_renovation_year": p.get("last_renovation_year"),
                                "equipment_present": "yes", "survey_date": pd.Timestamp(when)})
                add.append({"screening_id": next(ids), "unit_id": unit_id, "room_key": None, "category": "built_in_wardrobes",
                            "condition_score": None, "standard_score": None, "last_renovation_year": None,
                            "equipment_present": "yes" if ward else "no", "survey_date": pd.Timestamp(when)})
                with st.spinner("Saving and recalculating the portfolio"):
                    with store.transaction(["portfolio"], f"survey {unit_id}") as tx:
                        store.write_sheet("portfolio", "apartment_screening", pd.DataFrame(add), mode="append")
                result_message(tx, f"Survey of {unit_id} saved.")


def result_message(tx, success):
    """Feedback of a write transaction."""
    if tx.get("error"):
        msg = tx["error"]
        if "Permission" in msg:
            msg = "A file in data/ is open in Excel. Close it and save again."
        st.error(f"Nothing was changed. {msg}")
    elif tx["ok"]:
        st.cache_data.clear()
        st.session_state["flash"] = f"{success} Recalculated in {tx['run'].get('seconds', '?')} s."
        st.rerun()
    else:
        st.error("The quality gate blocked the change, the old data is back. Findings:")
        f = pd.DataFrame(tx["run"].get("blocking_findings", []))
        if len(f):
            st.dataframe(f, hide_index=True, width="stretch")
        else:
            st.code(tx["run"].get("error", "") + "\n" + tx["run"].get("log", "")[-1500:])
