"""Tier classification from a 0-100 composite readiness score."""
import config


def classify_tier(composite):
    for tier, (lo, hi) in config.TIER_THRESHOLDS.items():
        if lo <= composite < hi:
            return tier
    return "Advanced" if composite >= 100 else "Emerging"
