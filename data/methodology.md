# Methodology — Geospatial Policy Intelligence Platform Dataset

**Generated:** 2026-06-24
**Coverage:** 28 States + 8 Union Territories = 36 rows
**Governing rule:** No fabrication. Verified anchors are filled; volatile or
unverified values are `NULL` with a named official portal to fill them from.

## 1. What is filled vs. what is NULL

| Block | Fields | Status | Source |
|---|---|---|---|
| Demographics | population, literacy_rate, urban_population_pct, sex_ratio, area_sq_km, population_density | **Filled** (Census 2011) | Census of India 2011 — latest *completed* census (Census 2027 enumeration is ongoing; no figures yet) |
| Forest | forest_cover_pct | **Partly filled** (3 of 36 — only FSI/PIB-published figures) | FSI ISFR 2023; remaining rows `NULL` → fill from ISFR 2023 Vol II |
| SDG | sdg_score | **Filled** (all 36) | NITI Aayog SDG India Index 2023-24 (4th edition), cross-validated |
| Classifications | geography_type, economy_type, hazard_profile, climate_risk_profile, major_crops | **Filled** (derived) | Framework taxonomy + NDMA/IMD/CWC/GSI/MoA |
| Unsourced ratings | major_industries, tourism/startup/digital-governance strength | **NULL** (removed in v2: hand-assigned, no documented source) | Fill only from a documented official source |
| Recommendations | recommended_* | **Filled** (derived) | Framework logic (Section 4 below) |
| Volatile economics | gsdp_rs_crore, per_capita_income_rs, internet_penetration_pct, ease_of_doing_business_rank | **NULL** | Fill from MOSPI / RBI / TRAI / DPIIT (these change yearly) |
| Readiness | geospatial_readiness_category | **Always NULL** in seed | By design — a readiness tier may exist only as a real in-app user submission |

## 2. Confidence levels

- **High (H):** Established public record I can state precisely (e.g., population
  of major states, ISO codes, area of large states, anchor literacy figures).
- **Medium (M):** Subject to bifurcation/re-tabulation (Andhra Pradesh/Telangana,
  Jammu & Kashmir/Ladakh, merged Dadra & Nagar Haveli and Daman & Diu), decimal-
  precision figures (literacy/urban%/sex-ratio), or derived classifications.
  **Verify against the primary table before publishing.**
- **Derived:** Rule-based output of the framework, not a measured statistic.

Per-field confidence is in `data_dictionary.csv`; per-row demographic and
classification confidence are columns in `state_reference.csv`.

## 3. Known data-quality notes (read before publishing)

1. **Census 2011 is the reference.** Census 2027 Phase I (house-listing) began
   1 Apr 2026; population enumeration reference date is 1 Mar 2027. Refresh all
   demographics when 2027 figures publish.
2. **Andhra Pradesh & Telangana** figures are post-bifurcation re-tabulations of
   Census 2011 (state formed 2 Jun 2014) — Medium confidence.
3. **Jammu & Kashmir / Ladakh** were reorganised into two UTs (31 Oct 2019);
   areas are contested (PoK/Aksai Chin) — treat `area_sq_km` as administered-area
   approximations, Medium confidence. Ladakh literacy/urban% left `NULL`.
4. **Dadra & Nagar Haveli and Daman & Diu** were merged into one UT (26 Jan 2020);
   population/area are summed from the two former UTs — Medium confidence.
5. **Manipur** Census 2011 population (2,855,794) was later partly revised; verify.
6. **forest_cover_pct** is filled for only the three States/UTs whose exact ISFR
   2023 percentage was published verbatim by FSI/PIB — Lakshadweep 91.33, Mizoram
   85.34, Andaman & Nicobar 81.62. The complete per-State/UT percentage table
   exists only in ISFR 2023 **Volume II**
   (https://fsi.nic.in/uploads/isfr2023/isfr_book_eng-vol-2_2023.pdf), which is not
   machine-readable and disallows automated access. Secondary aggregators were
   **not** used because they conflicted with the official figures (e.g. one
   reported Mizoram at 88.03% vs the official 85.34%) or republished ISFR-2021
   numbers mislabelled as 2023. The remaining 33 rows are therefore `NULL` by
   design — **not guessed**. To complete them, read the State/UT forest-cover
   table in ISFR 2023 Vol II and divide forest cover (sq km) by geographical area.
7. **sdg_score** is filled for all 36 States/UTs from the NITI Aayog SDG India
   Index 2023-24 (4th edition). The full list was cross-validated: every value is
   consistent with the officially reported anchors (Kerala & Uttarakhand 79 top;
   Bihar 57 lowest; Jharkhand 62; Nagaland 63 — also confirmed by Nagaland's own
   DIPR; Meghalaya 63; UT toppers Chandigarh 77, J&K/Puducherry 74, A&N/Delhi 70),
   with the published score ranges (States 57–79, UTs 65–77), and with the "new
   Front-Runner (≥65)" list. `sdg_confidence` is **H** for the cross-source-verified
   anchors and **M** for the remaining single-table values (verify against the
   NITI PDF before publishing). Goal 14 is excluded from the composite by NITI, as
   it applies only to the nine coastal States.
7. **geography_type** is a *primary* class; multi-hazard/multi-geography nuance is
   carried in `hazard_profile` and used by the recommendation engine.
8. Island UTs (A&N, Lakshadweep) are reclassified from the original seed's
   "Coastal" to **"Island Territory"** to match the framework taxonomy.

## 4. Recommendation logic (framework-traceable)

`recommended_geospatial_focus_areas` = union of:
- **geography_type** baseline: Mountainous→{Landslide Monitoring, Watershed
  Management, Forest Monitoring, Transport Planning}; Coastal→{Coastal Zone
  Management, Fisheries, Mangrove Monitoring, Cyclone Preparedness}; Arid→
  {Groundwater Mapping, Drought Monitoring, Desertification Tracking, Watershed};
  Flood Prone→{Flood EWS, Floodplain Zoning, River Morphology, Risk Assessment};
  Plateau→{Mineral & Resource Mapping, Watershed, Forest Monitoring, Land Use};
  Island→{Coastal Zone Mgmt, Marine Resource Mapping, Cyclone & Tsunami Prep,
  Connectivity}; Mixed→{Land Use, Watershed, Infrastructure, Disaster Risk}.
- **economy_type** overlay: Agricultural→Precision Agriculture / Crop Monitoring /
  Irrigation Planning / Soil Health; Industrial→Logistics / Utility Mapping /
  Infrastructure; Technology & Services→Digital Twins / Smart Cities / Urban GIS;
  Tourism→Tourism Circuit / Heritage Mapping; Resource Based→Mineral / Mine
  Reclamation / Utility Mapping.
- **hazard overlay** (if cyclone/flood/earthquake/landslide/tsunami/drought/GLOF
  present): + Early Warning Systems, Risk Assessment, Climate Adaptation.
- **urbanization overlay** (urban_population_pct ≥ 40): + Digital Twins, Smart
  Cities, Urban GIS.

`recommended_citizen_use_cases` and `recommended_entrepreneurship_opportunities`
are keyed off geography_type per the framework's citizen-impact and
entrepreneurship components.

## 5. Update-frequency notes

| Field group | Cadence | Trigger to refresh |
|---|---|---|
| Demographics | Decennial | Census 2027 release |
| Forest cover | Biennial | Next ISFR |
| SDG score | ~Biennial | Next SDG India Index |
| GSDP / per-capita | Annual | MOSPI/RBI annual release |
| Internet penetration | Monthly–Quarterly | Latest TRAI report |
| EoDB rank | Periodic | Next DPIIT BRAP |
| Classifications & recommendations | On framework revision | New framework PDF |

## 6. Ingestion contract

`state_reference.csv` is UTF-8, comma-delimited, one row per State/UT, header row
present, multi-value cells separated by `"; "`. Treat the literal string `NULL`
as missing (`pd.read_csv(..., na_values=["NULL"])`). `state_code` (ISO 3166-2:IN)
is the stable join key.
