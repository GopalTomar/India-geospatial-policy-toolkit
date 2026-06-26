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
    by = dict(zip(df["state_name"], df["sdg_score"]))
    for name, score in {"Kerala": 79, "Uttarakhand": 79, "Bihar": 57,
                        "Assam": 65, "Chandigarh": 77, "Ladakh": 65}.items():
        assert by[name] == score, f"{name} SDG should be {score}"


def test_no_readiness_preloaded():
    df = _df()
    assert df["geospatial_readiness_category"].isna().all()
