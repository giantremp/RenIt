"""Tests of the cockpit and the write layer.  Run: python test_cockpit.py

1 login: wrong password stays on the sign in page, right password opens the role
2 every page renders without an error (both roles), apartment profile in 2D and 3D
3 filters: the KPIs of a filtered page equal a hand calculation on the same units
4 data dictionary: all inputs pass, IDs and rooms of a new apartment are generated correctly
The end to end test of adding a building (with rollback) is in tools/demo_add_building.py."""
import warnings
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent
APP = str(ROOT / "app.py")
errors = 0


def check(name, ok, detail=""):
    global errors
    errors += 0 if ok else 1
    print(f"{'ok  ' if ok else 'fail'} {name} {detail}")


# 1 login
def sign_in(pw, view=None):
    at = AppTest.from_file(APP, default_timeout=120).run()
    if view:
        at.get("button_group")[0].set_value(view)
    at.text_input[0].input(pw)
    at.button[0].click()
    return at.run()


at = sign_in("wrong")
check("login: wrong password refused", "auth_role" not in at.session_state and len(at.error) == 1)
at = sign_in("family")
check("login: family password does not open portfolio management", "auth_role" not in at.session_state)
at = sign_in("pm")
check("login: pm opens portfolio management", at.session_state["auth_role"] == "Portfolio management")
at = sign_in("family", "Family")
check("login: family opens family", at.session_state["auth_role"] == "Family")

# 2 pages
PAGES = {"Portfolio management": ["overview", "portfolio", "renovation", "market", "add_property", "data_management", "notifications"],
         "Family": ["family_performance", "family_optimization", "family_portfolio"]}
for role, pages in PAGES.items():
    for page in pages:
        at = AppTest.from_file(APP, default_timeout=120)
        at.session_state["auth_role"] = role
        at.run(); at.switch_page(f"cockpit/views/{page}.py"); at.run()
        check(f"{role:22} {page:20}", not at.exception, [e.value for e in at.exception][:1])
# apartment list: by default every apartment is shown, the net yield filter spans the data
at = AppTest.from_file(APP, default_timeout=120)
at.session_state["auth_role"] = "Portfolio management"
at.run(); at.switch_page("cockpit/views/portfolio.py"); at.run()
sl = [x for x in at.slider if "yield" in x.label]
n_all = len(pd.read_excel(ROOT / "output" / "data.xlsx", sheet_name="units"))
ymax = pd.read_excel(ROOT / "output" / "data.xlsx", sheet_name="units")["net_yield"].max() * 100
check("apartment list shows all apartments", len(at.dataframe[0].value) == n_all and sl and sl[0].max >= ymax,
      f"{len(at.dataframe[0].value)} of {n_all}, slider up to {sl[0].max if sl else None} %")

# required return: the family sets it, value created and selection follow (base case 4 % = data.xlsx)
for rr, n_expected in ((4.0, 17), (6.0, 17), (7.0, 15)):
    at = AppTest.from_file(APP, default_timeout=120)
    at.session_state["auth_role"] = "Family"
    at.session_state["fam_cap"] = 2_000_000
    at.session_state["fam_rr"] = rr
    at.run(); at.switch_page("cockpit/views/family_optimization.py"); at.run()
    rows = " ".join(m.value for m in at.markdown)
    check(f"family required return {rr:.1f} %", not at.exception and f"{n_expected} of {n_expected}" in rows,
          [e.value for e in at.exception][:1])
# the button for all profitable renovations funds every one of them
at = AppTest.from_file(APP, default_timeout=120)
at.session_state["auth_role"] = "Family"; at.session_state["fam_cap"] = 100_000
at.run(); at.switch_page("cockpit/views/family_optimization.py"); at.run()
[b for b in at.button if b.label == "All profitable renovations"][0].click(); at.run()
check("family sees the ranked apartments", any("Selected apartments" in m.value for m in at.markdown) and len(at.dataframe) >= 1)
check("all profitable renovations: 17 of 17", "17 of 17" in " ".join(m.value for m in at.markdown), at.session_state["fam_cap"])
# renovation cockpit: own capital, all profitable renovations, back to the released amount
at = AppTest.from_file(APP, default_timeout=120)
at.session_state["auth_role"] = "Portfolio management"
at.run(); at.switch_page("cockpit/views/renovation.py"); at.run()
at.number_input(key="capital").set_value(100_000).run()
own = "4 of 17" in " ".join(m.value for m in at.markdown)
[b for b in at.button if b.label == "All profitable renovations"][0].click(); at.run()
every = "17 of 17" in " ".join(m.value for m in at.markdown)
[b for b in at.button if b.label == "Released by the family"][0].click(); at.run()
check("renovation cockpit: capital can be changed", own and every and not at.exception, at.session_state["capital"])
for role in PAGES:
    for unit in ("B01.W02", "B12.W03"):
        at = AppTest.from_file(APP, default_timeout=120)
        at.session_state["auth_role"] = role
        at.session_state["unit"] = unit
        at.run(); at.switch_page("cockpit/views/apartment.py"); at.run()
        check(f"{role:22} apartment {unit} 3D", not at.exception, [e.value for e in at.exception][:1])
        at.session_state[f"lay_{unit}"] = "2D"
        at.run()
        check(f"{role:22} apartment {unit} 2D", not at.exception, [e.value for e in at.exception][:1])
at = AppTest.from_file(APP, default_timeout=120)
at.session_state["auth_role"] = "Portfolio management"
at.session_state["unit"] = "B01.W02"
at.session_state["scope_B01.W02"] = "In the building"
at.run(); at.switch_page("cockpit/views/apartment.py"); at.run()
check("apartment in the building 3D", not at.exception, [e.value for e in at.exception][:1])
at.session_state["compat_B01.W02"] = True
at.run()
check("apartment simple view (no WebGL)", not at.exception, [e.value for e in at.exception][:1])

# 3 filters: Overview KPIs for City of Zürich against a hand calculation
import renit as rn  # noqa: E402
u = pd.read_excel(ROOT / "output" / "data.xlsx", sheet_name="units")
k = pd.read_excel(ROOT / "output" / "data.xlsx", sheet_name="kpis").set_index("kpi")["value"]
city = u[u["location_class"].str.startswith("zurich_k")]
rent = 12 * city.loc[city["occupancy_status"] != "vacant", "current_rent_chf_month"].sum()
hand = rent * (1 - float(k["opex_share_non_recoverable"])) / city["value_chf"].sum()
at = AppTest.from_file(APP, default_timeout=120)
at.session_state["auth_role"] = "Portfolio management"
at.session_state["flt"] = {"region": ["City of Zürich"], "municipality": [], "building_id": [], "type": [], "rating": [], "status": []}
at.run()
kpi_html = " ".join(m.value for m in at.markdown if 'class="kpi' in m.value)
check("filter City of Zürich: net yield", f"{hand * 100:.1f} %" in kpi_html, f"hand {hand:.4f}")
check("filter City of Zürich: annual rent", f"CHF {rent / 1e6:,.2f}m" in kpi_html, f"hand {rent:,.0f}")
q = rn.portfolio_kpis(u, float(k["opex_share_non_recoverable"]))
check("portfolio KPIs = pipeline KPIs", abs(q["net_yield"] - k["net_yield"]) < 1e-9 and abs(q["rent_roll_chf_year"] - k["rent_roll_chf_year"]) < 1e-6)

# 4 data dictionary and generated rows
import store  # noqa: E402
ctx = store.current_context()
bad = [f"{b}.{s}" for b, sh in store.SCHEMA.items() for s in sh
       if len(f := store.check_sheet(b, s, ctx[f"{b}.{s}"], ctx)) and (f["severity"] == "blocking").any()]
check("all inputs pass the data dictionary", not bad, bad)
apts = pd.DataFrame([dict(storey="OG01", rooms=4.5, rentable_m2=101, balcony=True, status="occupied", rent_chf_month=2600,
                          lease_start="2024-04-01", kitchen=2, bathroom=3, flooring=4, walls_ceilings=3, appliances=3, wardrobes=False)])
rows = store.build_new_property({"new": False, "building_id": "B05", "construction_year": 1964}, apts, "2026-12-11", ctx)
r = rows["portfolio.room"]
check("new apartment: next key in the building", rows["portfolio.unit"]["unit_id"].iloc[0] == store.next_unit_numbers(ctx["portfolio.unit"], "B05", 1)[0])
check("new apartment: rentable rooms add up to the area", abs(r.loc[r["rentable"], "net_area_m2"].sum() - 101) < 0.01)
check("new apartment: rows pass the dictionary", len(store.check_new_rows(rows)) == 0)
check("missing rent is refused", len(store.validate_new_apartments(apts.assign(rent_chf_month=None))) == 1)
ev0 = pd.read_excel("output/data.xlsx", sheet_name="option_eval")
none = rn.select_and_rank(ev0.assign(passed=False))            # a portfolio in good condition: nothing passes
check("no renovation pays off: empty list, zero capital", none.empty and rn.capital_scenarios(none)["capex_used_chf"].sum() == 0)
print(f"\n{errors} errors")
raise SystemExit(1 if errors else 0)
