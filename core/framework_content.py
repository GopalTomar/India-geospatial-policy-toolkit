"""
Structured transcription of the State Geospatial Policy Framework (aligned to
India's National Geospatial Policy, 2022). This is the single source of truth the
modules are generated from, and the corpus the Copilot is grounded on.

NOTE: This is a faithful structural scaffold. Replace the text of each section
with the exact wording of your uploaded framework PDF for production; the
section keys are what the modules and tests rely on.
"""

OBJECTIVES = [
    "Make high-quality geospatial data and services a public good accessible to all.",
    "Build an enabling state-level institutional and governance ecosystem for GIS.",
    "Promote a thriving geospatial enterprise and start-up sector.",
    "Use geospatial intelligence for planning, service delivery and disaster resilience.",
    "Develop skilled human capital and a culture of location-based decision making.",
]

GUIDING_PRINCIPLES = [
    "Data as a shared public asset with open access by default.",
    "Privacy, security and ethical use of location data.",
    "Interoperability through common standards and a single source of truth.",
    "Self-reliance (Atmanirbhar) in geospatial technology and skills.",
    "Inclusivity — services reach the last citizen.",
]

# Six readiness dimensions x four questions (24 items).
READINESS_QUESTIONS = {
    "Institutional & Governance": [
        "Is there a designated state geospatial nodal agency / cell?",
        "Does a state geospatial strategy or policy exist and is it funded?",
        "Is there inter-departmental coordination for spatial data?",
        "Are roles, ownership and update responsibilities clearly assigned?",
    ],
    "Data Infrastructure & Standards": [
        "Is a state Spatial Data Infrastructure (SDI) / GIS portal operational?",
        "Are common data standards and metadata catalogues adopted?",
        "Is foundational data (base maps, parcels, addresses) maintained?",
        "Is there a single authoritative source for key datasets?",
    ],
    "Technology & Platforms": [
        "Is there a shared GIS platform / cloud infrastructure?",
        "Are remote-sensing and satellite data pipelines in use?",
        "Are APIs/services available for departments and the public?",
        "Is positioning infrastructure (CORS/NavIC) leveraged?",
    ],
    "Human Capacity & Skills": [
        "Are trained GIS personnel available across departments?",
        "Are regular capacity-building / training programmes run?",
        "Is there academic / industry collaboration for skills?",
        "Is geospatial literacy embedded in decision-making?",
    ],
    "Legal, Privacy & Sharing": [
        "Is there a data-sharing and access policy?",
        "Are privacy and security safeguards defined for location data?",
        "Is licensing for open and restricted data defined?",
        "Are liability and quality-assurance norms in place?",
    ],
    "Applications & Citizen Services": [
        "Are geospatial applications used for planning and monitoring?",
        "Are citizen-facing location services deployed?",
        "Is GIS used for disaster early warning and response?",
        "Are outcomes measured and published?",
    ],
}

ENTREPRENEURSHIP_COMPONENTS = [
    ("Start-up enablement", "Incubation, challenge grants and access to state geospatial data for ventures."),
    ("Skilling & talent", "GIS/RS skilling pipelines linking academia, ITIs and industry."),
    ("Market access & procurement", "Government-as-customer: opening tenders and data to local geospatial firms."),
    ("Infrastructure & data access", "Affordable access to imagery, base data, compute and CORS positioning."),
]

CITIZEN_USE_CASES = [
    ("Land & property records", "Transparent, map-linked land records and mutation tracking."),
    ("Disaster early warning", "Location-based alerts for floods, cyclones, landslides."),
    ("Public service locator", "Find nearest health, education, water and welfare facilities."),
    ("Grievance geotagging", "Citizens report and track civic issues on a map."),
    ("Agriculture advisory", "Plot-level crop, soil and weather advisories."),
    ("Urban services", "Property tax, utilities and mobility on a city digital twin."),
    ("Health access", "Facility mapping, outreach routing and tele-health locators."),
    ("Welfare targeting", "Spatial targeting and saturation tracking of schemes."),
]

LEGAL_COMPONENTS = [
    ("Data-sharing & access policy", "Defines who can access which datasets and how."),
    ("Privacy & data protection", "Safeguards for personal and sensitive location data."),
    ("Security & restricted data", "Handling of sensitive sites and attributes."),
    ("Licensing & open data", "Open-by-default licensing with clear restricted classes."),
    ("Quality, liability & standards", "Accuracy norms, metadata and accountability."),
]

BEST_PRACTICES = [
    ("United Kingdom — Geospatial Commission", "National strategy + economic-value focus; coordinated data ownership.",
     "A central coordinating body unlocks cross-sector value."),
    ("Singapore — OneMap & Virtual Singapore", "National map platform + 3D digital twin for planning.",
     "A single authoritative platform plus a digital twin enables whole-of-government use."),
    ("United States — NSDI / The National Map", "Federated SDI with clear data stewardship and standards.",
     "Federation with standards scales without central bottlenecks."),
    ("European Union — INSPIRE Directive", "Legal mandate for interoperable spatial data infrastructure.",
     "A legal interoperability mandate drives sustained adoption."),
    ("Rwanda — Land Administration Information System", "Nationwide parcel digitisation improving tenure security.",
     "Foundational land data delivers rapid citizen and economic returns."),
]

# Capacity tiers -> phased roadmap horizons.
ROADMAP_TIERS = {
    "Emerging": {
        "Year 1": ["Establish a state geospatial nodal cell", "Inventory existing datasets",
                    "Adopt core standards & metadata", "Stand up a basic GIS portal"],
        "Year 2": ["Digitise foundational base data", "Run first capacity-building cohort",
                    "Pilot 2 high-value applications", "Draft data-sharing policy"],
        "Year 3": ["Operational SDI with key layers", "Open priority datasets",
                    "Department onboarding at scale", "Launch citizen service pilots"],
        "Year 5": ["State digital-twin for one city", "Self-sustaining skilling pipeline",
                    "Geospatial start-up support", "Outcome dashboards published"],
    },
    "Developing": {
        "Year 1": ["Consolidate SDI & single source of truth", "Publish open-data licences",
                    "Expand application portfolio", "Strengthen privacy safeguards"],
        "Year 2": ["Service/API layer for departments", "Scale citizen services",
                    "Integrate disaster EWS", "Industry/academia partnerships"],
        "Year 3": ["City digital twins (multiple)", "Advanced analytics & AI/RS",
                    "Procurement opened to local firms", "Statewide CORS/NavIC use"],
        "Year 5": ["Geospatial-led planning across sectors", "Mature start-up ecosystem",
                    "Interoperable with national NGDR", "Continuous outcome monitoring"],
    },
    "Advanced": {
        "Year 1": ["Optimise & federate existing SDI", "Deepen real-time data feeds",
                    "Advanced citizen digital twins", "Open innovation challenges"],
        "Year 2": ["AI/ML geospatial services at scale", "Cross-state data exchange",
                    "Export geospatial expertise/IP", "Predictive disaster resilience"],
        "Year 3": ["Whole-of-state digital twin", "Geospatial-first governance",
                    "Thriving export-grade industry", "Real-time outcome telemetry"],
        "Year 5": ["National/global reference implementation", "Self-funding ecosystem",
                    "Frontier R&D (EO, 3D, digital twins)", "Sustained citizen value"],
    },
}

ROADMAP_KPIS = [
    "No. of datasets published as open data",
    "No. of departments onboarded to the SDI",
    "No. of citizen services live (monthly active users)",
    "No. of trained GIS personnel",
    "No. of geospatial start-ups supported",
    "Disaster early-warning lead time (hours)",
]


def as_corpus():
    """Flatten the framework into (section, text) chunks for grounded retrieval."""
    chunks = []
    chunks.append(("Objectives", " ".join(OBJECTIVES)))
    chunks.append(("Guiding Principles", " ".join(GUIDING_PRINCIPLES)))
    for dim, qs in READINESS_QUESTIONS.items():
        chunks.append((f"Readiness — {dim}", " ".join(qs)))
    for name, desc in ENTREPRENEURSHIP_COMPONENTS:
        chunks.append((f"Entrepreneurship — {name}", desc))
    for name, desc in CITIZEN_USE_CASES:
        chunks.append((f"Citizen use case — {name}", desc))
    for name, desc in LEGAL_COMPONENTS:
        chunks.append((f"Legal — {name}", desc))
    for name, summary, lesson in BEST_PRACTICES:
        chunks.append((f"Best practice — {name}", f"{summary} Key lesson: {lesson}"))
    for tier, horizons in ROADMAP_TIERS.items():
        for horizon, items in horizons.items():
            chunks.append((f"Roadmap — {tier} {horizon}", "; ".join(items)))
    chunks.append(("Roadmap — KPIs", "; ".join(ROADMAP_KPIS)))
    return chunks
