"""FLFG RenIt: model functions along KPI tree v6.1.

The notebooks call these functions step by step; each function hands one table to the next
(course rule: every stage hands a table to the next one, the model stays the single source).

KPI tree codes used in names and comments:
  L1 market rent as is, L2 uplift_max, L3 rent cap, L4 measure capex, L5 value adding share
  L6 room value share, L7 reference rate, L8 useful life, L9 current rent, L10 condition
  L11 works duration, L12 rent reduction occupied, L13 discount rate
  U uplift, Ra rent after renovation, AI Art. 14 cap, A incremental rent, C incremental investment
  M0 maintenance in O0, D rent loss, RV residual value, B depreciation, T evaluation period
  G1 screening, G2 options, G3 NPV, G4 hurdle, G5 selection, G6 capital allocation
"""
from pathlib import Path
import numpy as np
import pandas as pd

WEEKS_PER_MONTH = 4.33

# IFC values are German (Pset beyondBIM), the model works in English: translate once (course S4 step 1)
USE_TRANSLATION = {"Wohnen": "living", "Zimmer": "bedroom", "Küche": "kitchen", "Bad": "bathroom",
                   "Dusche/WC": "wc_shower", "Entrée": "entry", "Reduit": "storage", "Balkon": "balcony",
                   "Keller": "cellar"}

WORKBOOKS = {"portfolio": ["building", "unit", "room", "apartment_screening"],
             "tenants": ["rent_roll"],
             "market_data": ["market_rent", "comparables", "asking_rents", "sources"],
             "renovation_parameters": ["renovation_library", "room_value_weight", "option_template", "sources"],
             "model_parameters": ["parameters", "assumptions"]}


# sources (01 extraction)
def load_sources(data_dir):
    """Read every input sheet into a dict {'<file>.<sheet>': DataFrame}. Nothing is changed here."""
    data_dir = Path(data_dir)
    out = {}
    for book, sheets in WORKBOOKS.items():
        for sh in sheets:
            dtype = {"postal_code": str} if sh in ("building", "comparables") else None
            out[f"{book}.{sh}"] = pd.read_excel(data_dir / f"{book}.xlsx", sheet_name=sh, dtype=dtype)
    # surveys are appended, never overwritten: the model works on the latest survey per unit, part and room
    out["portfolio.apartment_screening_all"] = out["portfolio.apartment_screening"]
    out["portfolio.apartment_screening"] = latest_screening(out["portfolio.apartment_screening"])
    return out


def latest_screening(screening):
    """One row per unit, category and room: the most recent survey (history stays in data/portfolio.xlsx)."""
    s = screening.assign(_d=pd.to_datetime(screening["survey_date"]))
    s = s.sort_values(["_d", "screening_id"]).drop_duplicates(["unit_id", "category", "room_key"], keep="last")
    return s.drop(columns="_d").sort_values("screening_id").reset_index(drop=True)


def periods(asking):
    """Latest period in the asking rents and the same quarter one year before (or the period before, if missing)."""
    ps = sorted(asking["period"].dropna().astype(str).unique())
    if not ps:
        return None, None
    latest = ps[-1]
    year, q = latest.split("-")
    previous = f"{int(year) - 1}-{q}"
    return latest, previous if previous in ps else (ps[-2] if len(ps) > 1 else None)


def load_parameters(parameters):
    """parameters sheet to dict with numbers as float, the valuation date as Timestamp, rest as text."""
    p = {}
    for r in parameters.itertuples(index=False):
        v = r.value
        try:
            v = float(v)
        except (TypeError, ValueError):
            v = str(v)
        p[r.parameter] = v
    p["valuation_date"] = pd.Timestamp(p["valuation_date"])
    return p


# extract the IFC (01 extraction)
def extract_rooms(ifc_path):
    """IFC to one row per IfcSpace (course S4 step 1): key parts from the Name, properties from the Psets."""
    import ifcopenshell
    import ifcopenshell.util.element as ue
    model = ifcopenshell.open(str(ifc_path))
    rows = []
    for space in model.by_type("IfcSpace"):
        psets = ue.get_psets(space)
        bb = psets.get("beyondBIM", {})
        q = psets.get("BaseQuantities", {})
        building, storey, unit, room = space.Name.split(".")
        rows.append({"room_key": space.Name, "building_id": building, "storey": storey, "unit": unit, "room_no": room,
                     "room_name": space.LongName, "use_de": bb.get("Nutzung"), "sia416": bb.get("SIA416"),
                     "unit_type": bb.get("Typ"), "rentable": bb.get("Vermietbar"),
                     "net_area_m2": q.get("NetFloorArea"), "global_id": space.GlobalId})
    return pd.DataFrame(rows)


def extract_buildings(ifc_path):
    """IfcBuilding with Pset_FLFG to one row per building."""
    import ifcopenshell
    import ifcopenshell.util.element as ue
    model = ifcopenshell.open(str(ifc_path))
    rows = []
    for b in model.by_type("IfcBuilding"):
        ps = ue.get_psets(b).get("Pset_FLFG", {})
        rows.append({"building_id": b.Name, "postal_code": ps.get("PostalCode"), "municipality": ps.get("Municipality"),
                     "location_class": ps.get("LocationClass"), "construction_year": ps.get("ConstructionYear"),
                     "global_id": b.GlobalId})
    return pd.DataFrame(rows)


def read_ifc_folder(ifc_dir, building_ids, cache_dir=None):
    """The source model: one IFC per building in ifc_dir to (rooms, buildings). Only buildings of the portfolio are read.
    Each file is parsed once; the result is kept in cache_dir under its content hash, so an unchanged model is not opened again."""
    import hashlib
    ifc_dir = Path(ifc_dir)
    cache_dir = Path(cache_dir) if cache_dir else None
    if cache_dir:
        cache_dir.mkdir(parents=True, exist_ok=True)
    rooms, buildings, missing = [], [], []
    for b in building_ids:
        path = ifc_dir / f"{b}.ifc"
        if not path.exists():
            missing.append(b)
            continue
        h = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        hit = cache_dir / f"{b}_{h}.pkl" if cache_dir else None
        if hit is not None and hit.exists():
            r, bd = pd.read_pickle(hit)
        else:
            r, bd = extract_rooms(path), extract_buildings(path)
            if hit is not None:
                for old in cache_dir.glob(f"{b}_*.pkl"):
                    old.unlink()
                pd.to_pickle((r, bd), hit)
        rooms.append(r); buildings.append(bd)
    if missing:
        raise FileNotFoundError(f"no IFC for {', '.join(missing)} in {ifc_dir} (run tools/make_ifc.py or upload the model)")
    return pd.concat(rooms, ignore_index=True), pd.concat(buildings, ignore_index=True)


def prepare_rooms(rooms):
    """Four new columns (course S4 step 1): translated use, unit key, apartment type as number, rent area."""
    rooms = rooms.copy()
    rooms["use"] = rooms["use_de"].map(USE_TRANSLATION)
    rooms["unit_id"] = rooms["building_id"] + "." + rooms["unit"]          # B01.OG01.W03.02 to B01.W03, cellar stays in the unit
    rooms["rooms"] = rooms["unit_type"].astype(float)
    is_rent_area = rooms["rentable"] & rooms["sia416"].isin(["HNF", "NNF", "VF"])
    rooms["rent_area_m2"] = 0.0
    rooms.loc[is_rent_area, "rent_area_m2"] = rooms.loc[is_rent_area, "net_area_m2"]
    return rooms


def build_units(rooms):
    """rooms to units (groupby on the unit key). The apartment storey is the storey of its rooms above ground."""
    above = rooms[rooms["storey"] != "UG01"]
    units = rooms.groupby("unit_id", as_index=False).agg(
        building_id=("building_id", "first"), rooms=("rooms", "first"), n_spaces=("room_key", "count"),
        rentable_m2=("rent_area_m2", "sum"), net_area_m2=("net_area_m2", "sum"))
    st = above.groupby("unit_id", as_index=False)["storey"].first()
    units = units.merge(st, on="unit_id", how="left", validate="one_to_one")
    counts = rooms.pivot_table(index="unit_id", columns="use", values="room_key", aggfunc="count", fill_value=0)
    units["bedrooms"] = units["unit_id"].map(counts.get("bedroom", pd.Series(dtype=float))).fillna(0).astype(int)
    units["wet_rooms"] = units["unit_id"].map(counts.get("bathroom", 0) + counts.get("wc_shower", 0)).fillna(0).astype(int)
    units["balcony"] = units["unit_id"].map(counts.get("balcony", pd.Series(dtype=float))).fillna(0) > 0
    return units


def area_schedule(rooms, index="use"):
    """Area schedule by SIA 416 (course S2): net area per use and SIA 416 category."""
    return rooms.pivot_table(index=index, columns="sia416", values="net_area_m2", aggfunc="sum",
                             fill_value=0, margins=True, margins_name="Total").round(1)


# L10 screening
def unit_condition(screening):
    """apartment_screening to one row per unit: condition, standard, renovation year per category, L10."""
    s = screening.copy()
    agg = s.groupby(["unit_id", "category"]).agg(condition=("condition_score", "min"), standard=("standard_score", "min"),
                                                 last_renovation_year=("last_renovation_year", "min"),
                                                 equipment_present=("equipment_present", "first"))
    wide = agg.unstack("category")
    wide.columns = [f"{cat}_{v}" for v, cat in wide.columns]
    keep = [c for c in wide.columns if not (c.endswith("_equipment_present") and not c.startswith("built_in_wardrobes"))
            and not (c.startswith("built_in_wardrobes") and not c.endswith("_equipment_present"))]
    wide = wide[keep].reset_index()
    wide["wardrobes_present"] = wide.pop("built_in_wardrobes_equipment_present") == "yes"
    wide["l10_condition"] = wide[["kitchen_condition", "bathroom_condition"]].min(axis=1)    # unit = min(kitchen, bath)
    wide["survey_date"] = wide["unit_id"].map(s.groupby("unit_id")["survey_date"].max())
    return wide


# L1 and L3 market rent
def market_rent_l1(units, buildings, market_rent, P):
    """L1 (CHF/month) from official statistics (market_rent):
    city of Zürich: district median all leases * city ratio new letting / all leases (same rooms class)
    elsewhere:      S02 mean of the municipality group * s02_adjustment (rooms class, construction period)."""
    u = units.copy()
    if not {"location_class", "construction_year"} <= set(u.columns):
        u = u.merge(buildings[["building_id", "location_class", "construction_year"]], on="building_id",
                    how="left", validate="many_to_one")
    city = u["location_class"].str.startswith("zurich_k")
    u["rooms_class"] = np.where(city, u["rooms"].astype(int).clip(2, 4), u["rooms"].astype(int).clip(3, 4))
    u["construction_period"] = np.select([u["construction_year"] < 1945, u["construction_year"] <= 2000],
                                         ["pre_1945", "1945_2000"], "post_2000")
    mr = market_rent
    ratio = (mr[(mr.location_class == "city_of_zurich") & (mr.segment == "new_letting_lt2y")].set_index("rooms_class").rent_chf_m2_month
             / mr[(mr.location_class == "city_of_zurich") & (mr.segment == "all_leases")].set_index("rooms_class").rent_chf_m2_month)
    dist = mr[mr.location_class.str.startswith("zurich_k")][["location_class", "rooms_class", "rent_chf_m2_month"]]
    rest = mr[mr.source_id == "S02"][["location_class", "rooms_class", "construction_period", "rent_chf_m2_month"]]
    a = u[city].merge(dist, on=["location_class", "rooms_class"], how="left", validate="many_to_one")
    a["l1_chf_m2_month"] = a["rent_chf_m2_month"] * a["rooms_class"].map(ratio)
    a["l1_source"] = "S01 district all leases * city new letting ratio"
    b = u[~city].merge(rest, on=["location_class", "rooms_class", "construction_period"], how="left", validate="many_to_one")
    b["l1_chf_m2_month"] = b["rent_chf_m2_month"] * P["s02_adjustment"]
    b["l1_source"] = "S02 municipality group * s02_adjustment"
    out = pd.concat([a, b]).drop(columns="rent_chf_m2_month")
    out["l1_chf_month"] = out["l1_chf_m2_month"] * out["rentable_m2"]
    return out.set_index("unit_id").loc[units["unit_id"]].reset_index()


def renovation_premium(comparables, P):
    """Renovation premium from the listings (feeds L3).
    Listings outside comps_min/max CHF/m² are excluded; new builds since valuation year - 10 are excluded;
    premium = median over postal codes of (median CHF/m² renovated / median CHF/m² not renovated) - 1."""
    c = comparables.copy()
    lim = P["valuation_date"].year - P["comps_recent_years"]
    c["rent_chf_m2_month"] = c["rent_chf_month"] / c["area_m2"]
    c["group"] = np.where(c["construction_year"] >= lim, "new_build",
                          np.where(c["renovation_year"].fillna(0) >= lim, "renovated", "not_renovated"))
    c["used"] = c["rent_chf_m2_month"].between(P["comps_min_chf_m2"], P["comps_max_chf_m2"])
    used = c[c["used"] & (c["group"] != "new_build")]
    by = used.pivot_table(index="postal_code", columns="group", values="rent_chf_m2_month", aggfunc=["median", "count"])
    by.columns = [f"{g}_{s}" for s, g in by.columns]
    by = by.reset_index()
    both = by.dropna(subset=["renovated_median", "not_renovated_median"]).copy()
    both["ratio"] = both["renovated_median"] / both["not_renovated_median"]
    premium = float(both["ratio"].median() - 1)
    by = by.merge(both[["postal_code", "ratio"]], on="postal_code", how="left")
    return premium, by, c


# L6 room value share
def room_value_share(rooms, weights):
    """L6 = area * value_weight / sum over the unit's rooms (weight 0 = not in rent value)."""
    r = rooms.merge(weights[["use", "value_weight"]], on="use", how="left", validate="many_to_one")
    r["value_points"] = r["net_area_m2"] * r["value_weight"]
    r["value_share"] = r["value_points"] / r.groupby("unit_id")["value_points"].transform("sum")
    return r


# formulas of the KPI tree
def annuity_factor(r, T):
    return (1 - (1 + r) ** -T) / r


def npv(C, D, A, RV, r, T):
    """G3: NPV = -C - D + sum t=1..T A / (1+r)^t + RV / (1+r)^T"""
    return -C - D + A * annuity_factor(r, T) + RV / (1 + r) ** T


def nry(A, B, C):
    """G4: net renovation yield = (A - B) / C"""
    return (A - B) / C


def art14_factor(L8, P):
    """AI per CHF value adding investment: 1 / L8 + (L7 + 2 %) * 0.5 + 1 %"""
    return 1 / L8 + (P["reference_rate"] + P["equity_markup"]) * P["interest_averaging_factor"] + P["maintenance_surcharge"]


# G2 measures per unit and option
def measure_rows(units, rooms_v, screening, library, options, P):
    """One row per unit * option * measure with quantity, L4, M0 share, uplift basis, Art. 14 amount, eligibility."""
    opt = options.dropna(subset=["measure_ids"]).assign(measure_id=lambda d: d["measure_ids"].str.split(";")).explode("measure_id")
    lib = library.copy()
    lib_rooms = lib.assign(use=lib["rooms_affected"].str.split(";")).explode("use")[["measure_id", "category", "use"]]

    # condition lookup: per room for kitchen / bathroom, per unit for the other categories (G1)
    s_room = screening.dropna(subset=["room_key"])[["room_key", "category", "condition_score"]]
    s_unit = screening.groupby(["unit_id", "category"], as_index=False).agg(
        cat_condition=("condition_score", "min"), cat_standard=("standard_score", "min"), equipment=("equipment_present", "first"))

    rm = rooms_v[["unit_id", "room_key", "use", "net_area_m2", "value_share"]].merge(lib_rooms, on="use", how="inner")
    rm = rm.merge(s_room, on=["room_key", "category"], how="left", validate="many_to_one")
    rm = rm.merge(s_unit[["unit_id", "category", "cat_condition", "equipment"]], on=["unit_id", "category"], how="left", validate="many_to_one")
    rm["condition"] = rm["condition_score"].fillna(rm["cat_condition"])
    rm["gap"] = (5 - rm["condition"]) / 4                                    # condition gap (5 - L10) / 4
    wardrobe = rm["category"] == "built_in_wardrobes"
    rm.loc[wardrobe, "gap"] = np.where(rm.loc[wardrobe, "equipment"] == "no", 1.0, 0.0)
    rm["share_gap"] = rm["value_share"] * rm["gap"]
    per = rm.groupby(["unit_id", "measure_id"], as_index=False).agg(
        n_rooms=("room_key", "count"), area_m2=("net_area_m2", "sum"), share=("value_share", "sum"), share_gap=("share_gap", "sum"))

    m = units[["unit_id"]].merge(opt[["option_id", "measure_id"]], how="cross")
    m = m.merge(lib, on="measure_id", how="left", validate="many_to_one")
    m = m.merge(per, on=["unit_id", "measure_id"], how="left", validate="many_to_one").fillna({"n_rooms": 0, "area_m2": 0, "share": 0, "share_gap": 0})
    m = m.merge(s_unit, on=["unit_id", "category"], how="left", validate="many_to_one")

    m["quantity"] = np.select([m.cost_basis == "chf_per_unit", m.cost_basis == "chf_per_m2_room_area"],
                              [1.0, m["area_m2"]], m["n_rooms"])               # per bathroom / per bedroom = number of rooms
    m["L4_capex_chf"] = m[f"cost_{P['renovation_cost_scenario']}_chf"] * m["quantity"]
    m["applicable"] = (m["n_rooms"] > 0) & ~((m["category"] == "built_in_wardrobes") & (m["equipment"] == "yes"))
    m["value_adding"] = m["value_add_share"] > 0
    m["eligible"] = ((m["cat_condition"] <= P["condition_trigger"]) | (m["cat_standard"] <= P["standard_trigger"])
                     | (m["equipment"] == "no"))
    due = m["cat_condition"] <= P["condition_trigger"]
    m["M0_chf"] = np.where(due, m["L4_capex_chf"] * (1 - m["value_add_share"]), 0.0)          # would be spent in O0 anyway
    m["W_chf"] = m["value_add_share"] * m["L4_capex_chf"]                                       # W = L5 * L4
    m["AI_chf_year"] = m["W_chf"] * art14_factor(m["useful_life_years"], P)
    m = m[m["applicable"]].reset_index(drop=True)
    return m


# G3 and G4 evaluate options
def evaluate_options(m, units, P):
    """unit * option: A, C, D, RV, B, T, NPV, NRY and the gates G2 and G4."""
    m = m.merge(units[["unit_id", "l1_chf_month"]], on="unit_id", how="left", validate="many_to_one")
    m["U_chf_month"] = m["l1_chf_month"] * m["uplift_max"] * m["share_gap"]                   # U = L1 * L6 * L2 * gap
    m["L8_value_adding"] = np.where(m["value_adding"], m["useful_life_years"], np.nan)
    m["eligible_va"] = m["eligible"] & m["value_adding"]
    g = m.groupby(["unit_id", "option_id"], as_index=False).agg(
        measures=("measure_id", lambda s: ";".join(s)), capex_chf=("L4_capex_chf", "sum"), M0_chf=("M0_chf", "sum"),
        U_chf_month=("U_chf_month", "sum"), AI_chf_year=("AI_chf_year", "sum"), works_weeks=("works_weeks", "max"),
        tenant_feasible=("tenant_feasible", "all"), has_value_adding=("value_adding", "any"),
        min_life_value_adding=("L8_value_adding", "min"),
        eligible_value_adding=("eligible_va", "any"))
    g["T_years"] = np.minimum(P["npv_horizon_years"], g["min_life_value_adding"].fillna(P["npv_horizon_years"]))
    m = m.merge(g[["unit_id", "option_id", "T_years"]], on=["unit_id", "option_id"], how="left")
    m["RV_part"] = m["L4_capex_chf"] * np.maximum(0, (m["useful_life_years"] - m["T_years"]) / m["useful_life_years"])
    g = g.merge(m.groupby(["unit_id", "option_id"], as_index=False)["RV_part"].sum().rename(columns={"RV_part": "RV_chf"}),
                on=["unit_id", "option_id"], how="left", validate="one_to_one")

    cols = ["unit_id", "occupancy_status", "l1_chf_month", "l3_chf_month", "current_rent_chf_month", "previous_rent_chf_month"]
    e = g.merge(units[cols], on="unit_id", how="left", validate="many_to_one")
    occ = e["occupancy_status"] == "occupied"
    e["Ra_chf_month"] = np.minimum(e["l1_chf_month"] + e["U_chf_month"], e["l3_chf_month"])
    e["cap_binding"] = e["l1_chf_month"] + e["U_chf_month"] > e["l3_chf_month"]
    e["A_chf_year"] = np.where(occ, np.maximum(0, np.minimum(e["AI_chf_year"], 12 * (e["Ra_chf_month"] - e["current_rent_chf_month"]))),
                               12 * (e["Ra_chf_month"] - e["l1_chf_month"]))
    e["C_chf"] = e["capex_chf"] - e["M0_chf"]
    e["L11_months"] = e["works_weeks"] / WEEKS_PER_MONTH
    e["D_chf"] = np.where(occ, e["L11_months"] * P["rent_reduction_occupied"] * e["current_rent_chf_month"],
                          e["L11_months"] * e["l1_chf_month"])
    e["B_chf_year"] = e["C_chf"] / e["T_years"]
    r = P["discount_rate"]
    e["npv_chf"] = npv(e["C_chf"], e["D_chf"], e["A_chf_year"], e["RV_chf"], r, e["T_years"])
    e["nry"] = nry(e["A_chf_year"], e["B_chf_year"], e["C_chf"])
    e["npv_per_chf"] = e["npv_chf"] / e["C_chf"]
    e["rent_uplift_pct"] = np.where(occ, e["A_chf_year"] / (12 * e["current_rent_chf_month"]),
                                    e["Ra_chf_month"] / e["l1_chf_month"] - 1)

    # G2 and G4
    e["g2_eligible"] = e["has_value_adding"] & e["eligible_value_adding"] & (~occ | e["tenant_feasible"])
    hurdle_ok = occ | (e["nry"] >= P["nry_hurdle"])
    e["g4_pass"] = (e["npv_chf"] > 0) & hurdle_ok
    e["passed"] = e["g2_eligible"] & e["g4_pass"]
    prev = e["previous_rent_chf_month"].fillna(e["current_rent_chf_month"])
    e["legal_review"] = ~occ & (e["Ra_chf_month"] > (1 + P["legal_flag_rent_increase_vs_previous"]) * prev)
    e["reason"] = np.select(
        [~e["has_value_adding"] | ~e["eligible_value_adding"], occ & ~e["tenant_feasible"], e["npv_chf"] <= 0, ~hurdle_ok],
        ["G2 no eligible value adding measure", "G2 not feasible with tenant", "G4 NPV not positive", "G4 NRY below hurdle"],
        "passed")
    return e


# G5 and G6 selection and capital
def select_and_rank(e):
    """G5: per unit the passed option with the highest NPV, else O0.
    G6: rank vacant and notice first, then NPV / C; cumulative capex = capital needed to fund down to this rank."""
    best = e[e["passed"]].sort_values("npv_chf", ascending=False).drop_duplicates("unit_id")
    best = best.assign(priority=np.where(best["occupancy_status"] == "occupied", 1, 0))
    rec = best.sort_values(["priority", "npv_per_chf"], ascending=[True, False]).reset_index(drop=True)
    rec.insert(0, "rank", np.arange(1, len(rec) + 1))
    rec["cum_capex_chf"] = rec["capex_chf"].cumsum()
    rec["cum_npv_chf"] = rec["npv_chf"].cumsum()
    rec["cum_A_chf_year"] = rec["A_chf_year"].cumsum()
    return rec


def capital_scenarios(rec, step=25000, extra=None):
    """Funded package for a range of capital amounts (for cockpits without an input field)."""
    top = int(np.ceil(rec["capex_chf"].sum() / step) * step) + step if len(rec) else step
    caps = sorted(set(list(range(0, top + 1, step)) + ([int(extra)] if extra else [])))
    rows = []
    for cap in caps:
        f = rec[rec["cum_capex_chf"] <= cap]
        C = f["C_chf"].sum()
        rows.append({"capital_chf": cap, "units_funded": len(f), "capex_used_chf": f["capex_chf"].sum(),
                     "capital_unused_chf": cap - f["capex_chf"].sum(), "npv_chf": f["npv_chf"].sum(),
                     "rent_uplift_chf_year": f["A_chf_year"].sum(),
                     "nry_package": (f["A_chf_year"].sum() - f["B_chf_year"].sum()) / C if C else np.nan})
    return pd.DataFrame(rows)


def finding(df, mask, cols, check, severity):
    """Course pattern mask, loc, collect: rows that fail one rule, with the rule and its severity."""
    out = df.loc[mask, cols].copy()
    out["check"] = check
    out["severity"] = severity
    return out


# cockpit helpers
RATING_WEIGHTS = {"kitchen_condition": 2, "bathroom_condition": 2, "flooring_condition": 1,
                  "walls_ceilings_condition": 1, "appliances_condition": 1}


def apartment_rating(units):
    """Rating A to E: condition of the parts weighted like the room value (kitchen and bath twice), assumption M15."""
    w = pd.Series(RATING_WEIGHTS)
    score = (units[w.index] * w).sum(axis=1) / w.sum()
    rating = np.select([score >= 4.5, score >= 3.75, score >= 3.0, score >= 2.25], ["A", "B", "C", "D"], "E")
    return score.round(2), rating


def value_and_yield(units, P):
    """Indicative market value and yields per unit, assumption M16."""
    value = 12 * units["l1_chf_month"] / P["valuation_gross_yield"]
    rent = np.where(units["occupancy_status"] == "vacant", 0.0, units["current_rent_chf_month"].fillna(0))
    gross = 12 * rent / value
    return value, gross, gross * (1 - P["opex_share_non_recoverable"])


def lv95_to_wgs84(e, n):
    """Swisstopo approximation LV95 to WGS84 (accuracy about 1 m), for the map."""
    y, x = (np.asarray(e) - 2600000) / 1e6, (np.asarray(n) - 1200000) / 1e6
    lon = 2.6779094 + 4.728982 * y + 0.791484 * y * x + 0.1306 * y * x ** 2 - 0.0436 * y ** 3
    lat = 16.9023892 + 3.238272 * x - 0.270978 * y ** 2 - 0.002528 * x ** 2 - 0.0447 * y ** 2 * x - 0.0140 * x ** 3
    return lat * 100 / 36, lon * 100 / 36


# market analysis (Wüest Partner asking rents, S12)
QUANTS = [("q10", 10), ("q30", 30), ("q50", 50), ("q70", 70), ("q90", 90)]


def position(value, q):
    """Percentile of a rent within the asking rent distribution (linear between the quantiles, 5 below q10, 95 above q90)."""
    if pd.isna(value) or any(pd.isna(q[k]) for k, _ in QUANTS):
        return np.nan
    xs = [q[k] for k, _ in QUANTS]
    if value < xs[0]:
        return 5.0
    if value > xs[-1]:
        return 95.0
    return float(np.interp(value, xs, [p for _, p in QUANTS]))


def market_position(units, asking, latest=None):
    """Per unit: asking rent quantiles per m² and month of its municipality, asking median for its room class, its percentile."""
    latest = latest or periods(asking)[0]
    a = asking[asking["period"] == latest]
    m2 = a[a["rooms"] == "per_m2"].set_index("bfs_nr")[[k for k, _ in QUANTS]] / 12
    by_rooms = a[a["rooms"] != "per_m2"].assign(rc=lambda d: d["rooms"].astype(int)).set_index(["bfs_nr", "rc"])["q50"]
    u = units.copy()
    let = u["occupancy_status"] != "vacant"
    u["rent_chf_m2_month"] = np.where(let, u["current_rent_chf_month"] / u["rentable_m2"], np.nan)
    for k, _ in QUANTS:
        u[f"ask_{k}_chf_m2_month"] = u["bfs_nr"].map(m2[k])
    u["ask_median_chf_month"] = [by_rooms.get((b, int(min(max(np.floor(r), 1), 6))), np.nan) for b, r in zip(u["bfs_nr"], u["rooms"])]
    u["market_percentile"] = [position(v, {k: row[f"ask_{k}_chf_m2_month"] for k, _ in QUANTS}) for v, (_, row) in zip(u["rent_chf_m2_month"], u.iterrows())]
    return u


def market_analysis(units, asking, latest=None, previous=None):
    """Per municipality: our rent level against the asking rent distribution and its change over one year.
    Only municipalities with at least one of our apartments appear (relevant municipalities, derived from the units)."""
    latest, previous = (latest, previous) if latest else periods(asking)
    a = asking[asking["rooms"] == "per_m2"]
    now = a[a["period"] == latest].set_index("bfs_nr")
    before = a[a["period"] == previous].set_index("bfs_nr")["q50"]
    let = units[units["occupancy_status"] != "vacant"]
    g = units.groupby(["bfs_nr", "municipality"], as_index=False).agg(apartments=("unit_id", "count"), rentable_m2=("rentable_m2", "sum"),
                                                                      l1_chf_month=("l1_chf_month", "sum"))
    r = let.groupby("bfs_nr").agg(let_m2=("rentable_m2", "sum"), rent=("current_rent_chf_month", "sum"))
    g = g.merge(r, on="bfs_nr", how="left")
    g["rent_chf_m2_month"] = g["rent"] / g["let_m2"]
    g["l1_chf_m2_month"] = g["l1_chf_month"] / g["rentable_m2"]
    for k, _ in QUANTS:
        g[f"ask_{k}_chf_m2_month"] = g["bfs_nr"].map(now[k]) / 12
    g["ask_change_1y"] = g["bfs_nr"].map(now["q50"]) / g["bfs_nr"].map(before) - 1
    g["covered"] = g["ask_q50_chf_m2_month"].notna()
    g["gap_to_ask_median"] = g["rent_chf_m2_month"] / g["ask_q50_chf_m2_month"] - 1
    g["upside_to_ask_median_chf_year"] = 12 * (g["ask_q50_chf_m2_month"] * g["let_m2"] - g["rent"])
    g["percentile"] = [position(v, {k: row[f"ask_{k}_chf_m2_month"] for k, _ in QUANTS}) for v, (_, row) in zip(g["rent_chf_m2_month"], g.iterrows())]
    g["period"] = latest
    return g.drop(columns=["rent", "l1_chf_month"]).sort_values("apartments", ascending=False).reset_index(drop=True)


def market_by_rooms(units, asking, latest=None, previous=None):
    """Per relevant municipality and room class: asking rent quantiles (now and one year ago) and our median rent."""
    latest, previous = (latest, previous) if latest else periods(asking)
    a = asking[asking["rooms"] != "per_m2"].assign(rooms_class=lambda d: d["rooms"].astype(int))
    now = a[a["period"] == latest][["bfs_nr", "municipality", "rooms_class", "q10", "q30", "q50", "q70", "q90"]]
    prev = a[a["period"] == previous][["bfs_nr", "rooms_class", "q50"]].rename(columns={"q50": "q50_previous"})
    t = now.merge(prev, on=["bfs_nr", "rooms_class"], how="left")
    u = units[units["occupancy_status"] != "vacant"].assign(rooms_class=lambda d: np.clip(np.floor(d["rooms"]), 1, 6).astype(int))
    ours = u.groupby(["bfs_nr", "rooms_class"]).agg(our_apartments=("unit_id", "count"), our_median_rent=("current_rent_chf_month", "median")).reset_index()
    t = t[t["bfs_nr"].isin(units["bfs_nr"])]                       # relevant municipalities only
    return t.merge(ours, on=["bfs_nr", "rooms_class"], how="left").reset_index(drop=True)


# portfolio KPIs (pipeline and cockpit filters)
def portfolio_kpis(units, opex_share):
    """Performance KPIs of any set of units. The pipeline uses it for the whole portfolio, the cockpit for a filtered
    selection (municipality, building, type, rating), so a number in the cockpit is always the same calculation."""
    u = units
    let = u["occupancy_status"] != "vacant"
    occ = u["occupancy_status"] == "occupied"
    rent_let = 12 * u.loc[let, "current_rent_chf_month"].sum()
    value = u["value_chf"].sum() if "value_chf" in u else np.nan
    m2_occ = u.loc[occ, "rentable_m2"].sum()
    return {
        "units": len(u), "buildings": u["building_id"].nunique(), "rentable_m2": u["rentable_m2"].sum(),
        "rent_roll_chf_year": rent_let,
        "avg_rent_chf_m2_month": u.loc[occ, "current_rent_chf_month"].sum() / m2_occ if m2_occ else np.nan,
        "market_rent_l1_chf_year": 12 * u["l1_chf_month"].sum(),
        "rent_gap_occupied_chf_year": 12 * (u.loc[occ, "l1_chf_month"] - u.loc[occ, "current_rent_chf_month"]).sum(),
        "units_vacant": int((u["occupancy_status"] == "vacant").sum()),
        "units_notice_given": int((u["occupancy_status"] == "notice_given").sum()),
        "occupancy": let.mean() if len(u) else np.nan,
        "portfolio_value_chf": value,
        "gross_yield": rent_let / value if value else np.nan,
        "net_yield": rent_let * (1 - opex_share) / value if value else np.nan,
    }


# condition checks (notification center)
def condition_checks_due(units, checks, today, window_days=30, interval_months=12):
    """Yearly condition check per apartment: due = last survey + 12 months.
    status 'due' within the next window_days, 'overdue' before today; done or snoozed checks of the same due date drop out."""
    u = units[["unit_id", "building_id", "postal_code", "municipality", "survey_date", "occupancy_status"]].copy()
    u["due_date"] = pd.to_datetime(u["survey_date"]) + pd.DateOffset(months=interval_months)
    today = pd.Timestamp(today).normalize()
    u["days_left"] = (u["due_date"] - today).dt.days
    u["status"] = np.where(u["days_left"] < 0, "overdue", np.where(u["days_left"] <= window_days, "due", "later"))
    u = u[u["status"] != "later"]
    if checks is not None and len(checks):
        c = checks.copy()
        c["due_date"] = pd.to_datetime(c["due_date"])
        c = c.sort_values("updated_at").drop_duplicates(["unit_id", "due_date"], keep="last")
        u = u.merge(c[["unit_id", "due_date", "check_status", "assigned_to", "snooze_until"]], on=["unit_id", "due_date"], how="left")
        snoozed = (u["check_status"] == "snoozed") & (pd.to_datetime(u["snooze_until"]) > today)
        u = u[(u["check_status"] != "done") & ~snoozed]
    else:
        u["check_status"], u["assigned_to"], u["snooze_until"] = np.nan, np.nan, np.nan
    return u.sort_values("due_date").reset_index(drop=True)
