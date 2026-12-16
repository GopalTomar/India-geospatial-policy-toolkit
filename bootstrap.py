"""Idempotent boot: initialise DB, validate the seed dataset, warm caches."""
import os

import config
from core import data_loader, database, logsafe


def bootstrap(force=False):
    warnings = []
    os.makedirs(config.DATA_DIR, exist_ok=True)
    settings = config.get_settings()
    database.init_engine()
    # Local development applies migrations automatically (once per process).
    # Production never runs DDL from the app: run scripts/migrate.py before deploy.
    if settings.is_local:
        database.migrate()
    if not database.is_up_to_date():
        return {"ok": False, "schema_ok": False,
                "warnings": ["Database schema is not up to date. An administrator must run "
                             "`python scripts/migrate.py` (see docs/DEPLOYMENT.md)."]}

    # Validate the seed dataset is present and well-formed.
    if not os.path.exists(config.STATE_REFERENCE_CSV):
        warnings.append("state_reference.csv missing — modules will be empty.")
        return {"ok": False, "schema_ok": True, "warnings": warnings}

    if force:
        data_loader.load_states.cache_clear()
        data_loader.load_recommendations.cache_clear()

    try:
        df = data_loader.load_states()
    except Exception as e:  # noqa: BLE001  # pragma: no cover — reported, never fatal here
        warnings.append(logsafe.scrub(f"Failed to load dataset: {e}"))
        return {"ok": False, "warnings": warnings}

    n = len(df)
    if n != 36:
        warnings.append(f"Expected 36 States/UTs, found {n}.")

    # Surface how complete the volatile fields are (transparency, not failure).
    for col in ("gsdp_rs_crore", "per_capita_income_rs", "internet_penetration_pct",
                "ease_of_doing_business_rank", "forest_cover_pct", "sdg_score"):
        if col in df.columns:
            filled = df[col].notna().sum()
            if filled < n:
                warnings.append(f"{col}: {filled}/{n} filled (rest NULL — see methodology.md).")

    try:
        from core import framework_content
        chunks = framework_content.as_corpus()
        if not chunks:
            warnings.append("Framework corpus is empty — Copilot will be limited.")
    except Exception as e:  # noqa: BLE001  # pragma: no cover — Copilot is optional
        warnings.append(logsafe.scrub(f"Framework content error: {e}"))

    # Report Copilot source documents (PDFs/TXT/MD in data/framework/).
    try:
        from core import pdf_ingest
        ps = pdf_ingest.status()
        if ps["count"] == 0:
            warnings.append("No Copilot source documents in data/framework/ — "
                            "Copilot uses structured framework text only. Add your "
                            "framework PDF there (or via the Copilot uploader).")
        elif not ps["pypdf_available"]:
            warnings.append("pypdf not installed — PDFs in data/framework/ won't be "
                            "read (run: pip install pypdf).")
        else:
            warnings.append(f"Copilot indexing {ps['count']} document(s), "
                            f"{ps['chunks']} chunk(s) from data/framework/.")
    except Exception as e:  # noqa: BLE001  # pragma: no cover — Copilot is optional
        warnings.append(logsafe.scrub(f"PDF ingest error: {e}"))

    return {"ok": True, "schema_ok": True, "states": n, "warnings": warnings}
