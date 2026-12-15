"""Build a sample package for "Testland (fictional)" on a throw-away local database.

Usage (PowerShell):
    .venv\\Scripts\\python.exe scripts\\sample_testland.py local_samples

Everything here is fictional: Testland (TL) exists only in local mode, all people use
@example.org addresses and all links point to example.org. Nothing is sent anywhere.
Writes <out>/preview (DRAFT FOR REVIEW, with an open dispute) and <out>/final (the
confirmed version, FINAL DRAFT) and prints the warnings and the manifest.
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FIXED_TIME = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def _tiny_pdf(text: str) -> bytes:
    from reportlab import rl_config
    from reportlab.pdfgen import canvas
    rl_config.invariant = 1          # same bytes every run, so the content hash is stable
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, text)
    c.save()
    return buf.getvalue()


def scenario(workdir: Path):
    """Set up the fictional users and answer the questionnaire; returns the context."""
    os.environ.update(APP_ENV="local", DEV_AUTH_BYPASS="0", ADMIN_EMAILS="admin@example.org",
                      DATABASE_URL=f"sqlite:///{(workdir / 'sample.db').as_posix()}")
    import config
    from core import database, storage
    from services import assessments as A
    from services import evidence as E
    from services import users

    config.get_settings.cache_clear() if hasattr(config.get_settings, "cache_clear") else None
    from core import models
    # A fixed instant for every timestamp, so the sample (and the golden test built on it)
    # does not depend on the wall clock or on how often the code reads it.
    stamp = FIXED_TIME - timedelta(hours=3)
    models.set_clock(lambda: stamp)
    database.init_engine()
    database.migrate()
    storage.set_store(storage.LocalStorage(workdir / "store"))
    settings = config.get_settings()

    def onboard(uid, email, role, state, org):
        f = users.OnboardingForm(f"Sample {uid}", "Officer", org, None, state, "Research", None,
                                 role, True)
        return users.submit_onboarding(uid, email, f, settings)

    admin = users.actor_for(onboard("adm", "admin@example.org", "analyst", "OTHER",
                                    "Toolkit administration (fictional)"))
    people = {
        "ana": ("analyst@example.org", "analyst", "Policy research unit (fictional)"),
        "rep": ("rep.tl@example.org", "state_representative",
                "Testland Department of Science and Technology (fictional)"),
        "rep2": ("rep2.tl@example.org", "state_representative",
                 "Testland Revenue Department (fictional)"),
        "rev": ("reviewer.tl@example.org", "reviewer", "Evidence review desk (fictional)"),
    }
    for uid, (email, role, org) in people.items():
        onboard(uid, email, role, "TL", org)
        users.decide(admin, uid, True, scope_states=["TL"])
    act = {uid: users.actor_for(users.get_user(uid)) for uid in people}
    rep, rep2, rev = act["rep"], act["rep2"], act["rev"]
    aid = A.create_assessment(act["ana"], "TL", "Testland (fictional) sample assessment")

    def ans(item, value=None, text=None, state="answered", who=rep, row="", na=None):
        A.save_answer(who, aid, item, state, value, text=text, row_key=row, na_justification=na)

    # Dimension 1
    ans("1.1", "An existing department informally performs nodal functions",
        "Testland Remote Sensing Application Centre (fictional)")
    E.add_evidence(rep, aid, "1.1", "Official web page",
                   title="Testland RSAC about page (fictional)", issuer="Testland RSAC (fictional)",
                   instrument_date=date(2026, 4, 2), url="https://example.org/tl/rsac",
                   excerpt="The Centre supports departments with mapping services.")
    ans("1.2", ["Policy formulation", "Interdepartmental coordination"])
    ans("1.3", ["Dedicated personnel"])
    ans("1.4", "Under development", "Draft Testland Geospatial Policy (fictional), 2026")
    ans("1.5", "Proposed but not approved")
    ans("1.6", "Informal or ad hoc")
    ans("1.7", "No")
    ans("1.8", {"responsible_authority": "Testland Revenue Department (fictional)",
                "basis": "Informally assigned"}, row="data_ownership")
    ans("1.8", {"basis": "Unassigned"}, row="quality_assurance")
    ans("1.8", None, state="do_not_know", row="security")
    ans("1.9", ["Lack of technical expertise", "Financial constraints",
                "Absence of a designated authority"])
    # Dimension 2
    ans("2.1", ["Department-specific GIS portals", "Infrastructure under development"])
    r1, r2 = "r-00000001", "r-00000002"   # fixed keys so the sample is reproducible
    ans("2.2", {"system_name": "Testland Land Records GIS (fictional)",
                "responsible_authority": "Testland Revenue Department (fictional)",
                "url_or_reference": "https://example.org/tl/landgis",
                "status": "Operational for selected departments"}, row=r1)
    ans("2.2", {"system_name": "Testland Flood Atlas (fictional)",
                "responsible_authority": "Testland Water Resources Department (fictional)",
                "url_or_reference": "https://example.org/tl/flood", "status": "Pilot"}, row=r2)
    ans("2.3", "Yes, for selected departments or datasets",
        "Metadata standard for land records (fictional record)")
    ev23 = E.add_evidence(rep, aid, "2.3", "Uploaded document",
                          title="Testland Standards Circular (fictional)",
                          issuer="Testland IT Department (fictional)",
                          instrument_date=date(2026, 3, 1), page_clause="para 2",
                          excerpt="Land records metadata shall follow the stated standard.",
                          upload=(_tiny_pdf("Testland Standards Circular (fictional)"),
                                  "tl_circular.pdf"))
    ans("2.4", "No")
    rows25 = {"base_maps": ("Available", "Statewide", "Fully digital", "Current against schedule"),
              "administrative_boundaries": ("Available", "Statewide", "Partly digital", "Overdue"),
              "land_parcels_cadastral_data": ("Available", "Selected areas", "Partly digital",
                                              "No schedule"),
              "addresses_and_location_identifiers": ("Unavailable", None, None, None),
              "hydrography_water_bodies": ("In development", None, None, None)}
    for k, (av, cov, dig, cur) in rows25.items():
        v = {"availability": av, "coverage": cov, "digitisation": dig, "currency": cur}
        ans("2.5", {c: x for c, x in v.items() if x}, row=k)
    ans("2.5", None, state="do_not_know", row="elevation_and_terrain")
    ans("2.6", "Informal sources are used")
    ans("2.7", "Partial or informal mechanism")
    ans("2.8", ["Statewide SDI or portal", "Metadata catalogue", "Missing foundational datasets"])
    # Dimension 3
    ans("3.1", "Department-specific platforms only")
    ans("3.2", ["Government cloud"])
    ans("3.3", ["Backup", "Security updates"])
    ans("3.4", "Manual exchange")
    ans("3.5", "Pilot projects only")
    ans("3.5", "Not used", who=rep2)      # a second respondent disagrees: dispute
    ans("3.6", {"status": "Operational", "adequate_for_needs": "Mostly"}, row="state_departments")
    ans("3.6", {"status": "Unavailable"}, row="local_authorities")
    ans("3.6", {"status": "Planned"}, row="citizens")
    ans("3.6", None, state="do_not_know", row="researchers")
    ans("3.7", ["Planned adoption"])
    ans("3.8", ["Technical staff", "Departmental integration"])
    # Dimension 4
    ans("4.1", "Selected departments")
    from core import questionnaire as Q
    first42 = Q.get().items["4.2"].table.rows[0].key
    ans("4.2", {"staffing_model": "Contractual", "adequacy": "Insufficient"}, row=first42)
    ans("4.3", "Informal assignments")
    ans("4.4", "Occasional programmes",
        "Introductory GIS course, Testland Administrative Training Institute (fictional)")
    ans("4.5", ["Attendance only"])
    ans("4.6", "Informal engagement")
    ans("4.7", "Occasional or ad hoc")
    ans("4.8", ["Upskilling of existing staff", "Recruitment"])
    # Dimension 5
    ans("5.1", "National framework relied upon")
    ans("5.2", ["Open access", "Restricted access"])
    ans("5.3", "Documented only")
    ans("5.4", "None identified")
    ans("5.5", "National requirements relied upon")
    ans("5.6", None, state="do_not_know")
    ans("5.7", "Informal practices")
    ans("5.8", "Under development")
    ans("5.9", ["Missing or unclear legal authority", "Personal-data safeguards"])
    # Dimension 6
    ans("6.1", "Pilot use")
    ans("6.2", {"status": "Pilot", "application_and_department":
                "Crop monitoring pilot, Testland Agriculture Department (fictional)"},
        row="agriculture")
    ans("6.2", {"status": "Planned"}, row="urban_and_rural_development")
    ans("6.2", {"status": "None"}, row="health_and_public_facilities")
    ans("6.4", "Pilot services only", "Land record map viewer pilot (fictional), two districts")
    ans("6.5", ["Regional language support"])
    ans("6.6", "Pilot use")
    ans("6.7", "No")
    ans("6.8", ["Citizen-facing services", "Disaster risk management"])
    from types import SimpleNamespace
    return SimpleNamespace(**{k: v for k, v in locals().items() if k != "SimpleNamespace"})


def build(out: Path, workdir: Path) -> None:
    from services import deliverables as D
    from services import gaps as G
    from services import legal_register as L
    from services import workflow as W
    ns = scenario(workdir)
    A, E = ns.A, ns.E
    models, storage = ns.models, ns.storage
    act, rep, rev, aid, ev23 = ns.act, ns.rep, ns.rev, ns.aid, ns.ev23

    E.verify(rev, ev23, review_by=FIXED_TIME.date() + timedelta(days=365))
    for g in G.current_gaps(rep, aid):
        if g.needs_decision:
            keep = g.code not in ("G5.4", "G6.7", "G1.7")
            G.select_gap(rep, aid, g.code, g.row_key, keep,
                         None if keep else "Not in this policy cycle (fictional note)")
    reg = L.register(rev, aid)
    for r in reg.rows:
        if r.requirement.id in ("R04", "R07", "R12"):
            L.set_status(rev, aid, r.requirement.id, r.proposal.status)

    def write(pf, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        for name, data in pf.files.items():
            (folder / name).write_bytes(data)
        (folder / pf.zip_name).write_bytes(pf.zip_bytes)
        print(f"\n== {folder.name}: {pf.label} ({len(pf.files)} files + {pf.zip_name})")
        for w in pf.warnings:
            print("warning:", w)

    write(D.generate(act["ana"], aid, "preview", FIXED_TIME), out / "preview")
    dispute = A.list_disputes(rev, aid)[0]
    keep = next(r for r in dispute["responses"] if r["value"] == "Pilot projects only")
    A.resolve_dispute(rev, dispute["id"], keep["id"],
                      "Pilot projects confirmed by the project list (fictional)")
    n = W.confirm(rep, aid, W.CONFIRM_TEXT, True)
    pf = D.generate(act["ana"], aid, "confirmed", FIXED_TIME)
    write(pf, out / "final")
    print(f"\nconfirmed version {n}; content hash {pf.content_hash}")
    print(pf.files["MANIFEST.txt"].decode("utf-8"))
    storage.set_store(None)
    models.set_clock(None)


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "local_samples").resolve()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        build(target, Path(tmp))
