"""End to end test of a whole new portfolio on a copy of the project (your data/ stays unchanged).

  1 a new portfolio of 6 buildings (taken from the current one), with the models of 2 buildings uploaded
    result: checked, old portfolio archived, models of the other 4 generated once, pipeline run, cockpit data for 6 buildings
  2 a broken portfolio (rent roll row missing) is refused by the check, nothing written
  3 the old portfolio comes back with Restore (workbooks and models)
usage: python tools/demo_new_portfolio.py"""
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
    r = subprocess.run([sys.executable, str(tmp / "tools" / "demo_new_portfolio.py"), "--inside"], cwd=tmp)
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
work = Path(tempfile.mkdtemp())

# 1 new portfolio: six buildings, two with their own model
keep = ["B02", "B05", "B09", "B13", "B18", "B22"]
port = {sh: store.read_sheet("portfolio", sh) for sh in store.SCHEMA["portfolio"]}
units = port["unit"][port["unit"]["building_id"].isin(keep)]
new_port = {"building": port["building"][port["building"]["building_id"].isin(keep)], "unit": units,
            "room": port["room"][port["room"]["unit_id"].isin(units["unit_id"])],
            "apartment_screening": port["apartment_screening"][port["apartment_screening"]["unit_id"].isin(units["unit_id"])]}
rr = store.read_sheet("tenants", "rent_roll")
new_ten = {"rent_roll": rr[rr["unit_id"].isin(units["unit_id"])]}
for name, book in (("portfolio.xlsx", new_port), ("tenants.xlsx", new_ten)):
    with pd.ExcelWriter(work / name) as xw:
        for sh, df in book.items():
            df.to_excel(xw, sheet_name=sh, index=False)
models = [shutil.copy2(store.IFC_DIR / f"{b}.ifc", work / f"architect_{b}.ifc") for b in keep[:2]]

findings, sm = store.check_portfolio(work / "portfolio.xlsx", work / "tenants.xlsx", models)
check("new portfolio passes the check", not (len(findings) and (findings["severity"] == "blocking").any()),
      f"{sm.get('buildings')} buildings, {sm.get('apartments')} apartments, models uploaded {len(sm.get('models', {}))}")
with store.transaction(["portfolio", "tenants", "organisation"], "demo: new portfolio", ifc=True) as tx:
    store.replace_portfolio(work / "portfolio.xlsx", work / "tenants.xlsx", sm["models"])
check("replaced and recalculated", tx["ok"], f"{tx['run'].get('seconds')} s")
check("models generated only for buildings without one", sorted(tx["run"].get("ifc_generated", [])) == sorted(keep[2:]),
      str(tx["run"].get("ifc_generated")))
check("one model per building, old ones gone", sorted(p.stem for p in store.IFC_DIR.glob("*.ifc")) == sorted(keep))
u = pd.read_excel(xlsx, sheet_name="units")
check("cockpit data is the new portfolio", sorted(u["building_id"].unique()) == sorted(keep) and len(u) == len(units),
      f"{before} to {len(u)} apartments")
check("3D geometry only for the new buildings", sorted(pd.read_excel(xlsx, sheet_name="geometry")["building_id"].unique()) == sorted(keep))

# 2 broken portfolio: refused before anything is written
with pd.ExcelWriter(work / "tenants_bad.xlsx") as xw:
    new_ten["rent_roll"].iloc[1:].to_excel(xw, sheet_name="rent_roll", index=False)
findings, _ = store.check_portfolio(work / "portfolio.xlsx", work / "tenants_bad.xlsx", [])
check("missing rent roll row refused", len(findings) and (findings["severity"] == "blocking").any(),
      "; ".join(findings["detail"].head(2)))

# 3 restore the old portfolio
folder = store.ARCHIVE / tx["archive"]
with store.transaction(list(store.SCHEMA), "demo: restore", ifc=True) as tx2:
    store.restore(folder)
u = pd.read_excel(xlsx, sheet_name="units")
check("old portfolio restored", tx2["ok"] and len(u) == before and len(list(store.IFC_DIR.glob("*.ifc"))) == 24, f"{len(u)} apartments")
check("restore generated no model", not tx2["run"].get("ifc_generated"))
print(f"\n{errors} errors")
raise SystemExit(1 if errors else 0)
