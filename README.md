# FLFG RenIt, from the model to the cockpit (V6.3, submission)

Which renovation adds value in each apartment, and where should this year's capital go?
The notebooks 01 to 04 turn the IFC models and the Excel sources in `data/` into one data source, `output/data.xlsx`.
The cockpit reads this file and nothing else.

## Submission
| Deliverable | Where |
|---|---|
| Notebook 01 extraction | `notebooks/01_extraction.ipynb` |
| Notebook 02 processing | `notebooks/02_processing.ipynb` |
| Notebook 03 curated | `notebooks/03_curated.ipynb` |
| Notebook 04 quality gate | `notebooks/04_quality_gate.ipynb` |
| One data source, written by the notebooks | `output/data.xlsx` |
| Dashboard | https://flfg-renit.streamlit.app/ (sign in `pm` or `family`) |

## Online cockpit (Streamlit Community Cloud)
1. Push this folder to a GitHub repository. `.gitignore` keeps the passwords file and local folders out.
2. On share.streamlit.io: Create app, choose the repository, branch `main`, main file `app.py`, Python 3.12.
3. Advanced settings, Secrets: paste the content of `.streamlit/secrets.toml`.
4. Deploy. The cockpit reads `output/data.xlsx` from the repository; changes made online last until the app restarts.

## Setup (once, as in course session 1)
```
python -m venv .venv
.venv\Scripts\activate          (macOS: source .venv/bin/activate)
pip install -r requirements.txt
```

## Run
| What | Command |
|---|---|
| Notebooks 01 to 04 in order, with run log | `python run_pipeline.py` |
| Same, and save the outputs in the notebooks (for the submission) | `python run_pipeline.py --notebooks` |
| Also draw the cockpit sketch (05) | `python run_pipeline.py --preview` |
| IFC for buildings without one (normally done by the pipeline) | `python tools/make_ifc.py` |
| Cockpit | `streamlit run app.py` |
| Tests of the cockpit and the write layer | `python test_cockpit.py` |
| End to end test, new building and blocked change (on a copy) | `python tools/demo_add_building.py` |
| End to end test, new portfolio and restore (on a copy) | `python tools/demo_new_portfolio.py` |
| Import a Wüest Partner Data Portal export | `python tools/import_wuest_partner.py data/raw/wuest_partner/<file>.xlsx` |
| Second demo portfolio (8 buildings in other municipalities) | `python tools/make_demo_portfolio.py` |

Each notebook can also be opened and run on its own (Run All), as long as the notebook before it has run once.

Sign in (shows separated views, not real security): Portfolio management `pm`, Family `family`.
The passwords are stored as salted hashes in `.streamlit/secrets.toml`, not in the code.

## Notebooks and folders
```
data/                      only people edit here, in Excel or through the cockpit
  ifc/B01.ifc ... B24.ifc  the source model, one IFC per building
  portfolio.xlsx, tenants.xlsx, market_data.xlsx, renovation_parameters.xlsx, model_parameters.xlsx, organisation.xlsx

notebooks/
  01_extraction.ipynb      look at the sources, compare the keys, IFC rooms and buildings as tables, 3D geometry
  02_processing.ipynb      rooms to units, market rents, measures, options, NPV, ranking (KPI tree v6.1)
  03_curated.ipynb         tables for the cockpit: apartments with rating, value and decision, buildings, KPIs, geometry
  04_quality_gate.ipynb    rules B1 to B8 (blocking) and R1 to R8 (review), then data.xlsx
  05_cockpit_preview.ipynb optional sketch of the cockpit with matplotlib

output/
  01_extracted             rooms_raw, buildings_raw (parquet), sources.pkl, ifc_cache, geometry (one JSON per building)
  02_processed             one pickle per table of 02
  03_curated               one pickle per table of 03
  data.xlsx                written by 04 only if no rule blocks; every sheet is an Excel table (Lakehub, Power BI)
  dq_findings.csv          findings of the last gate, also when it blocked
  runs/<run_id>            run_info.json (trigger, input hashes, seconds per notebook, gate, rows), dq_findings.csv, kpis.csv
  kpis_history.csv         the KPIs of every successful run
```
Every notebook reads only what the one before it wrote. The IFC models are written once: only a building without a model
(just bought, or a new portfolio without models) gets one from its room list. An unchanged model is not parsed again
(cache in `output/01_extracted/ifc_cache`) and its geometry is not exported again. A run takes about 5 seconds.

## Sheets of data.xlsx
| Sheet | Key | Used for |
|---|---|---|
| kpis | kpi | KPI tiles |
| buildings | building_id | map, buildings |
| units | unit_id | condition, rent gap, decision per apartment |
| rooms | room_key, global_id | layout, SIA 416, room value |
| area_schedule | use | area by SIA 416 |
| option_eval | unit_id and option_id | options per apartment |
| recommendation | rank | capital input: funded if cum_capex_chf <= capital |
| capital_scenarios | capital_chf | capital steps for tools without an input field |
| market, asking_rents, market_analysis, market_by_rooms | location_class, bfs_nr | market rents and market analysis |
| premium_by_plz, comparables | postal_code, comp_id | listings behind L3 |
| geometry | building_id and key | 3D view of the apartment |
| dq_findings | key and check | data quality |
| assumptions, data_dictionary | assumption_id, file and column | transparency |

## Write layer (store.py)
Every change from the cockpit takes the same path:
1. check the rows or the file against the data dictionary (`store.SCHEMA`: columns, types, required, keys, value lists, links)
2. archive the files that change to `data/_archive/<time>_<reason>/` (for a new portfolio also the IFC models)
3. write to `data/` (append, update by key, or replace)
4. run the notebooks; if the quality gate blocks, the archived files come back and the notebooks run again.

Surveys add rows, the latest survey per apartment counts, so the history stays.
Keys are generated: building B25, apartment B25.W01, room B25.EG.W01.01, cellar B25.UG01.W01.00, tenant T1261, survey S01624.
Rooms of a new apartment come from the most frequent room program of the same type in the portfolio, scaled to its area.
A new portfolio (Data management, New portfolio) needs portfolio.xlsx and tenants.xlsx, optionally one IFC per building.

## Cockpit
| View | Page | What it does |
|---|---|---|
| Portfolio management | Overview | performance of the selection (click a location, type, rating or building on the map); renovation potential |
| Portfolio management | Renovation cockpit | capital, invest or hold, selected apartments |
| Portfolio management | Current portfolio | KPIs and list of the selection; a click opens the apartment |
| Portfolio management | Apartment | profile, layout in 2D or 3D, renovation evaluation, condition, new survey |
| Portfolio management | Market analysis | only municipalities where we own apartments |
| Portfolio management | Add property | new building with its apartments; required fields, generated keys, check, save |
| Portfolio management | Data management | what to do with new information; upload with check; history, versions and dictionary folded away |
| Portfolio management | Notifications (bell) | condition checks overdue and due in the next 30 days; assign, message, done, snooze |
| Family | Portfolio performance | net yield, net income, value, occupancy, income by location, rents below market, condition |
| Family | Portfolio optimization | enter an amount: return, value created, added rent, payback, where the money goes; release the capital |
| Family | Current portfolio | portfolio mix and list of apartments |

Targets: the steering KPIs are shown against their targets from `data/model_parameters.xlsx` (net yield 3.3 % and occupancy 99 %,
both assumptions to confirm; kitchen or bath poor at most 14 % of the apartments by 2030).
Required return: base case 4 % (discount rate of the NPV and return hurdle). The family can calculate another rate on Portfolio
optimization; released together with the capital, the Renovation cockpit uses it too. data.xlsx keeps the base case.
Filters: a click on a chart, a map area or a legend entry filters the page, a second click on the legend shows all again.
Overview (part 1), Current portfolio, Market analysis, Portfolio performance and the family Current portfolio follow the filter.
The renovation potential, the Renovation cockpit and Portfolio optimization always show the whole portfolio.

Design (Corporate Design v3): one type scale (`ui.TYPE`: page 28, section 21, widget 17, KPI 28, mini 19, body 14, small 12 px),
key KPI top left, legends below the chart, pies for shares and columns for comparisons. Good, fair and poor always have the
same soft colours (#7CB9A5, #B3D6CB, #F0CF97, #D6A378, #D58883); tables use the style of the status column.
Widgets carry a title only, rows of charts are aligned and no widget scrolls, except the apartment list.
Speed: charts are cached per data run and filter (`ui.cached_chart`); data.xlsx is read once per run (python-calamine if installed).

## Market data Wüest Partner (S12)
`data/market_data.xlsx`, sheet `asking_rents`: asking rent quantiles q10 to q90 per municipality (bfs_nr), period, rooms 1 to 6
(CHF per month) and per m² (CHF per m² and year), all 160 municipalities of Kanton Zürich, 2025-Q3 and 2026-Q3 (export of
10.12.2026, raw file in `data/raw/wuest_partner/`). Used for the market analysis only (assumption M18).
New exports: Data management, upload Market rents (the raw Data Portal format is recognised), or `tools/import_wuest_partner.py`.

## KPI tree in the code
| KPI tree | Rule | Function in renit.py, column |
|---|---|---|
| G1, L10 | condition per category; unit = min(kitchen, bath) | `unit_condition`, l10_condition |
| L1 | statistics: city district all leases * new letting ratio; elsewhere S02 * 1.051 | `market_rent_l1`, l1_chf_month |
| L3 | L1 * (1 + renovation premium from listings) | `renovation_premium`, l3_chf_month |
| L6 | area * value_weight / sum of the unit | `room_value_share`, value_share |
| G2, L4, L5, M0 | quantity * cost; M0 = L4 * (1 - L5) where condition <= 2; eligible if condition <= 2, standard <= 3 or equipment missing | `measure_rows` |
| U, Ra | U = L1 * L6 * L2 * (5 - L10) / 4; Ra = min(L1 + sum U, L3) | `evaluate_options`, U_chf_month, Ra_chf_month |
| AI | sum L5 * L4 * (1 / L8 + (L7 + 2 %) * 0.5 + 1 %) | `art14_factor`, AI_chf_year |
| A | vacant or notice 12 * (Ra - L1); occupied max(0, min(AI, 12 * (Ra - L9))) | A_chf_year |
| C, D, RV, B, T | C = sum L4 - M0; D = L11 * L1 or L11 * L12 * L9; RV linear; B = C / T; T = min(20, shortest L8) | C_chf, D_chf, RV_chf, B_chf_year, T_years |
| G3 | NPV = -C - D + sum A / (1 + L13)^t + RV / (1 + L13)^T | `npv`, npv_chf |
| G4 | vacant or notice: NRY >= 4 % and NPV > 0; occupied: NPV > 0; legal review if Ra > previous rent + 10 % | `nry`, passed, legal_review |
| G5, G6 | best NPV per unit; vacant first, then NPV / C; funded if cum_capex_chf <= capital | `select_and_rank`, `capital_scenarios` |

Hand check in 02: Homework 2 (A 5,400, C 52,200, 20 years, NRY 5.3 %) and rank 1 of the model recalculated line by line.

## Quality gate (04)
Blocking: B1 room key twice, B2 key not Building.Storey.Unit.Room, B3 IFC room differs from the room list, B4 let unit without
rent, B5 kitchen or bath without condition or survey date, B6 unit without L1, B7 unit without rooms, B8 input does not match
the data dictionary.
Review: R1 area below 2 m², R2 rent more than 30 % from L1, R3 survey older than 2 years, R4 legal review, R5 rent capped by L3,
R6 vacant with kitchen or bath <= 2 but no option, R7 implausible listing, R8 municipality without asking rents,
R9 renovation yield above `nry_review_above` (50 %): check the rent assumptions before funding, R10 occupied apartment
passes on a positive NPV only (no return hurdle, legal rent increase).

## Information requirements (course S3, step 1)
| Question | Requirement | Property | Check |
|---|---|---|---|
| Which rooms belong to which apartment? | room key | IfcSpace.Name Building.Storey.Unit.Room | B1, B2 |
| How much area earns rent and value? | use, SIA 416, rentable, net area | beyondBIM Nutzung, SIA416, Vermietbar; NetFloorArea | B3, R1 |
| Where is a component due? | condition and standard per category | apartment_screening | B5, R3 |
| What does the market pay? | L1, premium | market_rent, comparables | B6, R7 |
| What does the tenant pay? | L9, previous rent, status | rent_roll | B4, R2 |

## Course coverage
| Course | Where |
|---|---|
| S1 ifcopenshell, Name split, apartment key = building + unit, cellar in the unit, apartment mix | 01, 02 |
| S2 filter, groupby, pivot_table area schedule by SIA 416, data quality mask and loc | 02, 04 |
| S2 efficiency HNF / GF | partly: the model has no gross areas, HNF share of net area instead |
| S3 six steps, information requirements, model written by a script, re-read and unit check (metre) | tools/make_ifc.py, 01 |
| S3 merge with how="left" and validate, row and NaN checks, calculated columns, KPI patterns | 02, 03 |
| S3 data.xlsx as the contract between processing and cockpit, dashboard as URL | 04, app.py |
| S4 data, notebooks, output; relative paths; translation map; rent area with mask and loc | all notebooks |
| S4 quality gate blocking and review, dq_finding flag, Excel tables, cockpit sketch, filters | 04, 05, app.py |

## Limitations
Portfolio, tenants, conditions and building geometry are synthetic; the IFC holds spaces as boxes (no walls, no openings),
laid out per storey in two rows along a corridor. Listings are asking rents from one day.
Occupied apartments never pass: the Art. 14 VMWG rent increase does not cover the cost, so renovation happens at tenant change.
The capital rule is greedy: each unit keeps its option with the highest NPV. All assumptions: `data/model_parameters.xlsx`, sheet assumptions.
The sign in only separates the views (no user accounts, no encryption). Notifications are logged and opened in the mail app, not sent.
Several people writing at the same moment is not handled (one Excel file per source); a database would be the next step.
