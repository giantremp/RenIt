"""FLFG RenIt cockpit.  Run: streamlit run app.py

Reads one data source, output/data.xlsx, written by the notebooks 01 to 04.
Sign in per role (showcase of access control): Portfolio management and Family see different pages."""
import hashlib

import streamlit as st

st.set_page_config(page_title="FLFG RenIt", page_icon="assets/flfg_mark_dark.svg", layout="wide")

PM, FAMILY = "Portfolio management", "Family"
SECRET_KEY = {PM: "portfolio_management", FAMILY: "family"}


def password_ok(role, password):
    """Compare the salted hash of the password with .streamlit/secrets.toml (no password in the code)."""
    try:
        acc = st.secrets["access"]
    except (KeyError, FileNotFoundError):
        st.error("Access is not configured: .streamlit/secrets.toml is missing.")
        return False
    return hashlib.sha256(f"{acc['salt']}:{password}".encode()).hexdigest() == acc[SECRET_KEY[role]]


def login(default_role=PM):
    from cockpit import ui
    st.markdown(ui.CSS, unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid:
        st.write(""); st.write("")
        st.image("assets/flfg_mark_violett.svg", width=56)
        st.markdown('<div class="page-title">FLFG RenIt</div><div class="panel-note" style="font-size:14px">Sign in to your view. '
                    'Each view has its own password.</div>', unsafe_allow_html=True)
        with st.form("login"):
            role = st.segmented_control("View", [PM, FAMILY], default=default_role)
            pw = st.text_input("Password", type="password")
            if st.form_submit_button("Sign in", type="primary", width="stretch"):
                if role and password_ok(role, pw):
                    st.session_state["auth_role"] = role
                    st.session_state["role"] = role
                    st.rerun()
                else:
                    st.error("Wrong password for this view.")
        st.markdown('<div class="panel-note">Demo: the access check shows how views are separated. It is not a real security layer.</div>',
                    unsafe_allow_html=True)


role = st.session_state.get("auth_role")
if role not in (PM, FAMILY):
    st.navigation([st.Page(lambda: login(st.session_state.get("want_role", PM)), title="Sign in", icon=":material/lock:")]).run()
    st.stop()

st.logo("assets/flfg_logo_dark.svg", size="large", icon_image="assets/flfg_mark_dark.svg")   # after sign in only
apartment = st.Page("cockpit/views/apartment.py", title="Apartment", icon=":material/home:", visibility="hidden")
PAGES = {
    PM: [st.Page("cockpit/views/overview.py", title="Overview", icon=":material/dashboard:", default=True),
         st.Page("cockpit/views/renovation.py", title="Renovation cockpit", icon=":material/construction:"),
         st.Page("cockpit/views/portfolio.py", title="Current portfolio", icon=":material/apartment:"),
         st.Page("cockpit/views/market.py", title="Market analysis", icon=":material/query_stats:"),
         st.Page("cockpit/views/add_property.py", title="Add property", icon=":material/add_home_work:"),
         st.Page("cockpit/views/data_management.py", title="Data management", icon=":material/database:"),
         st.Page("cockpit/views/notifications.py", title="Notifications", icon=":material/notifications:", visibility="hidden"),
         apartment],
    FAMILY: [st.Page("cockpit/views/family_performance.py", title="Portfolio performance", icon=":material/trending_up:", default=True),
             st.Page("cockpit/views/family_optimization.py", title="Portfolio optimization", icon=":material/savings:"),
             st.Page("cockpit/views/family_portfolio.py", title="Current portfolio", icon=":material/holiday_village:"),
             apartment],
}
nav = st.navigation({role: PAGES[role]})       # only the pages of the signed in role exist in this session


@st.dialog("Switch view")
def switch_view(target):
    st.markdown(f"Enter the password of the view **{target}**.")
    pw = st.text_input("Password", type="password", key="switch_pw")
    if st.button("Switch", type="primary"):
        if password_ok(target, pw):
            st.session_state["auth_role"] = st.session_state["role"] = target
            st.session_state.pop("unit", None)
            st.rerun()
        else:
            st.error("Wrong password.")


with st.sidebar:  # bottom of the sidebar, apart from the pages
    other = FAMILY if role == PM else PM
    st.caption(f"Signed in: {role}")
    c = st.columns(2)
    if c[0].button(other, icon=":material/swap_horiz:", width="stretch", help=f"Switch to the view {other}"):
        switch_view(other)
    if c[1].button("Sign out", icon=":material/logout:", width="stretch"):
        for k in ("auth_role", "role", "unit", "flt"):
            st.session_state.pop(k, None)
        st.rerun()
if st.session_state.get("flash"):
    st.toast(st.session_state.pop("flash"), icon=":material/check_circle:")
nav.run()
