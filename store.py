"""FLFG RenIt: write layer and data dictionary.

Every change made in the cockpit goes through this module (course rule: people edit only data/, the pipeline creates output/):
  1 check   the new rows or the new file against the data dictionary (columns, types, keys, value lists, links)
  2 archive the files that change to data/_archive/<timestamp>_<reason>/
  3 write   to data/ (append, upsert or replace)
  4 run     the pipeline; if the quality gate blocks, restore the archived files and run again

The data dictionary (SCHEMA) is the single definition of every input sheet. The pipeline exports it as sheet data_dictionary.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
IFC_DIR = DATA / "ifc"                  # the model: one IFC per building (source of the pipeline)
OUTPUT = ROOT / "output"
ARCHIVE = DATA / "_archive"
RUNS = OUTPUT / "runs"

USES = ["living", "bedroom", "kitchen", "bathroom", "wc_shower", "entry", "storage", "balcony", "cellar"]
CATEGORIES = ["kitchen", "bathroom", "flooring", "walls_ceilings", "appliances", "built_in_wardrobes"]
STATUSES = ["occupied", "notice_given", "vacant"]
ROOM_TYPES = [1.5, 2.5, 3.5, 4.5, 5.5]
STOREY_RE = r"^(EG|OG\d{2}|UG01)$"

# data dictionary
# column: (type, required, description, allowed values or pattern)
# types: text, int, float, bool, date
C = lambda t, req, desc, allowed=None: {"type": t, "required": req, "description": desc, "allowed": allowed}  # noqa: E731

SCHEMA = {
    "portfolio": {
        "building": {"key": ["building_id"], "owner": "Portfolio management", "columns": {
            "building_id": C("text", True, "building key, B + two digits", r"^B\d{2}$"),
            "address": C("text", False, "street and number (fictional portfolio)"),
            "postal_code": C("int", True, "Swiss postal code, Kanton Zürich", (8000, 8999)),
            "municipality": C("text", True, "municipality name as in the map (BFS)"),
            "bfs_nr": C("int", True, "BFS number of the municipality, links to the map and to asking rents"),
            "location_class": C("text", True, "market rent class: zurich_k01 to k12, city_of_winterthur, agglomeration, lake, rural", "market_rent"),
            "construction_year": C("int", True, "year of construction", (1800, 2100)),
            "lv95_e": C("int", True, "LV95 east coordinate", (2480000, 2840000)),
            "lv95_n": C("int", True, "LV95 north coordinate", (1070000, 1300000))}},
        "unit": {"key": ["unit_id"], "owner": "Portfolio management", "columns": {
            "unit_id": C("text", True, "apartment key = building + unit, e.g. B01.W03", r"^B\d{2}\.W\d{2}$"),
            "building_id": C("text", True, "building of the apartment", "fk:portfolio.building.building_id"),
            "storey": C("text", True, "main storey: EG, OG01, OG02 ...", STOREY_RE),
            "rooms": C("float", True, "apartment type in rooms", ROOM_TYPES),
            "rentable_m2": C("float", True, "rentable area = sum of the rentable rooms", (15, 400))}},
        "room": {"key": ["room_key"], "owner": "Portfolio management", "columns": {
            "room_key": C("text", True, "Building.Storey.Unit.Room, e.g. B01.OG01.W03.02", r"^B\d{2}\.(EG|OG\d{2}|UG01)\.W\d{2}\.\d{2}$"),
            "unit_id": C("text", True, "apartment of the room", "fk:portfolio.unit.unit_id"),
            "use": C("text", True, "room use", USES),
            "sia416": C("text", True, "SIA 416 class", ["HNF", "NNF", "VF", "AF"]),
            "rentable": C("bool", True, "counts for the rentable area"),
            "net_area_m2": C("float", True, "net floor area", (0.5, 200))}},
        "apartment_screening": {"key": ["screening_id"], "owner": "Technical FM", "columns": {
            "screening_id": C("text", True, "survey row, S + five digits", r"^S\d{5}$"),
            "unit_id": C("text", True, "apartment", "fk:portfolio.unit.unit_id"),
            "room_key": C("text", False, "room for kitchen and bathroom, empty for the other parts"),
            "category": C("text", True, "part of the apartment", CATEGORIES),
            "condition_score": C("float", False, "1 poor to 5 new (empty for wardrobes)", (1, 5)),
            "standard_score": C("float", False, "1 basic to 5 high", (1, 5)),
            "last_renovation_year": C("float", False, "year of the last renovation of the part"),
            "equipment_present": C("text", False, "yes or no", ["yes", "no"]),
            "survey_date": C("date", True, "date of the survey; a new survey adds rows, the latest counts")}},
    },
    "tenants": {
        "rent_roll": {"key": ["unit_id"], "owner": "Commercial FM", "columns": {
            "unit_id": C("text", True, "apartment", "fk:portfolio.unit.unit_id"),
            "tenant_id": C("text", False, "tenant, T + four digits, empty if vacant"),
            "occupancy_status": C("text", True, "occupied, notice_given or vacant", STATUSES),
            "lease_start": C("date", False, "start of the lease"),
            "current_rent_chf_month": C("float", False, "net rent per month, empty if vacant", (0, 20000)),
            "previous_rent_chf_month": C("float", False, "rent of the previous tenant", (0, 20000)),
            "notice_date": C("date", False, "date of the notice"),
            "move_out": C("date", False, "move out date")}},
    },
    "market_data": {
        "market_rent": {"key": ["location_class", "rooms_class", "construction_period", "segment", "source_id"], "owner": "Portfolio management", "columns": {
            "location_class": C("text", True, "market rent class"), "rooms_class": C("int", True, "rooms class"),
            "construction_period": C("text", True, "pre_1945, 1945_2000, post_2000 or all"), "segment": C("text", True, "all_leases or new_letting_lt2y"),
            "rent_chf_m2_month": C("float", True, "rent per m² and month", (5, 80)), "statistic": C("text", False, "median or mean"),
            "n_obs": C("float", False, "observations"), "reference_period": C("text", False, "period of the statistic"),
            "source_id": C("text", True, "source, see sheet sources")}},
        "comparables": {"key": ["comp_id"], "owner": "Portfolio management", "columns": {
            "comp_id": C("text", True, "listing"), "source_id": C("text", True, "source"), "observed_on": C("date", True, "collection date"),
            "postal_code": C("int", True, "postal code"), "municipality": C("text", True, "municipality"), "rooms": C("float", True, "rooms"),
            "area_m2": C("float", True, "living area"), "bathrooms": C("float", False, "bathrooms"),
            "rent_chf_month": C("float", True, "asking rent per month"), "construction_year": C("int", True, "year built"),
            "renovation_year": C("float", False, "year renovated")}},
        "asking_rents": {"key": ["bfs_nr", "period", "rooms"], "owner": "Portfolio management", "columns": {
            "source_id": C("text", True, "S12 Wüest Partner"), "municipality": C("text", True, "municipality"),
            "bfs_nr": C("int", True, "BFS number, links to our buildings"), "period": C("text", True, "quarter, e.g. 2026-Q3", r"^\d{4}-Q[1-4]$"),
            "rooms": C("text", True, "1 to 6 or per_m2", ["1", "2", "3", "4", "5", "6", "per_m2"]),
            "unit": C("text", True, "chf_month for rooms 1 to 6, chf_m2_year for per_m2", ["chf_month", "chf_m2_year"]),
            "q10": C("float", True, "10 % quantile"), "q30": C("float", True, "30 % quantile"), "q50": C("float", True, "median"),
            "q70": C("float", True, "70 % quantile"), "q90": C("float", True, "90 % quantile")}},
    },
    "renovation_parameters": {
        "renovation_library": {"key": ["measure_id"], "owner": "Technical FM", "columns": {
            "measure_id": C("text", True, "measure"), "category": C("text", True, "part", CATEGORIES), "cost_basis": C("text", True, "cost basis"),
            "cost_low_chf": C("float", True, "cost low"), "cost_mid_chf": C("float", True, "cost mid"), "cost_high_chf": C("float", True, "cost high"),
            "description": C("text", False, "what the measure includes"),
            "value_add_share": C("float", True, "value adding share", (0, 1)), "rooms_affected": C("text", True, "room uses, ; separated"),
            "uplift_max": C("float", True, "maximum rent uplift of the room value"), "useful_life_years": C("int", True, "useful life"),
            "works_weeks": C("float", True, "duration of works"), "tenant_feasible": C("bool", True, "possible with tenant inside"),
            "note": C("text", False, "note"), "source_ids": C("text", False, "sources, ; separated")}},
        "room_value_weight": {"key": ["use"], "owner": "Portfolio management", "columns": {
            "use": C("text", True, "room use", USES), "value_weight": C("float", True, "weight in the rent value", (0, 5)),
            "note": C("text", False, "note"), "source_ids": C("text", False, "sources, ; separated")}},
        "option_template": {"key": ["option_id"], "owner": "Portfolio management", "columns": {
            "option_id": C("text", True, "option O0 to O6"), "name": C("text", True, "name"), "measure_ids": C("text", False, "measures, ; separated")}},
    },
    "model_parameters": {
        "parameters": {"key": ["parameter"], "owner": "Portfolio management", "columns": {
            "parameter": C("text", True, "parameter name"), "value": C("text", True, "value"), "unit": C("text", False, "unit"),
            "kpi_ref": C("text", False, "KPI tree code"), "source": C("text", False, "source")}},
        "assumptions": {"key": ["assumption_id"], "owner": "Portfolio management", "columns": {
            "assumption_id": C("text", True, "assumption"), "area": C("text", False, "area"), "topic": C("text", False, "topic"),
            "assumption": C("text", True, "text"), "basis": C("text", False, "basis"), "status": C("text", False, "status")}},
    },
    "organisation": {
        "staff": {"key": ["person_id"], "owner": "Portfolio management", "columns": {
            "person_id": C("text", True, "person"), "name": C("text", True, "name"), "role": C("text", True, "role"),
            "email": C("text", True, "email address")}},
        "condition_checks": {"key": ["check_id"], "owner": "Technical FM", "may_be_empty": True, "columns": {
            "check_id": C("text", True, "notification"), "unit_id": C("text", True, "apartment", "fk:portfolio.unit.unit_id"),
            "due_date": C("date", True, "check due"), "check_status": C("text", True, "assigned, done or snoozed", ["assigned", "done", "snoozed"]),
            "assigned_to": C("text", False, "person", "fk:organisation.staff.person_id"), "snooze_until": C("date", False, "hidden until"),
            "message": C("text", False, "message sent"), "updated_at": C("date", True, "last change")}},
    },
}

FILES = {book: DATA / f"{book}.xlsx" for book in SCHEMA}


def data_dictionary():
    """SCHEMA as one table (exported to data.xlsx, shown in the cockpit)."""
    rows = []
    for book, sheets in SCHEMA.items():
        for sheet, spec in sheets.items():
            for col, c in spec["columns"].items():
                allowed = c["allowed"]
                if isinstance(allowed, (list, tuple)) and not (isinstance(allowed, tuple) and len(allowed) == 2):
                    allowed = ", ".join(map(str, allowed))
                elif isinstance(allowed, tuple):
                    allowed = f"{allowed[0]} to {allowed[1]}"
                rows.append({"file": f"{book}.xlsx", "sheet": sheet, "column": col, "type": c["type"], "required": c["required"],
                             "key": col in spec["key"], "allowed": allowed or "", "description": c["description"],
                             "data_owner": spec["owner"]})
    return pd.DataFrame(rows)


# read
def read_book(book, path=None):
    """All sheets of an input workbook that the dictionary knows (other sheets, e.g. guides, are kept but not read)."""
    path = path or FILES[book]
    xl = pd.read_excel(path, sheet_name=None)
    return xl


def read_sheet(book, sheet):
    path = FILES[book]
    if not path.exists():
        return pd.DataFrame(columns=list(SCHEMA[book][sheet]["columns"]))
    try:
        return pd.read_excel(path, sheet_name=sheet)
    except ValueError:
        return pd.DataFrame(columns=list(SCHEMA[book][sheet]["columns"]))


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12] if Path(path).exists() else None


# check
def _coerce(s, typ):
    if typ == "int" or typ == "float":
        return pd.to_numeric(s, errors="coerce")
    if typ == "date":
        return pd.to_datetime(s, errors="coerce")
    if typ == "bool":
        return s.map(lambda v: v if isinstance(v, (bool, np.bool_)) else {"true": True, "false": False, "yes": True, "no": False,
                                                                           "1": True, "0": False}.get(str(v).strip().lower(), np.nan))
    return s.map(lambda v: v if pd.isna(v) else str(v).strip())


def check_sheet(book, sheet, df, context=None):
    """Check one sheet against the dictionary. Returns findings (severity blocking or review) as a DataFrame.
    context: dict 'book.sheet' -> DataFrame of the other current sheets, for links (foreign keys) and market_rent classes."""
    spec = SCHEMA[book][sheet]
    F = []

    def add(check, severity, detail, rows=None):
        F.append({"sheet": f"{book}.{sheet}", "check": check, "severity": severity, "detail": detail,
                  "rows": "" if rows is None else ", ".join(map(str, list(rows)[:8])) + (" ..." if len(rows) > 8 else "")})

    missing = [c for c in spec["columns"] if c not in df.columns]
    req_missing = [c for c in missing if spec["columns"][c]["required"]]
    if req_missing:
        add("columns", "blocking", "required columns missing: " + ", ".join(req_missing))
        return pd.DataFrame(F)
    if missing:
        add("columns", "review", "optional columns missing (filled empty): " + ", ".join(missing))
    extra = [c for c in df.columns if c not in spec["columns"]]
    if extra:
        add("columns", "review", "columns not in the dictionary (kept): " + ", ".join(map(str, extra)))
    if len(df) == 0:
        if not spec.get("may_be_empty"):
            add("rows", "blocking", "the sheet has no rows")
        return pd.DataFrame(F)
    ctx = context or {}
    for col, c in spec["columns"].items():
        if col not in df.columns:
            continue
        raw = df[col]
        val = _coerce(raw, c["type"])
        bad_type = val.isna() & raw.notna() & (raw.astype(str).str.strip() != "")
        if bad_type.any():
            add(f"type {col}", "blocking", f"{bad_type.sum()} values are not {c['type']}", df.index[bad_type] + 2)
        if c["required"] and val.isna().any():
            add(f"required {col}", "blocking", f"{val.isna().sum()} empty values", df.index[val.isna()] + 2)
        a = c["allowed"]
        present = val.notna()
        if isinstance(a, str) and a.startswith("^"):
            bad = present & ~val.astype(str).str.match(a)
            if bad.any():
                add(f"format {col}", "blocking", f"{bad.sum()} values do not match {a}", df.index[bad] + 2)
        elif isinstance(a, tuple) and len(a) == 2:
            bad = present & ~val.between(*a)
            if bad.any():
                add(f"range {col}", "blocking", f"{bad.sum()} values outside {a[0]} to {a[1]}", df.index[bad] + 2)
        elif isinstance(a, list):
            allowed = set(map(str, a)) | set(a)
            bad = present & ~val.map(lambda v: v in allowed or str(v) in allowed)
            if bad.any():
                add(f"value list {col}", "blocking", f"{bad.sum()} values not in {', '.join(map(str, a))}", df.index[bad] + 2)
        elif a == "market_rent" and "market_data.market_rent" in ctx:
            classes = set(ctx["market_data.market_rent"]["location_class"])
            bad = present & ~val.isin(classes)
            if bad.any():
                add(f"value list {col}", "blocking", f"{bad.sum()} classes without market rent", df.index[bad] + 2)
        elif isinstance(a, str) and a.startswith("fk:"):
            target, tcol = a[3:].rsplit(".", 1)
            if target in ctx:
                bad = present & ~val.isin(set(ctx[target][tcol]))
                if bad.any():
                    add(f"link {col}", "blocking", f"{bad.sum()} values without a row in {target}", df.index[bad] + 2)
    key = [k for k in spec["key"] if k in df.columns]
    dup = df.duplicated(key, keep=False)
    if dup.any():
        add("key", "blocking", f"{dup.sum()} rows share a key ({' + '.join(key)})", df.index[dup] + 2)
    return pd.DataFrame(F)


def current_context():
    """All current input sheets that the checks need for links."""
    ctx = {}
    for book, sheets in SCHEMA.items():
        if not FILES[book].exists():
            continue
        for sheet in sheets:
            ctx[f"{book}.{sheet}"] = read_sheet(book, sheet)
    return ctx


def check_book(book, path):
    """Check an uploaded workbook (all sheets of the dictionary) against the dictionary and the other current files."""
    try:
        xl = pd.read_excel(path, sheet_name=None)
    except Exception as e:  # noqa: BLE001
        return pd.DataFrame([{"sheet": book, "check": "file", "severity": "blocking", "detail": f"cannot read the file: {e}", "rows": ""}]), {}
    ctx = current_context()
    for sheet in SCHEMA[book]:
        if sheet in xl:
            ctx[f"{book}.{sheet}"] = xl[sheet]
    F = []
    for sheet in SCHEMA[book]:
        if sheet not in xl:
            F.append(pd.DataFrame([{"sheet": f"{book}.{sheet}", "check": "sheet", "severity": "blocking", "detail": "sheet missing", "rows": ""}]))
        else:
            F.append(check_sheet(book, sheet, xl[sheet], ctx))
    F = [f for f in F if len(f)]
    return (pd.concat(F, ignore_index=True) if F else pd.DataFrame(columns=["sheet", "check", "severity", "detail", "rows"])), xl


def diff(old, new, key):
    """Rows added, removed and changed between two versions of a sheet (by key)."""
    o = old.copy()
    n = new.copy()
    for d in (o, n):
        for k in key:
            d[k] = d[k].astype(str)
    o, n = o.set_index(key), n.set_index(key)
    added = n.index.difference(o.index)
    removed = o.index.difference(n.index)
    both = n.index.intersection(o.index)
    cols = [c for c in n.columns if c in o.columns]
    a = o.loc[both, cols].astype(str).replace({"nan": "", "NaT": "", "None": ""})
    b = n.loc[both, cols].astype(str).replace({"nan": "", "NaT": "", "None": ""})
    changed = (a != b.loc[a.index]).any(axis=1)
    return {"added": len(added), "removed": len(removed), "changed": int(changed.sum()), "unchanged": int((~changed).sum())}


# archive and write
def archive(paths, reason):
    """Copy the files that are about to change; returns the archive folder."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    folder = ARCHIVE / f"{stamp}_{re.sub(r'[^a-z0-9]+', '_', reason.lower()).strip('_')[:40]}"
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"reason": reason, "time": datetime.now().isoformat(timespec="seconds"), "files": []}
    for p in map(Path, paths):
        if p.exists():
            shutil.copy2(p, folder / p.name)
            manifest["files"].append({"file": p.name, "sha256": file_hash(p)})
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return folder


def restore(folder):
    """Put the archived files back into data/ (and the IFC models, if they were archived with them)."""
    folder = Path(folder)
    for p in folder.glob("*.xlsx"):
        shutil.copy2(p, DATA / p.name)
    if (folder / "ifc").is_dir():
        shutil.rmtree(IFC_DIR, ignore_errors=True)
        shutil.copytree(folder / "ifc", IFC_DIR)


def archives():
    rows = []
    for f in sorted(ARCHIVE.glob("*/manifest.json"), reverse=True):
        m = json.loads(f.read_text())
        rows.append({"folder": f.parent.name, "time": m["time"], "reason": m["reason"], "files": ", ".join(x["file"] for x in m["files"])})
    return pd.DataFrame(rows, columns=["folder", "time", "reason", "files"])


def _cell(v):
    if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NaT:
        return None
    if isinstance(v, pd.Timestamp):
        return v.to_pydatetime()
    if isinstance(v, np.generic):
        return v.item()
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


def write_sheet(book, sheet, df, mode="append"):
    """Write rows to an input sheet with openpyxl (other sheets and formats stay).
    mode append: add rows; replace: the sheet gets exactly these rows; upsert: replace rows with the same key, add the others."""
    from openpyxl import Workbook, load_workbook
    path = FILES[book]
    spec = SCHEMA[book].get(sheet)
    if path.exists():
        wb = load_workbook(path)
    else:
        wb = Workbook()
        wb.remove(wb.active)
    if sheet not in wb.sheetnames:
        ws = wb.create_sheet(sheet)
        ws.append(list(spec["columns"]) if spec else list(df.columns))
    ws = wb[sheet]
    header = [c.value for c in ws[1]]
    for col in df.columns:                      # new optional columns are added at the end
        if col not in header:
            ws.cell(1, len(header) + 1, col)
            header.append(col)
    if mode == "upsert":
        old = pd.DataFrame(list(ws.iter_rows(min_row=2, values_only=True)), columns=header)
        key = spec["key"]
        new_keys = set(map(tuple, df[key].astype(str).values))
        old = old[~old[key].astype(str).apply(tuple, axis=1).isin(new_keys)]
        df = pd.concat([old, df], ignore_index=True)
        mode = "replace"
    if mode == "replace":
        ws.delete_rows(2, ws.max_row)
    for row in df.itertuples(index=False):
        rec = dict(zip(df.columns, row))
        ws.append([_cell(rec.get(h)) for h in header])
    wb.save(path)


# Wüest Partner export
WP_COLUMNS = {"Region", "Periode", "Angebotspreistyp", "10% Quantil", "50% Quantil", "Region (Code)"}


def is_wuest_partner_export(df):
    return WP_COLUMNS <= set(map(str, df.columns))


def wuest_partner_rows(raw):
    """Wüest Partner Data Portal export (Angebotspreise, BFS Gemeinde, Mietwohnungen) to rows of market_data.asking_rents.
    Rooms 1-Zimmer to 6-Zimmer in CHF per month, m2 in CHF per m² and year; Region (Code) is the BFS number."""
    d = raw.copy()
    if "Nutzungsklasse" in d:
        d = d[d["Nutzungsklasse"].astype(str).str.lower().str.startswith("mietwohnung")]
    if "Regionstyp" in d:
        d = d[d["Regionstyp"].astype(str).str.contains("Gemeinde")]
    typ = d["Angebotspreistyp"].astype(str).str.strip()
    rooms = np.where(typ.str.lower() == "m2", "per_m2", typ.str.extract(r"^(\d)", expand=False))
    out = pd.DataFrame({"source_id": "S12", "municipality": d["Region"].astype(str).str.strip(),
                        "bfs_nr": pd.to_numeric(d["Region (Code)"], errors="coerce").astype("Int64"),
                        "period": d["Periode"].astype(str).str.strip(), "rooms": rooms,
                        "unit": np.where(rooms == "per_m2", "chf_m2_year", "chf_month")})
    for q in (10, 30, 50, 70, 90):
        out[f"q{q}"] = pd.to_numeric(d[f"{q}% Quantil"], errors="coerce")
    return out.dropna(subset=["rooms"]).reset_index(drop=True)


def replace_book(book, uploaded_path):
    shutil.copy2(uploaded_path, FILES[book])


# new portfolio
def ifc_building(path):
    """Name of the IfcBuilding in an uploaded model, number of spaces and of spaces whose key does not start with it."""
    import ifcopenshell
    m = ifcopenshell.open(str(path))
    b = m.by_type("IfcBuilding")
    name = b[0].Name if len(b) == 1 else None
    spaces = m.by_type("IfcSpace")
    return name, len(spaces), sum(1 for sp in spaces if not str(sp.Name).startswith(f"{name}."))


def check_portfolio(portfolio_path, tenants_path, ifc_paths=()):
    """A whole new portfolio: portfolio.xlsx (building, unit, room, apartment_screening) and tenants.xlsx (rent_roll), checked
    against the dictionary and against each other (not against the current portfolio), plus optional IFC models, one per building.
    Returns (findings, summary)."""
    F = []
    try:
        port = pd.read_excel(portfolio_path, sheet_name=None, dtype={"postal_code": str})
        ten = pd.read_excel(tenants_path, sheet_name=None)
    except Exception as e:  # noqa: BLE001
        return pd.DataFrame([{"sheet": "file", "check": "file", "severity": "blocking", "detail": f"cannot read: {e}", "rows": ""}]), {}
    ctx = current_context()
    for book, xl in (("portfolio", port), ("tenants", ten)):
        for sheet in SCHEMA[book]:
            if sheet in xl:
                ctx[f"{book}.{sheet}"] = xl[sheet]
    ctx["organisation.condition_checks"] = ctx.get("organisation.condition_checks", pd.DataFrame()).iloc[0:0]
    for book, xl in (("portfolio", port), ("tenants", ten)):
        for sheet in SCHEMA[book]:
            if sheet not in xl:
                F.append(pd.DataFrame([{"sheet": f"{book}.{sheet}", "check": "sheet", "severity": "blocking", "detail": "sheet missing", "rows": ""}]))
            else:
                F.append(check_sheet(book, sheet, xl[sheet], ctx))
    if any(len(f) and (f["severity"] == "blocking").any() for f in F):
        F = [f for f in F if len(f)]
        return pd.concat(F, ignore_index=True), {}
    b, u, r = port["building"], port["unit"], port["room"]
    rr = ten["rent_roll"]
    issues = [("units without rent roll row", sorted(set(u["unit_id"]) - set(rr["unit_id"]))),
              ("rent roll rows of unknown apartments", sorted(set(rr["unit_id"]) - set(u["unit_id"]))),
              ("apartments without rooms", sorted(set(u["unit_id"]) - set(r["unit_id"]))),
              ("apartments without condition survey", sorted(set(u["unit_id"]) - set(port["apartment_screening"]["unit_id"])))]
    for what, ids in issues:
        if ids:
            F.append(pd.DataFrame([{"sheet": "portfolio", "check": "links", "severity": "blocking", "detail": what,
                                    "rows": ", ".join(map(str, ids[:8])) + (" ..." if len(ids) > 8 else "")}]))
    models = {}
    for p in ifc_paths:
        try:
            name, n, wrong = ifc_building(p)
        except Exception as e:  # noqa: BLE001
            F.append(pd.DataFrame([{"sheet": Path(p).name, "check": "IFC", "severity": "blocking", "detail": f"cannot read: {e}", "rows": ""}]))
            continue
        if name not in set(b["building_id"]) or wrong:
            F.append(pd.DataFrame([{"sheet": Path(p).name, "check": "IFC", "severity": "blocking",
                                    "detail": "one IfcBuilding named like a building_id of the portfolio, room keys starting with it", "rows": str(name)}]))
        else:
            models[name] = Path(p)
    asking = ctx.get("market_data.asking_rents", pd.DataFrame(columns=["bfs_nr"]))
    no_market = sorted(set(b.loc[~pd.to_numeric(b.get("bfs_nr"), errors="coerce").isin(asking["bfs_nr"]), "municipality"])) if "bfs_nr" in b else []
    F = [f for f in F if len(f)]
    summary = {"buildings": len(b), "apartments": len(u), "rooms": len(r), "models": models,
               "generated": [x for x in b["building_id"] if x not in models], "no_market": no_market,
               "municipalities": b["municipality"].nunique()}
    return (pd.concat(F, ignore_index=True) if F else pd.DataFrame(columns=["sheet", "check", "severity", "detail", "rows"])), summary


def replace_portfolio(portfolio_path, tenants_path, models):
    """Write a checked new portfolio (call inside transaction(..., ifc=True)): the two workbooks, the uploaded models as
    data/ifc/<building_id>.ifc; the models of the old portfolio go (they are in the archive); condition checks of apartments
    that are no longer in the portfolio are dropped. Buildings without a model get one in the next run."""
    shutil.copy2(portfolio_path, FILES["portfolio"])
    shutil.copy2(tenants_path, FILES["tenants"])
    shutil.rmtree(IFC_DIR, ignore_errors=True)
    IFC_DIR.mkdir(parents=True)
    for bid, p in models.items():
        shutil.copy2(p, IFC_DIR / f"{bid}.ifc")
    units = set(pd.read_excel(FILES["portfolio"], sheet_name="unit")["unit_id"])
    chk = read_sheet("organisation", "condition_checks")
    if len(chk) and not chk["unit_id"].isin(units).all():
        write_sheet("organisation", "condition_checks", chk[chk["unit_id"].isin(units)], mode="replace")


# pipeline
def last_run():
    runs = sorted(RUNS.glob("*/run_info.json"))
    return json.loads(runs[-1].read_text()) if runs else None


def runs_table():
    rows = []
    for f in sorted(RUNS.glob("*/run_info.json"), reverse=True):
        r = json.loads(f.read_text())
        rows.append({"run_id": r["run_id"], "started": r["started"], "status": r["status"], "seconds": r.get("seconds"),
                     "trigger": r.get("trigger", ""), "blocking": r.get("gate", {}).get("blocking"),
                     "review": r.get("gate", {}).get("review"), "apartments": r.get("rows", {}).get("units")})
    return pd.DataFrame(rows)


def run_pipeline(trigger="cockpit"):
    """Run the pipeline in its own process. Returns (ok, run_info)."""
    r = subprocess.run([sys.executable, str(ROOT / "run_pipeline.py"), "--trigger", trigger], cwd=ROOT, capture_output=True, text=True)
    info = last_run() or {}
    info["log"] = (r.stdout[-3000:] + "\n" + r.stderr[-3000:]).strip()
    return r.returncode == 0, info


@contextmanager
def transaction(books, reason, ifc=False):
    """Archive, change (inside the with block), run the pipeline. If the gate blocks or anything fails, the old files come back,
    and an IFC that was generated for a building that is then rolled back is removed again.
    ifc=True also archives the models (data/ifc), for changes that replace them (new portfolio).
    Usage:  with store.transaction(["portfolio", "tenants"], "new building B25") as tx: ...write...
            tx["ok"], tx["run"] tell the result."""
    paths = [FILES[b] for b in books]
    folder = archive(paths, reason)
    if ifc and IFC_DIR.is_dir():
        shutil.copytree(IFC_DIR, folder / "ifc")
    models_before = {p.name for p in IFC_DIR.glob("*.ifc")}
    tx = {"ok": False, "run": None, "archive": folder.name}

    def undo():
        restore(folder)
        if not ifc:
            for p in IFC_DIR.glob("*.ifc"):
                if p.name not in models_before:
                    p.unlink()

    try:
        yield tx
    except Exception as e:  # noqa: BLE001  (Excel open, wrong value ...)
        undo()
        tx["error"] = f"{type(e).__name__}: {e}"
        return
    ok, info = run_pipeline(trigger=reason)
    tx["ok"], tx["run"] = ok, info
    if not ok:
        undo()
        run_pipeline(trigger=f"rollback after: {reason}")


# IDs
def _next(values, prefix, width):
    nums = [int(m.group(1)) for v in values if isinstance(v, str) for m in [re.match(rf"^{prefix}(\d+)$", v)] if m]
    return f"{prefix}{(max(nums) + 1 if nums else 1):0{width}d}"


def next_building_id(buildings):
    """Next free building key, also past models of buildings that left the portfolio (their IFC must not be reused)."""
    return _next(list(buildings["building_id"]) + [p.stem for p in IFC_DIR.glob("*.ifc")], "B", 2)


def next_unit_numbers(units, building_id, n):
    used = units.loc[units["building_id"] == building_id, "unit_id"].str.split(".").str[1].str[1:].astype(int)
    start = (used.max() if len(used) else 0) + 1
    return [f"{building_id}.W{i:02d}" for i in range(start, start + n)]


def next_ids(values, prefix, width, n):
    first = int(_next(values, prefix, width)[len(prefix):])
    return [f"{prefix}{i:0{width}d}" for i in range(first, first + n)]


def guid(key):
    """Deterministic IFC GlobalId from a key (the same room key gives the same GlobalId in every run)."""
    import ifcopenshell.guid
    return ifcopenshell.guid.compress(uuid.uuid5(uuid.NAMESPACE_URL, f"flfg:{key}").hex)


# new property
def room_template(rooms, units, n_rooms, balcony=True):
    """Room program for a new apartment, taken from our own portfolio: the most frequent composition of the type
    and the median share of each room in the rentable area (balcony and cellar: median m²)."""
    r = rooms.merge(units[["unit_id", "rooms", "rentable_m2"]], on="unit_id")
    r = r[r["rooms"] == n_rooms].sort_values("room_key")
    if r.empty:
        raise ValueError(f"no {n_rooms} room apartment in the portfolio to copy the room program from")
    r["pos"] = r.groupby(["unit_id", "use"]).cumcount()
    comp = r.groupby("unit_id")["use"].apply(lambda s: tuple(sorted(s)))
    with_balcony = comp[comp.map(lambda c: ("balcony" in c) == balcony)]
    best = (with_balcony if len(with_balcony) else comp).value_counts().index[0]
    units_ok = comp[comp == best].index
    t = r[r["unit_id"].isin(units_ok)].copy()
    t["share"] = t["net_area_m2"] / t["rentable_m2"]
    out = t.groupby(["use", "pos"]).agg(sia416=("sia416", "first"), rentable=("rentable", "first"),
                                        share=("share", "median"), area=("net_area_m2", "median")).reset_index()
    order = {u: i for i, u in enumerate(["living", "kitchen", "bathroom", "bedroom", "wc_shower", "entry", "storage", "balcony", "cellar"])}
    return out.sort_values(["use", "pos"], key=lambda s: s.map(order) if s.name == "use" else s).reset_index(drop=True)


def rooms_for_apartment(template, unit_id, storey, rentable_m2):
    """Rooms of one new apartment: rentable rooms scaled to the rentable area (sum exact), balcony and cellar as in the portfolio."""
    b, w = unit_id.split(".")
    t = template.copy()
    rent = t["rentable"].astype(bool)
    area = (t.loc[rent, "share"] / t.loc[rent, "share"].sum() * rentable_m2 * 2).round() / 2
    area.iloc[0] += round(rentable_m2 - area.sum(), 1)          # living takes the rounding rest
    t.loc[rent, "net_area_m2"] = area
    t.loc[~rent, "net_area_m2"] = t.loc[~rent, "area"].round(1)
    rows, n = [], 0
    for r in t.itertuples(index=False):
        if r.use == "cellar":
            key = f"{b}.UG01.{w}.00"
        else:
            n += 1
            key = f"{b}.{storey}.{w}.{n:02d}"
        rows.append({"room_key": key, "unit_id": unit_id, "use": r.use, "sia416": r.sia416, "rentable": bool(r.rentable),
                     "net_area_m2": float(r.net_area_m2)})
    return pd.DataFrame(rows)


def screening_for_apartment(rooms, unit_id, cond, survey_date, construction_year, first_id):
    """Survey rows of a new apartment: kitchen and bathroom per room, the other parts per apartment."""
    rows = []
    ids = iter(next_ids([f"S{first_id - 1:05d}"], "S", 5, 50))

    def add(room_key, cat, score, equipment="yes"):
        rows.append({"screening_id": next(ids), "unit_id": unit_id, "room_key": room_key, "category": cat,
                     "condition_score": score, "standard_score": cond.get("standard", 3.0) if score is not None else None,
                     "last_renovation_year": float(cond.get("renovation_year") or construction_year) if score is not None else None,
                     "equipment_present": equipment, "survey_date": pd.Timestamp(survey_date)})
    for r in rooms.itertuples(index=False):
        if r.use == "kitchen":
            add(r.room_key, "kitchen", float(cond["kitchen"]))
        elif r.use in ("bathroom", "wc_shower"):
            add(r.room_key, "bathroom", float(cond["bathroom"]))
    add(None, "flooring", float(cond["flooring"]))
    add(None, "walls_ceilings", float(cond["walls_ceilings"]))
    add(None, "appliances", float(cond["appliances"]))
    add(None, "built_in_wardrobes", None, "yes" if cond.get("wardrobes") else "no")
    return pd.DataFrame(rows)


def wgs84_to_lv95(lat, lon):
    """Swisstopo approximation WGS84 to LV95 (about 1 m)."""
    phi, lam = (lat * 3600 - 169028.66) / 10000, (lon * 3600 - 26782.5) / 10000
    e = 2600072.37 + 211455.93 * lam - 10938.51 * lam * phi - 0.36 * lam * phi ** 2 - 44.54 * lam ** 3
    n = 1200147.07 + 308807.95 * phi + 3745.25 * lam ** 2 + 76.63 * phi ** 2 - 194.56 * lam ** 2 * phi + 119.79 * phi ** 3
    return int(round(e)), int(round(n))


def municipalities(geojson_path=ROOT / "assets" / "zh_municipalities.geojson"):
    """All municipalities of Kanton Zürich from the map: name, bfs_nr, centre (lat, lon)."""
    g = json.loads(Path(geojson_path).read_text())
    rows = []
    for f in g["features"]:
        if f["properties"]["layer"] != "municipality":
            continue
        geom = f["geometry"]
        polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        ring = max((p[0] for p in polys), key=len)
        xs, ys = [c[0] for c in ring], [c[1] for c in ring]
        rows.append({"municipality": f["properties"]["name"], "bfs_nr": int(f["properties"]["bfs_nr"]),
                     "lat": float(np.mean(ys)), "lon": float(np.mean(xs))})
    return pd.DataFrame(rows).sort_values("municipality").reset_index(drop=True)


def validate_new_apartments(apts):
    """Field rules of the mask, before anything is written. Returns a list of messages (empty = fine)."""
    msg = []
    for i, a in apts.reset_index(drop=True).iterrows():
        n = f"Apartment {i + 1}"
        if a["rooms"] not in ROOM_TYPES:
            msg.append(f"{n}: type must be one of {', '.join(map(str, ROOM_TYPES))} rooms")
        if not (15 <= float(a["rentable_m2"] or 0) <= 400):
            msg.append(f"{n}: rentable area must be between 15 and 400 m²")
        if not re.match(STOREY_RE, str(a["storey"])) or a["storey"] == "UG01":
            msg.append(f"{n}: floor must be EG or OG01, OG02 ...")
        if a["status"] not in STATUSES:
            msg.append(f"{n}: status must be occupied, notice_given or vacant")
        if a["status"] != "vacant":
            if pd.isna(a.get("rent_chf_month")) or not a.get("rent_chf_month"):
                msg.append(f"{n}: rent per month is required when the apartment is let")
            if pd.isna(a.get("lease_start")):
                msg.append(f"{n}: lease start is required when the apartment is let")
        if a["status"] == "notice_given" and pd.isna(a.get("move_out")):
            msg.append(f"{n}: move out date is required when notice is given")
        for c in ("kitchen", "bathroom", "flooring", "walls_ceilings", "appliances"):
            if pd.isna(a.get(c)) or not 1 <= float(a[c]) <= 5:
                msg.append(f"{n}: condition {c.replace('_', ' ')} must be 1 to 5")
    return msg


def build_new_property(building, apts, survey_date, current):
    """Turn the mask into the rows of every input sheet (nothing is written here).
    building: dict with building_id (existing or new) and, for a new one, the building fields.
    apts: DataFrame with storey, rooms, rentable_m2, balcony, status, rent_chf_month, lease_start, move_out, conditions, wardrobes.
    current: dict of the current sheets (portfolio.building, portfolio.unit, portfolio.room, portfolio.apartment_screening, tenants.rent_roll)."""
    bid = building["building_id"]
    units_now = current["portfolio.unit"]
    unit_ids = next_unit_numbers(units_now, bid, len(apts))
    year = building.get("construction_year") or int(current["portfolio.building"].set_index("building_id").loc[bid, "construction_year"])
    rooms_all, unit_rows, rent_rows, scr = [], [], [], []
    tenants = next_ids(current["tenants.rent_roll"]["tenant_id"].dropna(), "T", 4, len(apts))
    first_s = int(next_ids(current["portfolio.apartment_screening"]["screening_id"], "S", 5, 1)[0][1:])
    for (i, a), uid, tid in zip(apts.reset_index(drop=True).iterrows(), unit_ids, tenants):
        tpl = room_template(current["portfolio.room"], units_now, float(a["rooms"]), bool(a.get("balcony", True)))
        r = rooms_for_apartment(tpl, uid, a["storey"], float(a["rentable_m2"]))
        rooms_all.append(r)
        unit_rows.append({"unit_id": uid, "building_id": bid, "storey": a["storey"], "rooms": float(a["rooms"]),
                          "rentable_m2": float(a["rentable_m2"])})
        let = a["status"] != "vacant"
        rent_rows.append({"unit_id": uid, "tenant_id": tid if let else None, "occupancy_status": a["status"],
                          "lease_start": pd.Timestamp(a["lease_start"]) if let and pd.notna(a.get("lease_start")) else None,
                          "current_rent_chf_month": float(a["rent_chf_month"]) if let else None,
                          "previous_rent_chf_month": float(a["previous_rent_chf_month"]) if pd.notna(a.get("previous_rent_chf_month")) else None,
                          "notice_date": pd.Timestamp(a["notice_date"]) if pd.notna(a.get("notice_date")) else None,
                          "move_out": pd.Timestamp(a["move_out"]) if a["status"] == "notice_given" and pd.notna(a.get("move_out")) else None})
        cond = {c: a[c] for c in ("kitchen", "bathroom", "flooring", "walls_ceilings", "appliances")}
        cond["wardrobes"] = bool(a.get("wardrobes", False))
        s = screening_for_apartment(r, uid, cond, survey_date, year, first_s)
        first_s += len(s)
        scr.append(s)
    out = {"portfolio.unit": pd.DataFrame(unit_rows), "portfolio.room": pd.concat(rooms_all, ignore_index=True),
           "portfolio.apartment_screening": pd.concat(scr, ignore_index=True), "tenants.rent_roll": pd.DataFrame(rent_rows)}
    if building.get("new"):
        out["portfolio.building"] = pd.DataFrame([{k: building[k] for k in SCHEMA["portfolio"]["building"]["columns"] if k in building}])
    return out


def check_new_rows(rows):
    """Check the generated rows against the dictionary together with the current data (keys stay unique, links resolve)."""
    ctx = current_context()
    merged = {}
    for name, df in rows.items():
        merged[name] = pd.concat([ctx[name], df], ignore_index=True)
    ctx.update(merged)
    F = [check_sheet(*name.split("."), df=merged[name], context=ctx) for name in rows]
    F = [f for f in F if len(f)]
    return pd.concat(F, ignore_index=True) if F else pd.DataFrame(columns=["sheet", "check", "severity", "detail", "rows"])


def save_new_property(rows, reason):
    """Append the rows of a new building or apartment through a transaction (archive, write, IFC, pipeline, rollback)."""
    books = sorted({n.split(".")[0] for n in rows})
    with transaction(books, reason) as tx:
        order = ["portfolio.building", "portfolio.unit", "portfolio.room", "portfolio.apartment_screening", "tenants.rent_roll"]
        for name in [n for n in order if n in rows]:
            book, sheet = name.split(".")
            write_sheet(book, sheet, rows[name], mode="append")
    return tx
