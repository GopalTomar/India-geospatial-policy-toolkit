"""Central configuration: paths, thresholds, taxonomies. No secrets here."""
import os

# Load variables from a local .env if python-dotenv is installed (optional).
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
SEED_DIR = os.path.join(DATA_DIR, "seed")
GEOJSON_DIR = os.path.join(DATA_DIR, "geojson")

STATE_REFERENCE_CSV = os.path.join(SEED_DIR, "state_reference.csv")
RECOMMENDATIONS_CSV = os.path.join(SEED_DIR, "state_geospatial_recommendations.csv")
DB_PATH = os.path.join(DATA_DIR, "app.db")
STATES_GEOJSON = os.path.join(GEOJSON_DIR, "india_states.geojson")
DISTRICTS_GEOJSON = os.path.join(GEOJSON_DIR, "india_districts.geojson")

# Framework source documents for the Copilot RAG. Drop your framework /
# National Geospatial Policy PDFs here and they are indexed automatically.
FRAMEWORK_DIR = os.path.join(DATA_DIR, "framework")
PDF_CHUNK_CHARS = 900        # approx chunk size for retrieval
PDF_CHUNK_OVERLAP = 150      # overlap so sentences aren't split across the boundary

# Optional LLM (Groq). App runs fully without it.
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_FALLBACK_MODEL = "llama-3.1-8b-instant"

# Bring-your-own-key policy. By default each user must enter their OWN Groq key in
# the app; any server-side GROQ_API_KEY in .env is IGNORED for synthesis. Set the
# env var ALLOW_SERVER_API_KEY=true only if you (the operator) deliberately want a
# shared server key to be used as a fallback.
ALLOW_SERVER_API_KEY = os.environ.get("ALLOW_SERVER_API_KEY", "false").strip().lower() \
    in ("1", "true", "yes", "on")

# Readiness assessment: 6 dimensions x 4 questions, each scored 0-4.
READINESS_DIMENSIONS = [
    "Institutional & Governance",
    "Data Infrastructure & Standards",
    "Technology & Platforms",
    "Human Capacity & Skills",
    "Legal, Privacy & Sharing",
    "Applications & Citizen Services",
]
QUESTIONS_PER_DIMENSION = 4
MAX_SCORE_PER_QUESTION = 4

# Tier thresholds on the 0-100 normalised composite readiness score.
TIER_THRESHOLDS = {"Emerging": (0, 40), "Developing": (40, 70), "Advanced": (70, 100.0001)}

NULL_TOKEN = "NULL"