"""Portfolio management, data management: what to do when new information arrives.
Every change takes the same path: check against the data dictionary, archive the old file, write, recalculate;
if the quality gate blocks, the old data comes back. Runs, versions and the dictionary are folded away at the bottom."""
import io
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from cockpit import ui
from cockpit.profile import result_message
from cockpit.ui import store

ui.setup("Data management")

with st.container(border=True):
    ui.widget_head("What do you want to add?")
    ui.rows([("A whole new portfolio", "Upload below: New portfolio"),
             ("A new building with its apartments", "Add property"),
             ("A new condition survey of an apartment", "Open the apartment, then Record a new condition survey"),
             ("New market rents, rent roll or parameters as a file", "Upload below")])
    st.write("")                                          # room between the last line and the links
    c = st.columns(3, gap="large")
    c[0].page_link("cockpit/views/add_property.py", label="Add property", icon=":material/add_home_work:")
    c[1].page_link("cockpit/views/portfolio.py", label="Find the apartment", icon=":material/apartment:")
st.write("")

# what people upload, in their words to file, sheet and how rows are written
NEW_PORTFOLIO = "New portfolio"
CASES = {
    NEW_PORTFOLIO: ("portfolio", None, "portfolio",
        "portfolio.xlsx (building, unit, room, apartment_screening) and tenants.xlsx (rent_roll). Optional: one IFC per building; "
        "a building without a model gets one generated once."),
    "Market rents (Wüest Partner)": ("market_data", "asking_rents", "upsert",
        "Export of the Data Portal (asking prices, municipalities, rental apartments) as it comes. Rows of the same municipality, "
        "period and rooms are updated, the others added."),
    "Rent roll": ("tenants", "rent_roll", "upsert",
        "One row per apartment: unit_id, tenant_id, occupancy_status, lease_start, current_rent_chf_month ... "
        "Apartments in the file are updated, the others stay."),
    "Condition surveys": ("portfolio", "apartment_screening", "upsert",
        "One row per part of an apartment and survey date. New rows are added, the latest survey counts."),
    "Model parameters": ("model_parameters", None, "replace",
        "The whole file model_parameters.xlsx with the sheets parameters and assumptions."),
    "Renovation parameters": ("renovation_parameters", None, "replace",
        "The whole file renovation_parameters.xlsx with costs, room weights and options."),
}

left, right = st.columns([1, 1.5])
with left, st.container(border=True, height=520):
    ui.widget_head("1 Choose and upload")
    case = st.selectbox("What is in the file?", list(CASES))
    book, sheet, mode, help_text = CASES[case]
    st.markdown(f'<div class="panel-note">{help_text}</div>', unsafe_allow_html=True)
    if mode == "portfolio":
        c = st.columns(2)
        for i, b in enumerate(("portfolio", "tenants")):
            buf = io.BytesIO()
            with pd.ExcelWriter(buf) as xw:
                for sh, spec in store.SCHEMA[b].items():
                    pd.DataFrame(columns=list(spec["columns"])).to_excel(xw, sheet_name=sh, index=False)
            c[i].download_button(f"{b}.xlsx", buf.getvalue(), f"{b}_template.xlsx", icon=":material/download:", width="stretch")
    elif sheet:
        tmpl = pd.DataFrame(columns=list(store.SCHEMA[book][sheet]["columns"]))
        st.download_button("Empty template", tmpl.to_csv(index=False).encode(), f"{book}_{sheet}_template.csv", "text/csv",
                           icon=":material/download:")
    if mode == "portfolio":
        up = st.file_uploader("Files", type=["xlsx", "ifc"], accept_multiple_files=True, label_visibility="collapsed") or None
    else:
        up = st.file_uploader("File", type=["xlsx", "csv"], label_visibility="collapsed")
with right, st.container(border=True, height=520):
    ui.widget_head("2 Check and add")
    if up is None:
        st.markdown('<div class="panel-note">Nothing is written before you confirm.</div>', unsafe_allow_html=True)
    elif mode == "portfolio":
        tmpdir = Path(tempfile.mkdtemp())
        books, models = {}, []
        for f in up:
            path = tmpdir / f.name
            path.write_bytes(f.getvalue())
            if f.name.lower().endswith(".ifc"):
                models.append(path)
            else:
                sheets = set(pd.ExcelFile(path).sheet_names)
                books["portfolio" if "building" in sheets else "tenants" if "rent_roll" in sheets else f.name] = path
        need = [b for b in ("portfolio", "tenants") if b not in books]
        if need:
            st.info(f"Still missing: {' and '.join(n + '.xlsx' for n in need)}")
        else:
            with st.spinner("Checking the portfolio"):
                findings, sm = store.check_portfolio(books["portfolio"], books["tenants"], models)
            blocking = len(findings) and (findings["severity"] == "blocking").any()
            if blocking:
                st.error("The portfolio does not fit. Fix these points and upload it again:")
                st.dataframe(findings[findings["severity"] == "blocking"][["sheet", "check", "detail", "rows"]], hide_index=True, width="stretch")
            else:
                ui.minis([("Buildings", f"{sm['buildings']}"), ("Apartments", f"{sm['apartments']}"),
                          ("IFC uploaded", f"{len(sm['models'])}"), ("IFC to create", f"{len(sm['generated'])}")])
                if sm["no_market"]:
                    st.warning(f"No market rents yet for {', '.join(sm['no_market'])}: upload them under Market rents.")
                secs = 8 + round(0.6 * len(sm["generated"]))
                st.success(f"The portfolio fits. The current one is archived and can be restored under History (about {secs} seconds).")
                if st.button("Replace portfolio and recalculate", type="primary", icon=":material/published_with_changes:"):
                    with st.spinner("Archiving, writing the new portfolio, generating missing models and recalculating"):
                        with store.transaction(["portfolio", "tenants", "organisation"], "new portfolio", ifc=True) as tx:
                            store.replace_portfolio(books["portfolio"], books["tenants"], sm["models"])
                    if tx["ok"]:
                        ui.reset_filters()
                    result_message(tx, f"New portfolio with {sm['buildings']} buildings and {sm['apartments']} apartments.")
    else:
        tmp = Path(tempfile.mkdtemp()) / up.name
        tmp.write_bytes(up.getvalue())
        if sheet:
            new = pd.read_csv(tmp) if up.name.endswith(".csv") else pd.read_excel(tmp, sheet_name=sheet if sheet in pd.ExcelFile(tmp).sheet_names else 0)
            if sheet == "asking_rents" and store.is_wuest_partner_export(new):
                new = store.wuest_partner_rows(new)
            old = store.read_sheet(book, sheet)
            key = store.SCHEMA[book][sheet]["key"]
            keyed = set(key) <= set(new.columns)
            merged = pd.concat([old[~old[key].astype(str).apply(tuple, axis=1).isin(set(map(tuple, new[key].astype(str).values)))], new],
                               ignore_index=True) if keyed else new
            ctx = store.current_context()
            ctx[f"{book}.{sheet}"] = merged
            findings = store.check_sheet(book, sheet, merged, ctx)
            change = store.diff(old, merged, key) if keyed else None
        else:
            findings, xl = store.check_book(book, tmp)
            change = None
        blocking = len(findings) and (findings["severity"] == "blocking").any()
        if change:
            ui.minis([("New rows", f"{change['added']}"), ("Changed rows", f"{change['changed']}"), ("Unchanged", f"{change['unchanged']}")])
        if blocking:
            st.error("The file does not fit. Fix these points and upload it again:")
            st.dataframe(findings[findings["severity"] == "blocking"][["check", "detail", "rows"]], hide_index=True, width="stretch")
        else:
            st.success("The file fits. Adding it recalculates the cockpit (about 10 seconds).")
            if st.button("Add and recalculate", type="primary", icon=":material/published_with_changes:"):
                with st.spinner("Archiving the old version, writing and recalculating"):
                    with store.transaction([book], f"upload {case}") as tx:
                        if sheet:
                            store.write_sheet(book, sheet, new, mode="upsert")
                        else:
                            store.replace_book(book, tmp)
                result_message(tx, f"{up.name} added.")

st.write("")
with st.expander("History, versions and data dictionary", icon=":material/history:"):
    runs = store.runs_table()
    ui.sub_head("Calculation runs")
    if len(runs):
        r = runs.head(8)
        ui.html_table(pd.DataFrame({"Started": pd.to_datetime(r["started"]).dt.strftime("%d.%m.%Y %H:%M"), "Reason": r["trigger"],
                                    "Quality gate": r["status"], "Seconds": r["seconds"]}),
                      numeric=["Seconds"], widths={"Started": "20%", "Reason": "50%"})
    st.write("")
    ui.sub_head("Earlier versions")
    a = store.archives()
    if a.empty:
        st.markdown('<div class="panel-note">No earlier versions yet.</div>', unsafe_allow_html=True)
    else:
        c = st.columns([3, 1], vertical_alignment="bottom")
        pick = c[0].selectbox("Version", a["folder"], format_func=lambda f: f"{f[:8]} {f[9:15]}, {a.set_index('folder').loc[f, 'reason']}",
                              label_visibility="collapsed")
        if c[1].button("Restore", icon=":material/history:", width="stretch"):
            with st.spinner("Restoring"):
                with store.transaction(list(store.SCHEMA), f"restore {pick}", ifc=True) as tx:
                    store.restore(store.ARCHIVE / pick)
            result_message(tx, f"Version {pick[:15]} restored.")
    st.write("")
    ui.sub_head("Data dictionary")
    dd = store.data_dictionary()
    f = st.selectbox("File", dd["file"].unique(), label_visibility="collapsed")
    show = dd[dd["file"] == f].drop(columns=["file", "data_owner"]).assign(
        required=lambda d: d["required"].map({True: "yes", False: ""}), key=lambda d: d["key"].map({True: "key", False: ""}))
    ui.html_table(show.reset_index(drop=True), widths={"sheet": "14%", "column": "18%", "type": "8%", "required": "8%", "key": "6%",
                                                       "allowed": "18%"})
