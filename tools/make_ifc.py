"""Source data (course step 2): write the IFC model of the FLFG portfolio from the room list.

Like the course example (a script writes the IFC), the model is generated, not drawn. The portfolio is fictional, so is the
geometry, but it is consistent with the room list:
  - one IfcBuilding per building (Pset_FLFG), one IfcBuildingStorey per storey (UG01 cellars, EG, OG01 ...), storey height 2.9 m
  - per storey two rows of apartments, south and north of a central corridor with the staircase (IfcBuildingElementProxy "Core")
  - every apartment is a rectangle of 8 m depth: facade band with living room and bedrooms, corridor band with kitchen, bathrooms,
    entry and storage; balcony in front of the facade, cellar in UG01
  - every room is an IfcSpace, an extruded rectangle whose area equals NetFloorArea of the room list
Every IfcSpace carries
  Name = room key Building.Storey.Unit.Room (B01.OG01.W03.02), LongName = room name in German
  Pset beyondBIM: Nutzung, SIA416, Typ (apartment type), Vermietbar; BaseQuantities: NetFloorArea
  GlobalId derived from the room key (same key, same GlobalId in every run)

The IFC is the source of the pipeline: one file per building in data/ifc/<building_id>.ifc. A file is written once, when a
building enters the portfolio (bought, or a new portfolio without models); existing files are never rewritten. In practice the
architect's model replaces the generated one (Data management, upload).

usage: python tools/make_ifc.py            writes the IFC of every building in data/portfolio.xlsx that has none yet
       python tools/make_ifc.py B25        only this building (if it has no IFC yet)
       python tools/make_ifc.py --all      rewrites every building (only to rebuild the demo data)
"""
import argparse
import sys
import uuid
from pathlib import Path

import pandas as pd
import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.unit
import ifcopenshell.guid

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "portfolio.xlsx"
IFC_DIR = ROOT / "data" / "ifc"

NUTZUNG = {"living": "Wohnen", "bedroom": "Zimmer", "kitchen": "Küche", "bathroom": "Bad", "wc_shower": "Dusche/WC",
           "entry": "Entrée", "storage": "Reduit", "balcony": "Balkon", "cellar": "Keller"}
STOREY_H, SPACE_H = 2.9, 2.5          # storey height and clear room height in metres
APT_D, CORRIDOR = 8.0, 1.8            # apartment depth and corridor width
BALCONY_D, CELLAR_D = 1.6, 2.5
FACADE = ["living", "bedroom"]        # rooms on the facade side, the rest on the corridor side


def guid(key):
    return ifcopenshell.guid.compress(uuid.uuid5(uuid.NAMESPACE_URL, f"flfg:{key}").hex)


def storey_level(code):
    return -1 if code == "UG01" else 0 if code == "EG" else int(code[2:])


def layout_apartment(rooms, x0, side):
    """Rooms of one apartment as rectangles (x, y, w, d) in building coordinates.
    side +1: south row (facade at y = 0), -1: north row (facade at y = 2 * APT_D + CORRIDOR). Areas stay exact."""
    inside = rooms[~rooms["use"].isin(["balcony", "cellar"])]
    total = inside["net_area_m2"].sum()
    width = total / APT_D
    front = inside[inside["use"].isin(FACADE)]
    back = inside[~inside["use"].isin(FACADE)]
    d_front = APT_D * front["net_area_m2"].sum() / total
    d_back = APT_D - d_front
    out = {}
    for band, depth, y_off in ((front, d_front, 0.0), (back, d_back, d_front)):
        x = x0
        for r in band.itertuples(index=False):
            w = r.net_area_m2 / depth
            y = y_off if side > 0 else 2 * APT_D + CORRIDOR - y_off - depth
            out[r.room_key] = (x, y, w, depth)
            x += w
    bal = rooms[rooms["use"] == "balcony"]
    for r in bal.itertuples(index=False):        # in front of the living room, never wider than the apartment
        w = min(r.net_area_m2 / BALCONY_D, width - 0.6)
        d = r.net_area_m2 / w
        y = -d if side > 0 else 2 * APT_D + CORRIDOR
        out[r.room_key] = (x0 + 0.3, y, w, d)
    return out, width


def _model(project_name):
    f = ifcopenshell.api.project.create_file(version="IFC4")
    project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name=project_name)
    project.GlobalId = guid(f"project.{project_name}")
    length = ifcopenshell.api.unit.add_si_unit(f, unit_type="LENGTHUNIT")        # metre (course lesson: not millimetre)
    area = ifcopenshell.api.unit.add_si_unit(f, unit_type="AREAUNIT")
    volume = ifcopenshell.api.unit.add_si_unit(f, unit_type="VOLUMEUNIT")
    ifcopenshell.api.unit.assign_unit(f, units=[length, area, volume])
    model_ctx = ifcopenshell.api.context.add_context(f, context_type="Model")
    body = ifcopenshell.api.context.add_context(f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW",
                                                parent=model_ctx)
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="Kanton Zürich")
    site.GlobalId = guid(f"site.{project_name}")
    ifcopenshell.api.aggregate.assign_object(f, relating_object=project, products=[site])
    site.ObjectPlacement = f.createIfcLocalPlacement(None, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))))
    return f, site, body


def write_building(b, apts, rb, path):
    """One building (row of the sheet building), its apartments and rooms to IFC file at path. Returns the number of spaces."""
    f, site, body = _model(f"FLFG Immobilien AG {b.building_id}")
    zdir = f.createIfcDirection((0.0, 0.0, 1.0))
    origin3 = f.createIfcCartesianPoint((0.0, 0.0, 0.0))

    def placement(parent, x, y, z):
        return f.createIfcLocalPlacement(parent, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((float(x), float(y), float(z)))))

    def box(w, d, h):
        prof = f.createIfcRectangleProfileDef("AREA", None, f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((w / 2, d / 2))),
                                              float(w), float(d))
        solid = f.createIfcExtrudedAreaSolid(prof, f.createIfcAxis2Placement3D(origin3), zdir, float(h))
        rep = f.createIfcShapeRepresentation(body, "Body", "SweptSolid", [solid])
        return f.createIfcProductDefinitionShape(None, None, [rep])

    ifc_b = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuilding", name=b.building_id)
    ifc_b.GlobalId = guid(b.building_id)
    ifc_b.ObjectPlacement = placement(site.ObjectPlacement, 0, 0, 0)
    ifcopenshell.api.aggregate.assign_object(f, relating_object=site, products=[ifc_b])
    props = {"PostalCode": str(b.postal_code), "Municipality": b.municipality, "LocationClass": b.location_class,
             "ConstructionYear": int(b.construction_year)}
    if isinstance(getattr(b, "address", None), str):
        props["Address"] = b.address
    ps = ifcopenshell.api.pset.add_pset(f, product=ifc_b, name="Pset_FLFG")
    ifcopenshell.api.pset.edit_pset(f, pset=ps, properties=props)

    # place the apartments of each storey: next apartment into the shorter row (south / north)
    rects, length_b = {}, 0.0
    for s_code, ua in apts.sort_values("unit_id").groupby("storey", sort=False):
        pos = {1: 0.0, -1: 0.0}
        for uid in ua["unit_id"]:
            side = 1 if pos[1] <= pos[-1] else -1
            r, w = layout_apartment(rb[(rb.unit_id == uid) & (rb.storey == s_code)], pos[side], side)
            rects.update(r)
            pos[side] += w
        length_b = max(length_b, pos[1], pos[-1])
    cel = rb[rb.storey == "UG01"].sort_values("room_key")       # cellars in two rows under the building
    x = {1: 0.0, -1: 0.0}
    for r in cel.itertuples(index=False):
        side = 1 if x[1] <= x[-1] else -1
        w = r.net_area_m2 / CELLAR_D
        y = APT_D - CELLAR_D if side > 0 else APT_D + CORRIDOR
        rects[r.room_key] = (x[side], y, w, CELLAR_D)
        x[side] += w

    n_spaces = 0
    for s_code in sorted(rb.storey.unique(), key=storey_level):
        lvl = storey_level(s_code)
        st = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name=s_code)
        st.GlobalId = guid(f"{b.building_id}.{s_code}")
        st.Elevation = lvl * STOREY_H
        st.ObjectPlacement = placement(ifc_b.ObjectPlacement, 0, 0, lvl * STOREY_H)
        ifcopenshell.api.aggregate.assign_object(f, relating_object=ifc_b, products=[st])
        spaces = []
        for r in rb[rb.storey == s_code].sort_values("room_key").itertuples(index=False):
            x0, y0, w, d = rects[r.room_key]
            sp = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSpace", name=r.room_key)
            sp.GlobalId = guid(r.room_key)
            sp.LongName = NUTZUNG[r.use]
            sp.ObjectPlacement = placement(st.ObjectPlacement, x0, y0, 0)
            sp.Representation = box(w, d, 1.1 if r.use == "balcony" else SPACE_H)
            p1 = ifcopenshell.api.pset.add_pset(f, product=sp, name="beyondBIM")
            ifcopenshell.api.pset.edit_pset(f, pset=p1, properties={
                "Nutzung": NUTZUNG[r.use], "SIA416": r.sia416, "Typ": f"{r.rooms:.1f}", "Vermietbar": bool(r.rentable)})
            q = ifcopenshell.api.pset.add_qto(f, product=sp, name="BaseQuantities")
            ifcopenshell.api.pset.edit_qto(f, qto=q, properties={"NetFloorArea": float(r.net_area_m2)})
            spaces.append(sp)
        core = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingElementProxy", name="Core")   # corridor and stairs
        core.GlobalId = guid(f"{b.building_id}.{s_code}.core")
        core.ObjectType = "Corridor and staircase"
        core.ObjectPlacement = placement(st.ObjectPlacement, 0, APT_D, 0)
        core.Representation = box(max(length_b, 4.0), CORRIDOR, SPACE_H)
        ifcopenshell.api.aggregate.assign_object(f, relating_object=st, products=spaces + [core])
        n_spaces += len(spaces)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".ifc.part")
    f.write(str(tmp))
    tmp.replace(path)                                   # never a half written model
    return n_spaces


def missing(src=SRC, ifc_dir=IFC_DIR):
    """Buildings of the portfolio without an IFC file."""
    ids = pd.read_excel(src, sheet_name="building", usecols=["building_id"])["building_id"]
    return [b for b in ids if not (Path(ifc_dir) / f"{b}.ifc").exists()]


def make(building_ids=None, rewrite=False, src=SRC, ifc_dir=IFC_DIR):
    """Write the IFC of the given buildings (default: all of the portfolio). Existing files stay unless rewrite=True.
    Returns {building_id: number of spaces} of the files written."""
    building = pd.read_excel(src, sheet_name="building", dtype={"postal_code": str})
    ids = list(building["building_id"]) if building_ids is None else list(building_ids)
    todo = [b for b in ids if rewrite or not (Path(ifc_dir) / f"{b}.ifc").exists()]
    if not todo:
        return {}
    unit = pd.read_excel(src, sheet_name="unit")
    room = pd.read_excel(src, sheet_name="room").merge(unit[["unit_id", "building_id", "rooms"]], on="unit_id", how="left",
                                                       validate="many_to_one")
    room["storey"] = room["room_key"].str.split(".").str[1]
    out = {}
    for b in building[building["building_id"].isin(todo)].itertuples(index=False):
        out[b.building_id] = write_building(b, unit[unit.building_id == b.building_id], room[room.building_id == b.building_id],
                                            Path(ifc_dir) / f"{b.building_id}.ifc")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("buildings", nargs="*")
    ap.add_argument("--all", action="store_true", help="rewrite every building (demo data only)")
    a = ap.parse_args()
    done = make(a.buildings or None, rewrite=a.all)
    print(f"IFC written for {len(done)} buildings ({sum(done.values())} spaces): {', '.join(done) or 'none, all buildings have one'}")


if __name__ == "__main__":
    main()
