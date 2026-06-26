"""Load the seed dataset. The literal string NULL is treated as missing."""
import functools

import pandas as pd

import config

NA = ["NULL", "", "nan", "NaN"]


@functools.lru_cache(maxsize=1)
def load_states():
    df = pd.read_csv(config.STATE_REFERENCE_CSV, na_values=NA, keep_default_na=True)
    df["state_name"] = df["state_name"].astype(str).str.strip()
    return df


@functools.lru_cache(maxsize=1)
def load_recommendations():
    return pd.read_csv(config.RECOMMENDATIONS_CSV, na_values=NA, keep_default_na=True)


def state_names():
    return sorted(load_states()["state_name"].tolist())


def get_state(name):
    df = load_states()
    sub = df[df["state_name"] == name]
    if sub.empty:
        return None
    return sub.iloc[0].to_dict()


def get_state_by_code(code):
    df = load_states()
    sub = df[df["state_code"] == code]
    return None if sub.empty else sub.iloc[0].to_dict()


def split_multi(value):
    """Split a '; '-delimited cell into a clean list."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    return [v.strip() for v in str(value).split(";") if v.strip()]


def available(value):
    """True if a value is present (not NULL/NaN)."""
    if value is None:
        return False
    if isinstance(value, float) and pd.isna(value):
        return False
    return str(value).strip().upper() not in ("", "NULL", "NAN")
