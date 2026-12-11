"""
arad_pipeline.py  -  CEEzeMacro Data pipeline (Czechia)

Fetches every series the Czechia page uses straight from the CNB ARAD API, applies the
page's transformations, runs integrity checks, and writes data.json: the one file the
web page reads.

Where it runs:
  - On GitHub, every weekday, via .github/workflows/update-data.yml. The API key comes
    from the repository secret ARAD_API_KEY.
  - In JupyterHub, from the folder holding this file:  %run arad_pipeline.py
    (it asks for the key if ARAD_API_KEY isn't set).

If an integrity check fails, it does NOT write data.json and exits with an error, so the
GitHub run stops, the live site keeps its last good data, and GitHub emails you.
Stale data (CNB hasn't published for a while) is only a warning: the site still updates.
"""
import io
import json
import os
import sys
import time
from datetime import datetime
from getpass import getpass

import pandas as pd
import requests

BASE = "https://www.cnb.cz/aradb/api/v1"
START = "20040101"
OUTPUT = "data.json"

# ---- CONFIG: every ARAD series the page uses ---------------------------------------
# key used in the code      ARAD indicator ID         (IDs from arad_id_map.csv)
SERIES = {
    # Current account, monthly, net, CZK
    "ca_net":       "SBOPBUMCZKNET0011TOK",
    "ca_goods":     "SBOPBUMCZKNET0031TOK",
    "ca_services":  "SBOPBUMCZKNET0041TOK",
    "ca_primary":   "SBOPBUMCZKNET0181TOK",
    "ca_comp":      "SBOPBUMCZKNET0191TOK",
    "ca_di":        "SBOPBUMCZKNET0211TOK",
    "ca_pi":        "SBOPBUMCZKNET0261TOK",
    "ca_oi":        "SBOPBUMCZKNET0271TOK",
    "ca_res":       "SBOPBUMCZKNET0281TOK",
    "ca_othprim":   "SBOPBUMCZKNET0291TOK",
    "ca_secondary": "SBOPBUMCZKNET0301TOK",
    # Financial account: portfolio investment balance, monthly
    "pi_bal":       "SBOPFUMCZKBAL0401TOK",
    # Official reserve assets, monthly, CZK
    "res_total":    "SDR01M01CZK",
    "res_fx":       "SDR01M02CZK",
    "res_imf":      "SDR01M11CZK",
    "res_sdr":      "SDR01M12CZK",
    "res_gold":     "SDR01M13CZK",
    "res_other":    "SDR01M15CZK",
    # Gold volume, monthly (fine troy ounces)
    "gold_oz":      "SDR05M14",
    # General government debt securities by holder, quarterly stocks
    "debt_total":   "SCPQLEASS13",
    "debt_res":     "SCPQLEAS1S13",
    "debt_nfc":     "SCPQLEAS11S13",
    "debt_fin":     "SCPQLEAS12S13",
    "debt_gg":      "SCPQLEAS13S13",
    "debt_hh":      "SCPQLEAS1MS13",
    "debt_row":     "SCPQLEAS2S13",
}
# The API returns full units (CZK, ounces); the page shows millions, then billions
TO_MILLIONS = 1e-6


# ---- fetch -------------------------------------------------------------------------------
class SourceUnavailable(Exception):
    """ARAD could not be reached (an outage), as opposed to returning bad data."""


RETRY_WAITS = [0, 60, 180, 300]          # seconds to wait before each attempt


def get_with_retries(url, params):
    """Try a few times, with growing waits, before deciding ARAD is down."""
    last = None
    for k, wait in enumerate(RETRY_WAITS, 1):
        if wait:
            print(f"  waiting {wait}s before attempt {k} of {len(RETRY_WAITS)}...")
            time.sleep(wait)
        try:
            r = requests.get(url, params=params, timeout=(30, 300))   # 30s to connect, 300s to download
        except requests.RequestException as e:
            last = f"{e.__class__.__name__} (could not reach www.cnb.cz)"
            print(f"  attempt {k}: {last}")
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            last = f"HTTP {r.status_code}"
            print(f"  attempt {k}: ARAD returned {last}")
            continue
        return r
    raise SourceUnavailable(last)


def fetch(key):
    """One API call for all series. ARAD returns long-format text:
    indicator_id, snapshot_id, period (YYYYMMDD), value. We pivot it to one column per series."""
    params = dict(api_key=key, indicator_id_list=",".join(SERIES.values()), period_from=START,
                  delimiter="comma", decimal_separator="point", period_sort="asc")
    r = get_with_retries(f"{BASE}/data", params)
    if r.status_code != 200:
        sys.exit(f"ARAD returned {r.status_code}: {r.text[:300]}")
    raw = pd.read_csv(io.StringIO(r.content.decode("cp1250")), dtype={"indicator_id": str, "period": str})
    raw["period"] = pd.to_datetime(raw["period"], format="%Y%m%d")
    raw["value"] = pd.to_numeric(raw["value"], errors="coerce")
    wide = raw.pivot_table(index="period", columns="indicator_id", values="value", aggfunc="last")
    missing = [k for k, i in SERIES.items() if i not in wide.columns]
    if missing:
        sys.exit(f"No data returned for: {missing}. Check those IDs in arad_id_map.csv.")
    wide = wide.rename(columns={i: k for k, i in SERIES.items()})[list(SERIES)]
    return wide * TO_MILLIONS


def pick(wide, prefix):
    """The series for one dataset, dropping dates where that dataset has no data
    (monthly and quarterly series share one table after the pivot)."""
    cols = [c for c in wide.columns if c.startswith(prefix)]
    return wide[cols].dropna(how="all").rename(columns=lambda c: c[len(prefix):])


def pack(df, nd=1):
    return {"dates": [d.strftime("%Y-%m") for d in df.index],
            **{k: [None if pd.isna(v) else round(float(v), nd) for v in df[k]] for k in df.columns}}


# ---- transform + check -----------------------------------------------------------------
def build(wide):
    errors, warnings = [], []

    ca = pick(wide, "ca_")
    ca["othprim2"] = ca["othprim"] + ca["comp"]
    ca_out = (ca.rolling(12).sum() / 1000).dropna()[["net", "goods", "services", "primary", "secondary",
                                                     "di", "pi", "oi", "res", "othprim2"]]
    pi_out = (pick(wide, "pi_").rolling(12).sum() / 1000).dropna().rename(columns={"bal": "pi"})

    rs = pick(wide, "res_")
    rs_out = rs[["fx", "imf", "sdr", "gold", "other", "total"]] / 1000
    rs_out["goldshare"] = rs["gold"] / rs["total"] * 100
    gold = pick(wide, "gold_").rename(columns={"oz": "moz"})        # already millions of oz

    dh = pick(wide, "debt_")
    dh_out = dh[["fin", "hh", "nfc", "gg", "row", "total"]] / 1000
    dh_out["forshare"] = dh["row"] / dh["total"] * 100

    # integrity checks: components must add up (tolerance CZK 1m); known 2012 reserve gap allowed
    def gap(a, b, label, allow_before=None):
        d = (a - b).abs()
        if allow_before:
            d = d[d.index >= allow_before]
        if (d >= 1).any():
            errors.append(f"{label}: off by up to {d.max():,.0f}m on {d.idxmax():%Y-%m}")
    gap(rs[["fx", "imf", "sdr", "gold", "other"]].sum(axis=1), rs["total"], "reserve components vs total", "2013-01-01")
    gap(dh[["nfc", "fin", "gg", "hh"]].sum(axis=1), dh["res"], "debt holders vs residents total")
    gap(dh["res"] + dh["row"], dh["total"], "residents + rest of world vs total")
    gap(ca[["goods", "services", "primary", "secondary"]].sum(axis=1), ca["net"], "current account components vs net")

    # freshness check: warn if any dataset is older than expected (CNB publication lags)
    today = pd.Timestamp(datetime.now().date())
    for name, df, max_days in [("balance of payments", ca, 120), ("reserves", rs, 75), ("debt holders", dh, 230)]:
        age = (today - df.index[-1]).days
        if age > max_days:
            warnings.append(f"{name}: latest data {df.index[-1]:%Y-%m-%d} is {age} days old")

    data = {"updated": today.strftime("%Y-%m-%d"),
            "ca": pack(ca_out), "pi": pack(pi_out), "res": pack(rs_out, 2),
            "gold": pack(gold, 3), "debt": pack(dh_out, 2)}
    return data, errors, warnings, (ca_out, pi_out, rs_out, gold, dh_out)


MAX_STALE_DAYS = 7      # after this many days without reaching ARAD, fail so GitHub emails you


def keep_last_good(reason):
    """ARAD is unreachable: re-use the data the live site already shows, so the rest of the site
    (other country pages, page changes) can still be published. Bad data never gets this pass."""
    url = os.environ.get("LIVE_DATA_URL")
    if not url:
        sys.exit(f"ARAD unreachable after {len(RETRY_WAITS)} attempts: {reason}")
    try:
        r = requests.get(url, timeout=60)
        r.raise_for_status()
        old = r.json()
    except Exception as e:
        sys.exit(f"ARAD unreachable ({reason}), and the live data.json could not be fetched either: {e}")
    age = (datetime.now().date() - datetime.strptime(old["updated"], "%Y-%m-%d").date()).days
    if age > MAX_STALE_DAYS:
        sys.exit(f"ARAD unreachable ({reason}), and the site's data is now {age} days old. Check ARAD's status.")
    with open(OUTPUT, "w") as f:
        json.dump(old, f, separators=(",", ":"))
    print(f"::warning::ARAD unreachable ({reason}). Re-published the live data from {old['updated']} ({age} day{"s" if age != 1 else ""} old).")


def main():
    key = os.environ.get("ARAD_API_KEY") or getpass("ARAD API key: ").strip()
    print("Fetching from ARAD...")
    try:
        wide = fetch(key)
    except SourceUnavailable as e:
        keep_last_good(str(e))
        return
    data, errors, warnings, (ca, pi, rs, gold, dh) = build(wide)

    print("Latest figures:")
    print(f"  Current account, 12m sum:  {ca['net'].iloc[-1]:,.1f} bn CZK ({ca.index[-1]:%b %Y})")
    print(f"  Portfolio investment, 12m: {pi['pi'].iloc[-1]:+,.1f} bn CZK")
    print(f"  Gold holdings:             {gold['moz'].iloc[-1]:.2f}m oz ({gold.index[-1]:%b %Y})")
    print(f"  Debt held abroad:          {dh['forshare'].iloc[-1]:.1f}% ({dh.index[-1]:%Y-%m})")

    for w in warnings:
        # the "::warning::" prefix makes GitHub show it as a yellow note on the run
        print(f"::warning::{w}" if os.environ.get("GITHUB_ACTIONS") else f"\nWARNING: {w}")

    if errors:
        print("\nCHECKS FAILED - data.json NOT updated:")
        for e in errors:
            print("  -", e)
        sys.exit(1)

    with open(OUTPUT, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    print(f"\nAll integrity checks passed. Saved {OUTPUT}.")


if __name__ == "__main__":
    main()
