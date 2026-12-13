"""A second, smaller demo portfolio in the same format, in other municipalities (for Data management, New portfolio).

Eight buildings, 58 apartments: Zürich Kreis 1, Kloten, Dietikon, Wädenswil, Küsnacht, Stäfa, Eglisau and Marthalen are not in
the FLFG portfolio. Rooms come from the room programs of our apartment types (same rule as Add property), rents lie below the
market rent of the location, condition and status vary, a few condition checks fall due in December 2026.
Writes portfolio.xlsx and tenants.xlsx to the folder given (default: output/demo_portfolio). The models are created on upload.

usage: python tools/make_demo_portfolio.py [folder]"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import store  # noqa: E402

rng = np.random.default_rng(2027)
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "output" / "demo_portfolio"

# building: municipality, postal code, location class, year, address, apartments per storey, storeys above ground
BUILDINGS = [
    ("Zürich", 8001, "zurich_k01", 1896, "Rennweg 21", 2, 3, (47.3725, 8.5385)),
    ("Kloten", 8302, "agglomeration", 1972, "Schaffhauserstrasse 88", 3, 4, None),
    ("Dietikon", 8953, "agglomeration", 1986, "Zürcherstrasse 140", 3, 4, None),
    ("Wädenswil", 8820, "lake", 1964, "Seestrasse 52", 2, 4, None),
    ("Küsnacht", 8700, "lake", 2004, "Obere Dorfstrasse 9", 2, 3, None),
    ("Stäfa", 8712, "lake", 1979, "Goethestrasse 14", 2, 3, None),
    ("Eglisau", 8193, "rural", 1991, "Untergass 6", 2, 2, None),
    ("Marthalen", 8460, "rural", 1958, "Hauptstrasse 31", 2, 2, None),
]
MIX = {1.5: (34, 0.08), 2.5: (58, 0.22), 3.5: (78, 0.34), 4.5: (102, 0.26), 5.5: (124, 0.10)}   # m² and share


def market_m2(lc, rooms):
    mr = pd.read_excel(ROOT / "data" / "market_data.xlsx", sheet_name="market_rent")
    m = mr[mr["location_class"] == lc]
    rc = min(max(int(rooms), 2), 4)
    hit = m[m["rooms_class"].astype(str) == str(rc)]
    return float((hit if len(hit) else m)["rent_chf_m2_month"].median())


def condition(year):
    """Older buildings and older fit outs are more worn: 1 poor to 5 new."""
    base = 4.3 - (2026 - year) / 45
    return int(np.clip(round(rng.normal(base, 0.9)), 1, 5))


def main():
    cur = store.current_context()
    mun = store.municipalities().set_index("municipality")
    # templates from our apartment types; the current keys are relabelled so that the new keys start at B01.W01
    ctx = {"portfolio.room": cur["portfolio.room"], "portfolio.unit": cur["portfolio.unit"].assign(building_id="template"),
           "portfolio.building": pd.DataFrame(columns=["building_id", "construction_year"]),
           "portfolio.apartment_screening": pd.DataFrame(columns=["screening_id"]), "tenants.rent_roll": pd.DataFrame(columns=["tenant_id"])}
    books = {k: [] for k in ("building", "unit", "room", "apartment_screening", "rent_roll")}
    for i, (name, plz, lc, year, street, per_storey, storeys, latlon) in enumerate(BUILDINGS, start=1):
        bid = f"B{i:02d}"
        m = mun.loc[name]
        lat, lon = latlon or (m["lat"] + rng.normal(0, 0.002), m["lon"] + rng.normal(0, 0.002))
        e, n = store.wgs84_to_lv95(lat, lon)
        building = {"new": True, "building_id": bid, "address": street, "postal_code": str(plz), "municipality": name,
                    "bfs_nr": int(m["bfs_nr"]), "location_class": lc, "construction_year": year, "lv95_e": e, "lv95_n": n}
        apts = []
        for s in range(storeys):
            storey = "EG" if s == 0 else f"OG{s:02d}"
            for _ in range(per_storey):
                rooms = float(rng.choice(list(MIX), p=[v[1] for v in MIX.values()]))
                m2 = round(MIX[rooms][0] * rng.uniform(0.88, 1.15))
                status = rng.choice(["occupied", "notice_given", "vacant"], p=[0.86, 0.09, 0.05])
                lease = pd.Timestamp(int(rng.integers(max(year, 2003), 2026)), int(rng.integers(1, 13)), 1)
                below = rng.uniform(0.70, 0.96) if lease.year < 2020 else rng.uniform(0.88, 1.0)   # long leases lag the market
                rent = round(m2 * market_m2(lc, rooms) * below / 5) * 5
                kit, bath = condition(year), condition(year)
                apts.append(dict(storey=storey, rooms=rooms, rentable_m2=m2, balcony=bool(rng.random() < 0.8 or year > 1990),
                                 status=status, rent_chf_month=None if status == "vacant" else rent,
                                 lease_start=None if status == "vacant" else lease,
                                 move_out=pd.Timestamp("2027-03-31") if status == "notice_given" else None,
                                 kitchen=kit, bathroom=bath, flooring=condition(year), walls_ceilings=condition(year),
                                 appliances=min(kit, condition(year)), wardrobes=bool(rng.random() < 0.5)))
        apts = pd.DataFrame(apts)
        assert not store.validate_new_apartments(apts)
        survey = (pd.Timestamp("2025-12-05") + pd.Timedelta(days=int(i * 41))) if i > 2 else pd.Timestamp(f"2025-12-{8 + i * 4:02d}")
        rows = store.build_new_property(building, apts, survey.strftime("%Y-%m-%d"), ctx)
        for k, df in rows.items():
            books[k.split(".")[1]].append(df)
            if k not in ("portfolio.room", "portfolio.unit"):          # keys of the new portfolio continue from building to building
                ctx[k] = pd.concat([ctx[k], df], ignore_index=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(OUT / "portfolio.xlsx") as xw:
        for sh in ("building", "unit", "room", "apartment_screening"):
            pd.concat(books[sh], ignore_index=True).to_excel(xw, sheet_name=sh, index=False)
    with pd.ExcelWriter(OUT / "tenants.xlsx") as xw:
        pd.concat(books["rent_roll"], ignore_index=True).to_excel(xw, sheet_name="rent_roll", index=False)
    u = pd.concat(books["unit"])
    print(f"{OUT}: {len(BUILDINGS)} buildings, {len(u)} apartments, {len(pd.concat(books['room']))} rooms")


if __name__ == "__main__":
    main()
