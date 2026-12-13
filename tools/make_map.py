"""Write assets/zh_municipalities.geojson: municipalities and lakes of Kanton Zürich for the cockpit map.
Source: swiss-maps (npm, Interactive Things, data swisstopo, status 2025), TopoJSON in WGS84.
usage: python tools/make_map.py <path to swiss-maps/2025/ch-combined.json> <t_gemeinde_gruppe_zh.csv>"""
import json, sys
from pathlib import Path
import pandas as pd
from shapely.geometry import shape, mapping, box, MultiPolygon
from shapely.geometry.polygon import orient


def cw(s):
    """Outer rings clockwise, as the plotly geo map (d3) expects; otherwise the fill covers the whole globe."""
    return MultiPolygon([orient(p, -1.0) for p in s.geoms]) if s.geom_type == "MultiPolygon" else orient(s, -1.0)

topo = json.load(open(sys.argv[1]))
names = pd.read_csv(sys.argv[2]).set_index("bfs_nr")
sx, sy = topo["transform"]["scale"]; tx, ty = topo["transform"]["translate"]
arcs = []
for arc in topo["arcs"]:                                    # delta decoding and transform
    x = y = 0; pts = []
    for dx, dy in arc:
        x += dx; y += dy
        pts.append((round(x * sx + tx, 6), round(y * sy + ty, 6)))
    arcs.append(pts)

def ring(idx):
    out = []
    for i in idx:
        a = arcs[i] if i >= 0 else arcs[~i][::-1]
        out.extend(a if not out else a[1:])
    return out

def geom(g):
    if g["type"] == "Polygon":
        return {"type": "Polygon", "coordinates": [ring(r) for r in g["arcs"]]}
    if g["type"] == "MultiPolygon":
        return {"type": "MultiPolygon", "coordinates": [[ring(r) for r in p] for p in g["arcs"]]}

feats = []
for g in topo["objects"]["municipalities"]["geometries"]:
    if g.get("id") in names.index:
        s = shape(geom(g)).simplify(0.0004, preserve_topology=True)
        feats.append({"type": "Feature", "id": int(g["id"]), "geometry": mapping(cw(s)),
                      "properties": {"bfs_nr": int(g["id"]), "name": names.loc[g["id"], "gemeinde"], "layer": "municipality"}})
zh = box(8.35, 47.15, 8.99, 47.70)
for g in topo["objects"]["lakes"]["geometries"]:
    s = shape(geom(g))
    if s.intersects(zh) and s.area > 1e-5:
        feats.append({"type": "Feature", "id": 90000 + int(g["id"]), "geometry": mapping(cw(s.simplify(0.0004))),
                      "properties": {"bfs_nr": 90000 + int(g["id"]), "name": "lake", "layer": "lake"}})
out = Path(__file__).resolve().parents[1] / "assets" / "zh_municipalities.geojson"
out.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
print(out.name, sum(f["properties"]["layer"] == "municipality" for f in feats), "municipalities,",
      sum(f["properties"]["layer"] == "lake" for f in feats), "lakes,", round(out.stat().st_size / 1e3), "kB")
