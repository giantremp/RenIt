"""End to end test of the data flow on a copy of the project (your data/ stays unchanged).

  1 add a building with four apartments in Kloten, a municipality without our apartments yet
    result: keys generated, rooms from templates, IFC written for the new building only, pipeline run, 264 apartments
  2 Kloten appears in the market analysis, with the Wüest Partner asking rents that are already in market_data.xlsx
  3 a change that the quality gate blocks (let apartment without rent): old files restored, still 264 apartments
  4 a new building that the gate blocks: rolled back, and its generated IFC is removed again
usage: python tools/demo_add_building.py"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if "--inside" not in sys.argv:
    tmp = Path(tempfile.mkdtemp()) / "copy"
    shutil.copytree(ROOT, tmp, ignore=shutil.ignore_patterns("_archive", "runs", "__pycache__", ".venv", "*.ipynb_checkpoints"))
    print("copy:", tmp)
    r = subprocess.run([sys.executable, str(tmp / "tools" / "demo_add_building.py"), "--inside"], cwd=tmp)
    shutil.rmtree(tmp.parent, ignore_errors=True)
    raise SystemExit(r.returncode)

import pandas as pd  # noqa: E402
sys.path.insert(0, str(ROOT))
import store  # noqa: E402

errors = 0


def check(name, ok, detail=""):
    global errors
    errors += 0 if ok else 1
    print(f"{'ok  ' if ok else 'fail'} {name} {detail}")


xlsx = ROOT / "output" / "data.xlsx"                      # what the cockpit reads
before = len(pd.read_excel(xlsx, sheet_name="units"))

# 1 new building in a new municipality
ctx = store.current_context()
mun = store.municipalities().set_index("municipality").loc["Kloten"]
e, n = store.wgs84_to_lv95(mun["lat"], mun["lon"])
bid = store.next_building_id(ctx["portfolio.building"])
building = {"new": True, "building_id": bid, "address": "Demo street 1", "postal_code": 8302, "municipality": "Kloten",
            "bfs_nr": int(mun["bfs_nr"]), "location_class": "agglomeration", "construction_year": 1998, "lv95_e": e, "lv95_n": n}
apts = pd.DataFrame([
    dict(storey="EG", rooms=3.5, rentable_m2=80, balcony=True, status="occupied", rent_chf_month=2150, lease_start="2021-04-01",
         kitchen=2, bathroom=2, flooring=3, walls_ceilings=3, appliances=2, wardrobes=False),
    dict(storey="EG", rooms=2.5, rentable_m2=58, balcony=False, status="vacant", rent_chf_month=None, lease_start=None,
         kitchen=2, bathroom=3, flooring=3, walls_ceilings=3, appliances=2, wardrobes=False),
    dict(storey="OG01", rooms=4.5, rentable_m2=104, balcony=True, status="notice_given", rent_chf_month=2480, lease_start="2016-10-01",
         move_out="2027-03-31", kitchen=1, bathroom=2, flooring=3, walls_ceilings=2, appliances=2, wardrobes=False),
    dict(storey="OG01", rooms=3.5, rentable_m2=76, balcony=True, status="occupied", rent_chf_month=2010, lease_start="2023-01-01",
         kitchen=4, bathroom=4, flooring=4, walls_ceilings=4, appliances=4, wardrobes=True)])
check("mask rules pass", not store.validate_new_apartments(apts))
rows = store.build_new_property(building, apts, "2026-12-11", ctx)
check("new rows pass the data dictionary", len(store.check_new_rows(rows)) == 0)
models_before = {p.name: p.stat().st_mtime_ns for p in store.IFC_DIR.glob("*.ifc")}
tx = store.save_new_property(rows, f"demo: add {bid} in Kloten")
check("saved and recalculated", tx["ok"], f"{tx['run'].get('seconds')} s")
check("IFC written for the new building only", tx["run"].get("ifc_generated") == [bid], str(tx["run"].get("ifc_generated")))
check("existing models untouched", all(store.IFC_DIR.joinpath(n).stat().st_mtime_ns == t for n, t in models_before.items()))
u = pd.read_excel(xlsx, sheet_name="units")
m = pd.read_excel(xlsx, sheet_name="market_analysis")
check("apartments in the cockpit data", len(u) == before + 4, f"{before} to {len(u)}")
check("Kloten in the market analysis", "Kloten" in set(m["municipality"]))
check("3D geometry of the new building", bid in set(pd.read_excel(xlsx, sheet_name="geometry")["building_id"]))
new = u[u["building_id"] == bid]
check("new apartments rated and evaluated", new["rating"].notna().all() and new["l1_chf_month"].notna().all(),
      ", ".join(f"{r.unit_id} {r.rating} {r.recommended_option}" for r in new.itertuples()))

# 2 the market analysis covers Kloten with the asking rents of the Wüest Partner export
check("Kloten covered by asking rents", bool(m.set_index("municipality").loc["Kloten", "covered"]),
      f"gap {m.set_index('municipality').loc['Kloten', 'gap_to_ask_median']:+.0%} to the median asking rent")

# 3 blocked change, rollback
bad = store.read_sheet("tenants", "rent_roll")
i = bad.index[bad["unit_id"] == f"{bid}.W01"][0]
bad.loc[i, "current_rent_chf_month"] = None          # let apartment without rent: rule B4 blocks
with store.transaction(["tenants"], "demo: blocked change") as tx:
    store.write_sheet("tenants", "rent_roll", bad, mode="replace")
after = store.read_sheet("tenants", "rent_roll")
check("blocked by the quality gate", not tx["ok"], "; ".join(b["check"] for b in tx["run"].get("blocking_findings", [])[:2]))
check("old data restored", after.set_index("unit_id").loc[f"{bid}.W01", "current_rent_chf_month"] == 2150)
check("cockpit data unchanged", len(pd.read_excel(xlsx, sheet_name="units")) == before + 4)

# 4 new building blocked by the gate: rolled back, its model removed
ctx = store.current_context()
bid2 = store.next_building_id(ctx["portfolio.building"])
rows = store.build_new_property({**building, "building_id": bid2, "address": "Demo street 2"}, apts.iloc[:1], "2026-12-11", ctx)
rows["tenants.rent_roll"]["current_rent_chf_month"] = float("nan")   # let apartment without rent: B4 blocks
tx = store.save_new_property(rows, f"demo: blocked building {bid2}")
check("blocked building rolled back", not tx["ok"] and bid2 not in set(store.read_sheet("portfolio", "building")["building_id"]))
check("its generated IFC removed", not (store.IFC_DIR / f"{bid2}.ifc").exists())
print(f"\n{errors} errors")
raise SystemExit(1 if errors else 0)
