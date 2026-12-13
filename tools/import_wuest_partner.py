"""Import a Wüest Partner Data Portal export (asking rents, municipalities) into data/market_data.xlsx, sheet asking_rents.

usage: python tools/import_wuest_partner.py data/raw/wuest_partner/<export>.xlsx
Rows with the same bfs_nr, period and rooms are updated, the others added. Goes through the write layer: check against the
data dictionary, archive the old file, write, recalculate; if the quality gate blocks, the old file comes back.
The same import is available in the cockpit: Data management, upload Market rents."""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import store  # noqa: E402

src = Path(sys.argv[1]) if len(sys.argv) > 1 else sorted((ROOT / "data" / "raw" / "wuest_partner").glob("*.xlsx"))[-1]
rows = store.wuest_partner_rows(pd.read_excel(src))
old = store.read_sheet("market_data", "asking_rents")
ctx = store.current_context()
merged = pd.concat([old[~old[["bfs_nr", "period", "rooms"]].astype(str).apply(tuple, axis=1)
                        .isin(set(map(tuple, rows[["bfs_nr", "period", "rooms"]].astype(str).values)))], rows], ignore_index=True)
ctx["market_data.asking_rents"] = merged
f = store.check_sheet("market_data", "asking_rents", merged, ctx)
if len(f) and (f["severity"] == "blocking").any():
    print(f.to_string()); raise SystemExit("the export does not match the data dictionary")
print(f"{src.name}: {len(rows)} rows, {rows['bfs_nr'].nunique()} municipalities, periods {', '.join(sorted(rows['period'].unique()))};",
      store.diff(old, merged, ["bfs_nr", "period", "rooms"]))
with store.transaction(["market_data"], f"import Wüest Partner {src.stem[-10:]}") as tx:
    store.write_sheet("market_data", "asking_rents", rows, mode="upsert")
print("recalculated" if tx["ok"] else f"blocked, old data restored: {tx.get('error') or tx['run'].get('error')}")
