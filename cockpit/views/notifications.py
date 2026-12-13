"""Portfolio management, notification center: yearly condition checks, overdue or due in the next 30 days.
Assign a person and send the request, mark a check as done or snooze it. Status is kept in data/organisation.xlsx,
every message in output/notifications_log.csv."""
from datetime import datetime
from urllib.parse import quote

import pandas as pd
import streamlit as st
from cockpit import ui
from cockpit.ui import store

D = ui.data()
ui.setup("Notification center", notifications=False)
staff = store.read_sheet("organisation", "staff")
due = ui.checks_due(D)
soon, late = due[due["status"] == "due"], due[due["status"] == "overdue"]
assigned = due["check_status"].eq("assigned").sum() if "check_status" in due else 0
ui.kpi_row([("Overdue", f"{len(late)}", ui.chip("before the next rent decision", False) if len(late) else "none", "key"),
            ("Due in the next 30 days", f"{len(soon)}", "yearly condition check", ""),
            ("Assigned", f"{int(assigned)}", "a person has the request", "")])
st.write("")
names = staff.set_index("person_id")["name"].to_dict()


def table(df):
    t = df.assign(**{"Due": df["due_date"].map(ui.day), "Days left": df["days_left"].astype(int),
                     "Assigned to": df["assigned_to"].map(names).fillna("–"), "Status": df["occupancy_status"].map(ui.STATUS_LABEL)})
    t = t.rename(columns={"unit_id": "Apartment", "municipality": "Municipality"})
    return t[["Apartment", "Municipality", "Status", "Due", "Days left", "Assigned to"]].reset_index(drop=True)


def record(rows_df, status, message="", person=None, snooze=None):
    now = pd.Timestamp(datetime.now())
    old = store.read_sheet("organisation", "condition_checks")
    ids = store.next_ids(old["check_id"].dropna() if len(old) else [], "N", 5, len(rows_df))
    new = pd.DataFrame({"check_id": ids, "unit_id": rows_df["unit_id"].values, "due_date": pd.to_datetime(rows_df["due_date"]).values,
                        "check_status": status, "assigned_to": person, "snooze_until": snooze, "message": message, "updated_at": now})
    store.archive([store.FILES["organisation"]], f"checks {status}")
    store.write_sheet("organisation", "condition_checks", new, mode="append")
    log = ui.ROOT / "output" / "notifications_log.csv"
    new.assign(email=staff.set_index("person_id")["email"].get(person, "") if person else "").to_csv(
        log, mode="a", header=not log.exists(), index=False)


tabs = st.tabs([f"Overdue ({len(late)})", f"Due in the next 30 days ({len(soon)})"])
for tab, df, key in ((tabs[0], late, "late"), (tabs[1], soon, "soon")):
    with tab:
        if df.empty:
            st.markdown('<div class="panel-note">Nothing to do here.</div>', unsafe_allow_html=True)
            continue
        left, right = st.columns([2.2, 1])
        with left, st.container(border=True):
            ui.widget_head("Apartments to check")
            ev = st.dataframe(table(df), hide_index=True, width="stretch", height=38 + 35 * min(len(df), 12),
                              on_select="rerun", selection_mode="multi-row", key=f"tbl_{key}")
            sel = df.iloc[ev.selection.rows] if ev.selection.rows else df.iloc[0:0]
        with right, st.container(border=True):
            ui.widget_head("Request a check")
            if len(sel):
                person = st.selectbox("Send to", staff["person_id"], format_func=lambda p: f"{names[p]}, {staff.set_index('person_id').loc[p, 'role']}",
                                      key=f"who_{key}")
                lines = "\n".join(f"- {r.unit_id}, {r.postal_code} {r.municipality}, due {ui.day(r.due_date)}" for r in sel.itertuples())
                msg = st.text_area("Message", key=f"msg_{key}_{'_'.join(sel['unit_id'])}", height=170,
                                   value=f"Hello {names[person].split()[0]}\n\nPlease carry out the yearly condition check "
                                         f"(kitchen, bathroom, floors, walls, appliances) for:\n{lines}\n\nThank you, Portfolio management")
                if st.button("Assign and send", type="primary", icon=":material/send:", key=f"send_{key}", width="stretch"):
                    record(sel, "assigned", msg, person)
                    email = staff.set_index("person_id").loc[person, "email"]
                    st.session_state["mailto"] = f"mailto:{email}?subject={quote('Condition check')}&body={quote(msg)}"
                    st.session_state["flash"] = f"{len(sel)} checks assigned to {names[person]}"
                    st.rerun()
                c = st.columns(2)
                if c[0].button("Done", icon=":material/task_alt:", key=f"done_{key}", width="stretch", help="Check carried out"):
                    record(sel, "done", "checked")
                    st.session_state["flash"] = f"{len(sel)} checks done. Record the survey in the apartment profile."
                    st.rerun()
                if c[1].button("Snooze", icon=":material/snooze:", key=f"snooze_{key}", width="stretch", help="Hide for 7 days"):
                    record(sel, "snoozed", snooze=pd.Timestamp.today().normalize() + pd.Timedelta(days=7))
                    st.rerun()
                if len(sel) == 1 and st.button("Open apartment", icon=":material/open_in_new:", key=f"open_{key}", width="stretch"):
                    ui.open_apartment(sel.iloc[0]["unit_id"])
            if st.session_state.get("mailto"):
                st.link_button("Open the message in your mail app", st.session_state.pop("mailto"), icon=":material/mail:")

