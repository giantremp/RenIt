"""Portfolio management, add property: a new building with its apartments.
Mandatory fields are marked with *. Keys (building, apartment, room, tenant, survey) are generated, rooms come from the room
program of the same apartment type in our portfolio. Saving writes data/, writes the IFC of the new building (existing models stay) and recalculates
everything; if the quality gate blocks, nothing is changed."""
import pandas as pd
import streamlit as st
from cockpit import ui
from cockpit.profile import result_message
from cockpit.ui import store

ui.setup("Add property")
D = ui.data()
if st.session_state.get("added"):
    new = st.session_state["added"]
    st.success(f"Added and recalculated: {', '.join(new)}. The new data is in every page, the market analysis and the 3D model.")
    c = st.columns(min(len(new), 6))
    for col, uid in zip(c, new[:6]):
        if col.button(f"Open {uid}", key=f"open_{uid}"):
            ui.open_apartment(uid)


@st.cache_data(show_spinner=False)
def current(stamp):
    ctx = store.current_context()
    return {k: v for k, v in ctx.items() if k.startswith(("portfolio.", "tenants.", "market_data.market_rent"))}


@st.cache_data(show_spinner=False)
def municipalities():
    return store.municipalities()


ctx = current(tuple(store.file_hash(store.FILES[b]) for b in ("portfolio", "tenants", "market_data")))
B = ctx["portfolio.building"]
STATUS = {"Occupied": "occupied", "Notice given": "notice_given", "Vacant": "vacant"}
COND = "1 poor to 5 new"

mode = "New building"

with st.container(border=True):
    ui.widget_head("Building", "Fields with * are required. The building key is generated: " + store.next_building_id(B))
    mun = municipalities()
    c = st.columns([2, 1, 1])
    address = c[0].text_input("Street and number *", placeholder="Seestrasse 12")
    names = mun["municipality"].tolist()
    town = c[1].selectbox("Municipality *", names, index=names.index("Kloten") if "Kloten" in names else 0,
                          help="All 160 municipalities of Kanton Zürich")
    plz = c[2].number_input("Postal code *", min_value=8000, max_value=8999, value=8302 if town == "Kloten" else 8000, step=1)
    c = st.columns([1, 1, 1, 1])
    if town == "Zürich":
        kreis = c[0].selectbox("City district *", list(range(1, 13)), format_func=lambda k: f"Kreis {k}")
        lclass = f"zurich_k{kreis:02d}"
    elif town == "Winterthur":
        lclass = "city_of_winterthur"
        c[0].text_input("Location class", "City of Winterthur", disabled=True)
    else:
        known = B.loc[B["municipality"] == town, "location_class"]
        options = {"agglomeration": "Agglomeration", "lake": "Lake Zürich", "rural": "Rural"}
        default = list(options).index(known.iloc[0]) if len(known) and known.iloc[0] in options else 0
        lclass = c[0].selectbox("Location class *", list(options), index=default, format_func=options.get,
                                help="Sets the market rent statistics (L1) and the location group in the cockpit")
    year = c[1].number_input("Year of construction *", min_value=1850, max_value=pd.Timestamp.today().year + 1, value=1995, step=1)
    max_floor = c[2].number_input("Upper floors", min_value=0, max_value=12, value=3, step=1, help="Floors above the ground floor (EG)")
    per_floor = c[3].number_input("Apartments per floor", min_value=1, max_value=8, value=2, step=1)
    m = mun.set_index("municipality").loc[town]
    e, n = store.wgs84_to_lv95(m["lat"], m["lon"])
    with st.expander("Coordinates (filled from the centre of the municipality)"):
        cc = st.columns(2)
        e = cc[0].number_input("LV95 east", value=e, step=10)
        n = cc[1].number_input("LV95 north", value=n, step=10)
    building = {"new": True, "building_id": store.next_building_id(B), "address": address.strip(), "postal_code": int(plz),
                "municipality": town, "bfs_nr": int(m["bfs_nr"]), "location_class": lclass, "construction_year": int(year),
                "lv95_e": int(e), "lv95_n": int(n)}
    rows_default = [{"Floor *": "EG" if f == 0 else f"OG{f:02d}", "Rooms *": [3.5, 4.5, 2.5][(f + i) % 3]}
                    for f in range(int(max_floor) + 1) for i in range(int(per_floor))]

floors_all = ["EG"] + [f"OG{f:02d}" for f in range(1, int(max_floor) + 2)]
draft_key = f"draft_{mode}_{building.get('building_id')}_{max_floor}_{len(rows_default)}"
if draft_key not in st.session_state:
    df = pd.DataFrame(rows_default)
    df["m² *"] = df["Rooms *"].map({1.5: 38, 2.5: 58, 3.5: 78, 4.5: 102, 5.5: 125})
    df["Balcony"] = True
    df["Status *"] = "Vacant"
    df["Rent per month"] = float("nan")
    df["Lease start"] = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    df["Move out"] = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    st.session_state[draft_key] = df
CONDS = ["Kitchen *", "Bathroom *", "Floors *", "Walls *", "Appliances *"]

with st.container(border=True):
    ui.widget_head("Apartments", "One row per apartment. Add or delete rows at the end of the table. Rent and lease start are required "
                   "when the apartment is let, the move out date when notice is given")
    cfg = {"Floor *": st.column_config.SelectboxColumn(options=floors_all, required=True, width=80),
           "Rooms *": st.column_config.SelectboxColumn(options=store.ROOM_TYPES, required=True, width=80),
           "m² *": st.column_config.NumberColumn(min_value=15, max_value=400, step=1, required=True, width=70, help="rentable area"),
           "Balcony": st.column_config.CheckboxColumn(width=80),
           "Status *": st.column_config.SelectboxColumn(options=list(STATUS), required=True, width=120),
           "Rent per month": st.column_config.NumberColumn(min_value=0, max_value=20000, step=5, format="CHF %d", width=130),
           "Lease start": st.column_config.DateColumn(format="DD.MM.YYYY", width=110),
           "Move out": st.column_config.DateColumn(format="DD.MM.YYYY", width=110)}
    apts_ui = st.data_editor(st.session_state[draft_key], column_config=cfg, num_rows="dynamic", hide_index=True, width="stretch",
                             key=f"ed_{draft_key}").reset_index(drop=True)

with st.container(border=True):
    ui.widget_head("Condition survey", "One row per apartment above. Condition " + COND + ". Rating, renovation evaluation and the yearly "
                   "check date follow from it")
    n = len(apts_ui)
    cond0 = pd.DataFrame({"Apartment": [f"{i + 1}: {f}, {r} rooms" for i, (f, r) in enumerate(zip(apts_ui["Floor *"], apts_ui["Rooms *"]))]})
    for c in CONDS:
        cond0[c] = 3
    cond0["Wardrobes"] = False
    cfg2 = {"Apartment": st.column_config.TextColumn(disabled=True, width=170),
            "Wardrobes": st.column_config.CheckboxColumn(width=90, help="built-in wardrobes present")}
    for c in CONDS:
        cfg2[c] = st.column_config.NumberColumn(min_value=1, max_value=5, step=1, required=True, width=90, help=COND)
    cond_ui = st.data_editor(cond0, column_config=cfg2, num_rows="fixed", hide_index=True, width="stretch",
                             key=f"cond_{draft_key}_{n}").reset_index(drop=True)
    c = st.columns([1, 3])
    survey = c[0].date_input("Survey date *", value=pd.Timestamp.today().date(), format="DD.MM.YYYY")

apts = pd.DataFrame({"storey": apts_ui["Floor *"], "rooms": pd.to_numeric(apts_ui["Rooms *"]), "rentable_m2": apts_ui["m² *"],
                     "balcony": apts_ui["Balcony"].fillna(False).astype(bool), "status": apts_ui["Status *"].map(STATUS),
                     "rent_chf_month": apts_ui["Rent per month"], "lease_start": pd.to_datetime(apts_ui["Lease start"]),
                     "move_out": pd.to_datetime(apts_ui["Move out"]), "kitchen": cond_ui["Kitchen *"], "bathroom": cond_ui["Bathroom *"],
                     "flooring": cond_ui["Floors *"], "walls_ceilings": cond_ui["Walls *"], "appliances": cond_ui["Appliances *"],
                     "wardrobes": cond_ui["Wardrobes"].fillna(False).astype(bool)}).dropna(how="all", subset=["storey", "rooms", "rentable_m2"])

msgs = []
if building.get("new") and not building["address"]:
    msgs.append("Building: street and number are required")
if apts.empty:
    msgs.append("Add at least one apartment")
else:
    msgs += store.validate_new_apartments(apts)
rows, findings = None, pd.DataFrame()
if not msgs:
    try:
        rows = store.build_new_property(building, apts, survey, ctx)
        findings = store.check_new_rows(rows)
    except Exception as e:  # noqa: BLE001
        msgs.append(str(e))

with st.container(border=True):
    ui.widget_head("Check and save")
    if msgs:
        for m_ in msgs:
            st.markdown(f'<div class="row"><span style="color:{ui.NEGATIV}">{m_}</span></div>', unsafe_allow_html=True)
    elif len(findings) and (findings["severity"] == "blocking").any():
        st.error("The new rows do not pass the data dictionary:")
        st.dataframe(findings, hide_index=True, width="stretch")
    else:
        new_units = rows["portfolio.unit"]["unit_id"].tolist()
        ui.minis([("Apartments", f"{len(new_units)}"), ("Rooms generated", f"{len(rows['portfolio.room'])}"),
                  ("Rentable area", f"{rows['portfolio.unit']['rentable_m2'].sum():,.0f} m²"),
                  ("Keys", f"{new_units[0]} to {new_units[-1].split('.')[1]}" if len(new_units) > 1 else new_units[0])])
        with st.expander("Rows that will be written"):
            for name, df in rows.items():
                st.markdown(f'<div class="panel-sub">{name.replace(".", " ")}</div>', unsafe_allow_html=True)
                st.dataframe(df, hide_index=True, width="stretch")
        new_town = building.get("new") and building["municipality"] not in set(B["municipality"])
        if new_town:
            has_market = building["bfs_nr"] in set(D["asking_rents"]["bfs_nr"])
            st.markdown(f'<div class="panel-note">{building["municipality"]} is new in the portfolio: it will appear in the market analysis'
                        f'{"" if has_market else " (no asking rents yet, add them under Data management)"}.</div>', unsafe_allow_html=True)
        if st.button("Save and recalculate", type="primary", icon=":material/save:"):
            with st.spinner("Writing data, creating the IFC of the new building and recalculating (about 6 seconds)"):
                tx = store.save_new_property(rows, f"add {building['building_id']} {len(new_units)} apartments")
            if tx.get("ok"):
                st.session_state["added"] = new_units
                st.session_state.pop(draft_key, None)
            result_message(tx, f"{len(new_units)} apartments added.")
