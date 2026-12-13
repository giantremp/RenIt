"""Runs the notebooks 01 to 04 in order and logs the run.  Usage: python run_pipeline.py [--preview] [--notebooks] [--trigger "text"]

  Source is the model: one IFC per building in data/ifc/. Only a building without a model (just bought, or a new portfolio
  without models) gets one generated from its room list; existing models are never rewritten. Unchanged models are not parsed
  again (cache in output/01_extracted/ifc_cache) and their 3D geometry is not exported again.
  --preview    also run 05_cockpit_preview (matplotlib sketch, not needed by the cockpit)
  --notebooks  execute all notebooks with nbconvert, so their outputs are saved (slower); default: the same cells in one process
  --trigger    why the run happened (shown in the run history of the cockpit)

Zones:  data/ (only people edit here), then output/01_extracted (01), output/02_processed (02), output/03_curated (03)
        and output/data.xlsx (04, only if the quality gate passes). The cockpit reads data.xlsx and nothing else.
Run log: output/runs/<run_id>/run_info.json, dq_findings.csv, kpis.csv, output/kpis_history.csv (one block per successful run)
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA, OUT = ROOT / "data", ROOT / "output"
IFC_DIR = DATA / "ifc"
NOTEBOOKS = ["01_extraction", "02_processing", "03_curated", "04_quality_gate"]
PREVIEW = "05_cockpit_preview"
KEEP_RUNS = 60


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12] if Path(path).exists() else None


def run_cells(nb):
    """Execute the code cells of a notebook in one namespace, from the notebooks folder (same as Run All)."""
    cells = json.loads((ROOT / "notebooks" / f"{nb}.ipynb").read_text())["cells"]
    code = ["".join(c["source"]) for c in cells if c["cell_type"] == "code"]
    cwd = os.getcwd()
    os.chdir(ROOT / "notebooks")
    try:
        ns = {"__name__": f"nb_{nb}"}
        for i, src in enumerate(code):
            exec(compile(src, f"{nb}.ipynb cell {i + 1}", "exec"), ns)
    finally:
        os.chdir(cwd)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--notebooks", action="store_true")
    ap.add_argument("--trigger", default="manual")
    a = ap.parse_args()

    t0 = time.time()
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = OUT / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    info = {"run_id": run_id, "started": datetime.now().isoformat(timespec="seconds"), "trigger": a.trigger, "status": "running",
            "inputs": {p.name: sha(p) for p in sorted(DATA.glob("*.xlsx"))}, "steps": {}}
    os.environ.setdefault("MPLBACKEND", "Agg")
    sys.path.insert(0, str(ROOT))
    try:
        # model: only buildings without an IFC get one (new building); existing models are never rewritten
        sys.path.insert(0, str(ROOT / "tools"))
        import make_ifc
        new = make_ifc.missing(DATA / "portfolio.xlsx", IFC_DIR)
        if new:
            t = time.time()
            make_ifc.make(new)
            info["steps"]["make_ifc"] = round(time.time() - t, 1)
        info["ifc_generated"] = new
        info["ifc_files"] = len(list(IFC_DIR.glob("*.ifc")))

        for nb in NOTEBOOKS + ([PREVIEW] if a.preview or a.notebooks else []):
            t = time.time()
            print("running", nb, flush=True)
            if a.notebooks:
                subprocess.run([sys.executable, "-m", "jupyter", "nbconvert", "--to", "notebook", "--execute", "--inplace",
                                str(ROOT / "notebooks" / f"{nb}.ipynb")], check=True, cwd=ROOT / "notebooks")
            else:
                run_cells(nb)
            info["steps"][nb] = round(time.time() - t, 1)

        info["status"] = "passed"
    except Exception as e:  # noqa: BLE001
        info["status"] = "failed"
        info["error"] = f"{type(e).__name__}: {e}"
        info["traceback"] = traceback.format_exc()[-3000:]

    # gate result, row counts, KPIs
    dq = OUT / "dq_findings.csv"
    if dq.exists() and dq.stat().st_mtime >= t0:
        f = pd.read_csv(dq)
        info["gate"] = {"blocking": int((f["severity"] == "blocking").sum()), "review": int((f["severity"] == "review").sum()),
                        "by_check": f["check"].str.split(" ").str[0].value_counts().to_dict()}
        info["blocking_findings"] = f[f["severity"] == "blocking"].head(30).fillna("").to_dict("records")
        shutil.copy2(dq, run_dir / "dq_findings.csv")
    cur = OUT / "03_curated"
    if info["status"] == "passed":
        info["rows"] = {n: len(pd.read_pickle(cur / f"{n}.pkl")) for n in ("buildings", "units", "rooms", "option_eval")}
        k = pd.read_pickle(cur / "kpis.pkl")[["kpi", "value", "unit"]]
        k.to_csv(run_dir / "kpis.csv", index=False)
        hist = k.assign(run_id=run_id, time=info["started"])[["run_id", "time", "kpi", "value", "unit"]]
        path = OUT / "kpis_history.csv"
        hist.to_csv(path, mode="a", header=not path.exists(), index=False)
    info["seconds"] = round(time.time() - t0, 1)
    (run_dir / "run_info.json").write_text(json.dumps(info, indent=2, default=str))

    for old in sorted((OUT / "runs").glob("*"))[:-KEEP_RUNS]:   # keep the last runs
        shutil.rmtree(old, ignore_errors=True)
    if info["status"] != "passed":
        print(f"run {run_id} FAILED after {info['seconds']} s: {info.get('error')}")
        for b in info.get("blocking_findings", [])[:10]:
            print("  blocking:", b.get("check"), b.get("unit_id", ""), b.get("room_key", ""))
        sys.exit(1)
    print(f"run {run_id} passed in {info['seconds']} s, blocking {info['gate']['blocking']}, review {info['gate']['review']}"
          ", start the cockpit with: streamlit run app.py")


if __name__ == "__main__":
    main()
