"""Load state boundary GeoJSON; degrade gracefully to None if unavailable."""
import json
import os

import config

# Public-domain-style source; may be unavailable in sandboxed networks.
_FALLBACK_URL = (
    "https://raw.githubusercontent.com/geohacker/india/master/state/india_telengana.geojson"
)


def load_states_geojson():
    if os.path.exists(config.STATES_GEOJSON):
        try:
            with open(config.STATES_GEOJSON, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None
    return _try_download()


def _try_download():
    try:
        import urllib.request
        os.makedirs(config.GEOJSON_DIR, exist_ok=True)
        if not _FALLBACK_URL.startswith("https://"):
            return None
        # fixed https URL (never user input), used only if the committed file is missing
        with urllib.request.urlopen(_FALLBACK_URL, timeout=8) as resp:  # nosec B310
            data = json.loads(resp.read().decode("utf-8"))
        with open(config.STATES_GEOJSON, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return data
    except (OSError, ValueError):
        return None  # caller falls back to base tiles / table
