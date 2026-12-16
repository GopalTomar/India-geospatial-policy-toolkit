"""Data-completeness & authenticity checks for the seed dataset."""
import pandas as pd

import config

NA = ["NULL", "", "nan", "NaN"]


def _df():
    return pd.read_csv(config.STATE_REFERENCE_CSV, na_values=NA)


def test_exactly_36_rows():
    assert len(_df()) == 36


def test_unique_state_names():
    df = _df()
    assert df["state_name"].is_unique
    assert df["state_name"].nunique() == 36


def test_forest_numeric_with_source_and_year_where_present():
    df = _df()
    present = df[df["forest_cover_pct"].notna()]
    assert len(present) >= 3  # at least the FSI/PIB-verified figures
    assert pd.to_numeric(present["forest_cover_pct"], errors="coerce").notna().all()
    assert present["forest_cover_pct"].between(0, 100).all()
    assert present["forest_cover_year"].notna().all()
    assert present["forest_cover_source"].notna().all()
    assert (present["forest_cover_source"] == "ISFR 2023").all()


def test_sdg_complete_numeric_with_source():
    df = _df()
    assert df["sdg_score"].notna().all(), "All 36 SDG scores must be present"
    assert pd.to_numeric(df["sdg_score"], errors="coerce").notna().all()
    assert df["sdg_score"].between(0, 100).all()
    assert (df["sdg_source"] == "NITI Aayog SDG India Index 2023-24").all()
    assert df["sdg_year"].notna().all()
    # Known official anchors must match exactly.
    by = dict(zip(df["state_name"], df["sdg_score"], strict=True))
    for name, score in {"Kerala": 79, "Uttarakhand": 79, "Bihar": 57,
                        "Assam": 65, "Chandigarh": 77, "Ladakh": 65}.items():
        assert by[name] == score, f"{name} SDG should be {score}"


def test_no_readiness_preloaded():
    df = _df()
    assert df["geospatial_readiness_category"].isna().all()


# ---------------------------------------------------------------------------
# WS-O: every seed value traces to a catalogued source; every reference source is dated
# ---------------------------------------------------------------------------
import fnmatch  # noqa: E402
from pathlib import Path  # noqa: E402

import yaml  # noqa: E402

ROOT = Path(config.__file__).resolve().parent
SEED = ROOT / "data" / "seed"
# Identifiers, metadata and citation columns: they describe a row or its sources.
META_COLUMNS = {
    "state_name", "state_code", "administrative_type", "population_year", "literacy_year",
    "urbanization_year", "forest_cover_year", "forest_cover_source", "internet_year",
    "gsdp_year", "income_year", "sdg_year", "sdg_source", "eodb_year",
    "demographic_confidence", "classification_confidence", "sdg_confidence",
    "official_data_sources", "source_urls", "last_updated", "framework_basis", "confidence",
}
UNSOURCED_REMOVED = ("major_industries", "tourism_strength", "startup_ecosystem_strength",
                     "digital_governance_maturity")


def _catalog():
    cat = pd.read_csv(SEED / "source_catalog.csv")
    supplied = {}
    for _, r in cat.iterrows():
        for f in str(r["fields_supplied"]).split(","):
            supplied.setdefault(f.split("(")[0].strip(), set()).add(r["source_id"])
    return cat, supplied


def _sources_for(column, supplied):
    return {s for pat, ids in supplied.items() for s in ids if fnmatch.fnmatch(column, pat)}


def test_catalog_sources_have_id_authority_and_official_url():
    cat, _ = _catalog()
    assert cat["source_id"].is_unique
    for _, r in cat.iterrows():
        assert str(r["authority"]).strip() and str(r["dataset"]).strip()
        url = str(r["official_url"])
        assert url.startswith("https://") or r["source_id"] == "SRC15", r["source_id"]


def test_no_seed_value_without_a_source_id():
    _, supplied = _catalog()
    for name in ("state_reference.csv", "state_geospatial_recommendations.csv"):
        df = pd.read_csv(SEED / name, na_values=NA, keep_default_na=False)
        for col in df.columns:
            if col in META_COLUMNS or not df[col].notna().any():
                continue
            assert _sources_for(col, supplied), f"{name}:{col} has values but no source id"


def test_unsourced_hand_ratings_stay_null():
    df = _df()
    for col in UNSOURCED_REMOVED:
        assert df[col].isna().all(), col


def test_dictionary_covers_every_column():
    dd = pd.read_csv(SEED / "data_dictionary.csv")
    cols = set(pd.read_csv(SEED / "state_reference.csv", nrows=0).columns)
    assert cols <= set(dd["field"])


def test_reference_sources_have_url_and_checked_on():
    raw = yaml.safe_load((ROOT / "content" / "sources.yaml").read_text(encoding="utf-8"))
    rows = list(raw["sources"]) + list(raw.get("best_practice_only") or [])
    assert len(raw["sources"]) == 15
    for s in rows:
        assert str(s.get("url", "")).startswith("https://"), s.get("id")
        assert s.get("checked_on") or raw.get("checked_on"), s.get("id")


def test_requirements_and_clauses_cite_known_sources():
    from core import clauses as C
    from core import content
    ids = set(content.sources())
    reqs = content.requirements()
    for r in reqs.values():
        assert r.source_id in ids, r.id
    req_ids = set(reqs)
    for cl in C.library().clauses.values():
        assert set(cl.aligns_with) <= req_ids, cl.clause_id
