"""IFC to light geometry for the 3D view of the cockpit (run by notebook 01_extraction).

Per building one JSON file in output/01_extracted/geometry/<building_id>.json with one box per IfcSpace (and the corridor cores):
  key, unit, use, storey, x, y, z, dx, dy, dz (metres, building coordinates) and the net area.
The cockpit draws these boxes and never parses the IFC itself (fast page loads).
Spaces are read from the IFC: placement chain + extruded rectangle profile. Other shapes fall back to the bounding box
of the triangulated geometry (ifcopenshell.geom), so an IFC from another authoring tool works too.
"""
import json
from pathlib import Path

import ifcopenshell
import ifcopenshell.util.element as ue

USE = {"Wohnen": "living", "Zimmer": "bedroom", "Küche": "kitchen", "Bad": "bathroom", "Dusche/WC": "wc_shower",
       "Entrée": "entry", "Reduit": "storage", "Balkon": "balcony", "Keller": "cellar"}


def _location(placement):
    """Sum of the translations of a local placement chain (the generated model has no rotations)."""
    x = y = z = 0.0
    p = placement
    while p is not None:
        loc = p.RelativePlacement.Location.Coordinates
        x, y, z = x + loc[0], y + loc[1], z + (loc[2] if len(loc) > 2 else 0.0)
        p = p.PlacementRelTo
    return x, y, z


def _box(product):
    """(x, y, z, dx, dy, dz) of an extruded rectangle in absolute coordinates, or None."""
    if not product.Representation:
        return None
    for rep in product.Representation.Representations:
        for item in rep.Items:
            if item.is_a("IfcExtrudedAreaSolid") and item.SweptArea.is_a("IfcRectangleProfileDef"):
                prof = item.SweptArea
                cx, cy = prof.Position.Location.Coordinates[:2] if prof.Position else (0.0, 0.0)
                px, py, pz = _location(product.ObjectPlacement)
                return (px + cx - prof.XDim / 2, py + cy - prof.YDim / 2, pz, prof.XDim, prof.YDim, item.Depth)
    return None


def _bbox(product, settings):
    import numpy as np
    from ifcopenshell import geom
    shape = geom.create_shape(settings, product)
    v = np.array(shape.geometry.verts).reshape(-1, 3)
    lo, hi = v.min(axis=0), v.max(axis=0)
    return (*lo.tolist(), *(hi - lo).tolist())


def export_folder(ifc_dir, out_dir, building_ids):
    """One geometry file per building of the portfolio. A building whose IFC did not change since the last export is skipped."""
    import hashlib
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamps_file = out_dir / "_sources.json"
    stamps = json.loads(stamps_file.read_text()) if stamps_file.exists() else {}
    done = []
    for b in building_ids:
        path = Path(ifc_dir) / f"{b}.ifc"
        h = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        if stamps.get(b) == h and (out_dir / f"{b}.json").exists():
            continue
        export_geometry(path, out_dir, prune=False)
        stamps[b] = h
        done.append(b)
    for old in out_dir.glob("*.json"):                  # buildings no longer in the portfolio
        if old.stem not in building_ids and old.name != "_sources.json":
            old.unlink()
            stamps.pop(old.stem, None)
    stamps_file.write_text(json.dumps(stamps, indent=1))
    return done


def export_geometry(ifc_path, out_dir, prune=True):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    model = ifcopenshell.open(str(ifc_path))
    settings = None
    written = []
    for b in model.by_type("IfcBuilding"):
        bx, by, bz = _location(b.ObjectPlacement) if b.ObjectPlacement else (0.0, 0.0, 0.0)
        spaces, cores = [], []
        for el in ue.get_decomposition(b):
            if not (el.is_a("IfcSpace") or (el.is_a("IfcBuildingElementProxy") and el.Name == "Core")):
                continue
            g = _box(el)
            if g is None:
                if settings is None:
                    from ifcopenshell import geom
                    settings = geom.settings()
                    settings.set("use-world-coords", True)
                try:
                    g = _bbox(el, settings)
                except Exception:  # noqa: BLE001  no geometry: skip
                    continue
            x, y, z, dx, dy, dz = g
            rec = {"x": round(x - bx, 3), "y": round(y - by, 3), "z": round(z - bz, 3), "dx": round(dx, 3), "dy": round(dy, 3),
                   "dz": round(dz, 3)}
            container = ue.get_container(el) or ue.get_aggregate(el)
            storey = container.Name if container is not None and container.is_a("IfcBuildingStorey") else ""
            if el.is_a("IfcSpace"):
                parts = el.Name.split(".")
                ps = ue.get_psets(el)
                rec.update({"key": el.Name, "unit": f"{parts[0]}.{parts[2]}" if len(parts) == 4 else "", "storey": storey,
                            "use": USE.get(ps.get("beyondBIM", {}).get("Nutzung"), "other"),
                            "area": round(ps.get("BaseQuantities", {}).get("NetFloorArea") or dx * dy, 2)})
                spaces.append(rec)
            else:
                rec["storey"] = storey
                cores.append(rec)
        data = {"building_id": b.Name, "spaces": spaces, "cores": cores}
        (out_dir / f"{b.Name}.json").write_text(json.dumps(data, separators=(",", ":")))
        written.append(b.Name)
    if prune:
        for old in out_dir.glob("*.json"):              # buildings no longer in the model
            if old.stem not in written and old.name != "_sources.json":
                old.unlink()
    return written


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    import pandas as pd
    ids = pd.read_excel(root / "data" / "portfolio.xlsx", sheet_name="building")["building_id"].tolist()
    print(export_folder(root / "data" / "ifc", root / "output" / "01_extracted" / "geometry", ids))
