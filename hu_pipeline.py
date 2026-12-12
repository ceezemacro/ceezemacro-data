"""
hu_pipeline.py  -  CEEzeMacro Data pipeline (Hungary)

Downloads the MNB's statistics files from statisztika.mnb.hu, applies the page's
transformations, runs integrity checks, and writes data_hu.json: the file hungary.html reads.
It reads the MNB's original file layouts, so no manual spreadsheet work is needed.

Where it runs:
  - On GitHub, every weekday, as a step in .github/workflows/update-data.yml.
  - Locally:  python hu_pipeline.py                 (downloads the files)
              python hu_pipeline.py --local DIR     (uses files you already downloaded)

Failure handling, section by section (CPI, reserves, debt holders, ...):
  - If a file can't be downloaded or read, or its numbers fail a check, that section keeps the data
    the live site already shows, and the run adds a yellow warning. The other sections still update.
  - If any section has gone more than MAX_STALE_DAYS without a fresh update, the run fails, so
    GitHub emails you.
"""
import argparse
import io
import json
import os
import re
import sys
import time
import warnings
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import requests

warnings.filterwarnings("ignore")          # pandas/openpyxl chatter about old Excel styles

OUTPUT = "data_hu.json"
BASE = "https://statisztika.mnb.hu"
MAX_STALE_DAYS = 10
RETRY_WAITS = [0, 30, 120]
UA = {"User-Agent": "Mozilla/5.0 (CEEzeMacro Data pipeline; +https://ceezemacro.substack.com)"}

# Each MNB file: the page it is published on (used to find it again if its name changes) and its usual address.
# For files whose name carries the date (the house price index), `pattern` finds the newest one on the page.
SOURCES = {
    "cpi": dict(page="/statistical-topics/prices_-exchange-rates/consumer-prices/consumer-price-index-time-series-based-on-hcso",
                file="/timeseries/en0201_fogyarindex.xls", pattern=r"en0201_fogyarindex[^\"']*\.xlsx?"),
    "main": dict(page="/statistical-topics/monetary-policy-statistics/main-economic-and-financial-indicators/main-economic-and-financial-indicators",
                 file="/sw/static/file/en0101_osszefoglalo.xlsx", pattern=r"en0101_osszefoglalo[^\"']*\.xlsx?"),
    "fx": dict(page="/statistical-topics/prices_-exchange-rates/exchange-rates/exchange-rate-statistics",
               file="/timeseries/en0301_arfolyam.xls", pattern=r"en0301_arfolyam[^\"']*\.xlsx?"),
    "neer": dict(page="/statistical-topics/prices_-exchange-rates/exchange-rates/exchange-rate-statistics",
                 file="/timeseries/en0302_neer.xls", pattern=r"en0302_neer[^\"']*\.xlsx?"),
    "bop": dict(page="/statistical-topics/balance-of-payments-and-related-statistics/balance-of-payments_-international-investment-postion/statistical-release---quaterly-time-series-data",
                file="/timeseries/Bpm6FmuqFobbSzamokEurEn.xlsx", pattern=r"Bpm6FmuqFobbSzamokEurEn[^\"']*\.xlsx?"),
    "reserves": dict(page="/statistical-topics/international-reserves/international-reserves/international-reserves",
                     file="/timeseries/en0403_tartalek.xls", pattern=r"en0403_tartalek[^\"']*\.xlsx?"),
    "securities": dict(page="/statistical-topics/securities/data-on-securities-issued-by-hungarian-residents-in-a-breakdown-by-issuer-and-holding-sectors/time-series-securities-data",
                       file="/timeseries/idosoros-havi-en.xlsx", pattern=r"idosoros-havi-en[^\"']*\.xlsx?"),
    "debt": dict(page="/statistical-topics/financial-accounts/financial-accounts-by-intitutional-sectors-_corporations_-general-government_-households_-non-profit-intitutions_-rest-of-the-world_/detailed-quarterly-time-series-by-sectors",
                 file="/timeseries/adossag_en.xlsx", pattern=r"adossag_en[^\"']*\.xlsx?"),
    "house": dict(page="/statistical-topics/prices_-exchange-rates/house-prices/statistical-release---mnb-house-price-index",
                  file=None, pattern=r"MNB_house_price_index_(\d{4})Q(\d)[^\"']*\.xlsx",
                  guess="/timeseries/MNB_house_price_index_{y}Q{q}.xlsx"),
}
# Which page sections each file feeds
SECTIONS = {"cpi": ["cpi"], "main": ["gdp", "unemp"], "fx": ["fx"], "neer": ["reer"], "bop": ["ca"],
            "reserves": ["res"], "securities": ["cgd", "flow"], "debt": ["ggd"], "house": ["house"]}
# How old each section's latest data point may be before it counts as stale (CPI ~monthly, debt ~quarterly)
FRESH_DAYS = {"cpi": 75, "gdp": 200, "unemp": 100, "fx": 75, "reer": 120, "ca": 200, "res": 75,
              "cgd": 110, "flow": 110, "ggd": 230, "house": 300}
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
# The MNB's English files sometimes use Hungarian month abbreviations (e.g. "Jún.", "Szept.")
HU_MONTHS = {"jan": 1, "febr": 2, "márc": 3, "marc": 3, "ápr": 4, "apr": 4, "máj": 5, "maj": 5, "jún": 6, "jun": 6,
             "júl": 7, "jul": 7, "aug": 8, "szept": 9, "szep": 9, "okt": 10, "nov": 11, "dec": 12}


def month_of(text):
    """Month number from an English or Hungarian label like 'Sept. 30.', 'Szept. 30.', 'Oct ', 'Jún.'; else None."""
    t = re.match(r"\s*([^\W\d_]+)", str(text))
    if not t:
        return None
    w = t.group(1).lower()
    for key, m in sorted(HU_MONTHS.items(), key=lambda kv: -len(kv[0])):
        if w.startswith(key):
            return m
    return MONTHS.get(w[:3])


class Unavailable(Exception):
    """A file could not be downloaded."""


# ---- downloading ---------------------------------------------------------------------------------------
def http_get(url):
    last = None
    for k, wait in enumerate(RETRY_WAITS, 1):
        if wait:
            time.sleep(wait)
        try:
            r = requests.get(url, headers=UA, timeout=(30, 180))
        except requests.RequestException as e:
            last = e.__class__.__name__
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            last = f"HTTP {r.status_code}"
            continue
        return r
    raise Unavailable(f"{url}: {last}")


def find_on_page(src):
    """Read the publishing page and return the newest file link matching the source's pattern."""
    r = http_get(BASE + src["page"])
    if r.status_code != 200:
        raise Unavailable(f"page {src['page']}: HTTP {r.status_code}")
    links = [urljoin(BASE + src["page"], h) for h in re.findall(r'href=["\']([^"\']+)["\']', r.text)]
    hits = [l for l in links if re.search(src["pattern"], l, re.I)]
    if not hits:
        raise Unavailable(f"no file matching {src['pattern']} on {src['page']}")
    def rank(l):                                         # newest year/quarter first, if the name carries one
        m = re.search(src["pattern"], l, re.I)
        return tuple(int(g) for g in m.groups() if g and g.isdigit()) if m and m.groups() else ()
    return sorted(hits, key=rank)[-1]


def looks_like_excel(b):
    """True for .xlsx (a zip, starts PK) or old .xls (OLE2) files; False for an HTML error page."""
    return len(b) > 1000 and (b[:2] == b"PK" or b[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")


def guess_dated_file(src, today=None, back=8):
    """Try the dated file name for the newest quarters first (e.g. 2026Q4, then 2026Q3, ...).
    The MNB's page builds its download links with JavaScript, so they are not in the page's HTML."""
    today = today or date.today()
    y, q = today.year, (today.month - 1) // 3 + 1
    for _ in range(back):
        url = BASE + src["guess"].format(y=y, q=q)
        r = http_get(url)                     # a network failure raises Unavailable and stops the search
        if r.status_code == 200 and looks_like_excel(r.content):
            return r.content, url
        y, q = (y, q - 1) if q > 1 else (y - 1, 4)
    raise Unavailable(f"no file at {src['guess']} for the last {back} quarters")


def fetch_file(key, local_dir=None):
    src = SOURCES[key]
    if local_dir:                                         # testing / manual runs
        cands = [p for p in Path(local_dir).iterdir() if re.search(src["pattern"], p.name, re.I)]
        if not cands:
            raise Unavailable(f"no local file for {key} in {local_dir}")
        return sorted(cands)[-1].read_bytes(), str(sorted(cands)[-1])
    url = BASE + src["file"] if src["file"] else None
    if url:
        r = http_get(url)
        if r.status_code == 200 and looks_like_excel(r.content):
            return r.content, url
    if src.get("guess"):
        try:
            return guess_dated_file(src)
        except Unavailable as e:
            print(f"  {key}: {e}; looking on the publishing page instead")
    url = find_on_page(src)                               # renamed or dated file: look it up on its page
    r = http_get(url)
    if r.status_code != 200 or not looks_like_excel(r.content):
        raise Unavailable(f"{url}: HTTP {r.status_code}, not an Excel file")
    return r.content, url


def sheet(raw, name=0):
    return pd.read_excel(io.BytesIO(raw), sheet_name=name, header=None)


# ---- small helpers -------------------------------------------------------------------------------------
def ym(d):
    return f"{d.year:04d}-{d.month:02d}"


def qend(y, q):
    return f"{int(y):04d}-{int(q) * 3:02d}"


def num(v):
    try:
        f = float(v)
        return None if pd.isna(f) else f
    except (TypeError, ValueError):
        return None


def label_row(df, text, col=0, start=0, end=None, exact=False):
    end = len(df) if end is None else end
    for i in range(start, end):
        v = df.iat[i, col]
        if isinstance(v, str) and (v.strip() == text if exact else v.strip().startswith(text)):
            return i
    raise KeyError(f"row '{text}' not found")


def pack(dates, cols, nd=2):
    return {"dates": list(dates), **{k: [None if v is None else round(v, nd) for v in vals] for k, vals in cols.items()}}


class Checks:
    def __init__(self):
        self.problems = []

    def close(self, label, a, b, tol):
        gaps = [abs(x - y) for x, y in zip(a, b) if x is not None and y is not None]
        if gaps and max(gaps) > tol:
            self.problems.append(f"{label}: off by up to {max(gaps):,.3f}")


# ---- parsers: one per MNB file, each reading the file's original layout ----------------------------------
def parse_cpi(raw, chk):
    df = sheet(raw, "12 months")
    comps = ["mgs", "food", "ind", "mserv", "menergy", "alc", "fuel", "reg"]
    weights, dates, vals = {}, [], {k: [] for k in ["headline"] + comps}
    for i in range(len(df)):
        a = df.iat[i, 0]
        if isinstance(a, (int, float)) and not isinstance(a, bool) and not pd.isna(a) and 1990 < a < 2100:
            weights[int(a)] = [num(df.iat[i, j]) for j in range(2, 10)]
        elif isinstance(a, (datetime, pd.Timestamp)) and num(df.iat[i, 1]) is not None:
            dates.append(ym(a))
            vals["headline"].append(num(df.iat[i, 1]))
            for k, j in zip(comps, range(2, 10)):
                vals[k].append(num(df.iat[i, j]))
    contrib = {k: [] for k in comps[1:]}
    for i, d in enumerate(dates):                         # group weight that year x its annual inflation / 100
        w = dict(zip(comps, weights.get(int(d[:4]), [None] * 8)))
        for k in comps[1:]:
            y = vals[k][i]
            contrib[k].append(w[k] * y / 100 if (w[k] is not None and y is not None) else None)
    summed = [sum(v[i] for v in contrib.values()) if all(v[i] is not None for v in contrib.values()) else None
              for i in range(len(dates))]
    recent = [abs(s - h) for s, h, d in zip(summed, vals["headline"], dates) if s is not None and d >= "2015"]
    if recent and max(recent) > 1.0:
        chk.problems.append(f"CPI contributions differ from headline by up to {max(recent):.2f}pp (expected < 1pp)")
    return {"cpi": pack(dates, {"headline": vals["headline"], "food": vals["food"], "ind": vals["ind"],
                                "mserv": vals["mserv"], "reg": vals["reg"], "fuel": vals["fuel"],
                                **{"c_" + k: v for k, v in contrib.items()}}, 2)}


def parse_main(raw, chk):
    df = sheet(raw, 0)
    # Columns run month by month from the first labelled year. Date them by counting months, and check each
    # column's month label: the MNB's year labels are misplaced in places (2006 and 2007 sit over July).
    month_cols = [j for j in df.columns[2:] if isinstance(df.iat[2, j], str) and month_of(df.iat[2, j])]
    j0 = month_cols[0]
    y0, m0 = int(df.iat[1, j0]), month_of(df.iat[2, j0])
    cols = {}
    for k, j in enumerate(month_cols):
        y, m = y0 + (m0 - 1 + k) // 12, (m0 - 1 + k) % 12 + 1
        if month_of(df.iat[2, j]) != m:
            raise ValueError(f"main indicators: month labels out of sequence at column {j}")
        cols[j] = f"{y:04d}-{m:02d}"

    def series(label):
        r = label_row(df, label)
        pts = [(cols[j], num(df.iat[r, j])) for j in cols if num(df.iat[r, j]) is not None]
        return [p[0] for p in pts], [p[1] for p in pts]
    gd, gv = series("GDP volume indices")
    ud, uv = series("Unemployment rate")
    fd, fv = series("Exchange rate (monthly average)")
    return {"gdp": pack(gd, {"yoy": [v - 100 for v in gv]}, 1), "unemp": pack(ud, {"rate": uv}, 2),
            "_fx_history": pack(fd, {"avg": fv}, 2)}


def parse_fx(raw, chk):
    df = sheet(raw, "monthly average")
    iso = label_row(df, "Currency ISO", col=0)
    eur = next(j for j in df.columns if str(df.iat[iso, j]).strip().upper() == "EUR")
    dates, vals = [], []
    for i in range(iso + 1, len(df)):
        p, v = df.iat[i, 0], num(df.iat[i, eur])
        if isinstance(p, str) and v is not None:
            try:
                d = datetime.strptime(p.strip(), "%Y %B")
            except ValueError:
                continue
            dates.append(ym(d))
            vals.append(v)
    return {"fx": pack(dates, {"avg": vals}, 2)}


def parse_neer(raw, chk):
    df = sheet(raw, "Price based")
    base_row = next(i for i in range(len(df)) if any(isinstance(v, str) and "2000=100" in v for v in df.iloc[i]))
    c0 = next(j for j in df.columns if isinstance(df.iat[base_row, j], str) and "2000=100" in df.iat[base_row, j])
    lab = df.iloc[base_row + 1]
    col = {name: next(j for j in df.columns if j >= c0 and lab[j] == name) for name in ["NEER", "REER CPI", "REER PPI"]}
    rows = [i for i in range(len(df)) if isinstance(df.iat[i, 1], (datetime, pd.Timestamp)) and not pd.isna(df.iat[i, 1])
            and num(df.iat[i, col["NEER"]]) is not None]
    return {"reer": pack([ym(df.iat[i, 1]) for i in rows],
                         {"neer": [num(df.iat[i, col["NEER"]]) for i in rows],
                          "reer_cpi": [num(df.iat[i, col["REER CPI"]]) for i in rows],
                          "reer_ppi": [num(df.iat[i, col["REER PPI"]]) for i in rows]}, 2)}


def parse_bop(raw, chk):
    df = sheet(raw, 0)
    hdr = label_row(df, "Euro million")
    ca = label_row(df, "1. Current account")
    pts = []
    for j in df.columns[1:]:
        m = re.match(r"(\d{4})\.Q(\d)", str(df.iat[hdr, j]))
        v = num(df.iat[ca, j])
        if m and v is not None:
            pts.append((qend(*m.groups()), v))
    d = [p[0] for p in pts]
    q = [p[1] for p in pts]
    roll = [sum(q[i - 3:i + 1]) if i >= 3 else None for i in range(len(q))]
    return {"ca": pack(d, {"q": [x / 1000 for x in q], "roll": [x / 1000 if x is not None else None for x in roll]}, 3)}


def parse_reserves(raw, chk):
    df = sheet(raw, "2006-")
    year, dates, rows, unread = None, [], [], []
    for i in range(len(df)):
        a, b = df.iat[i, 0], df.iat[i, 1]
        m = re.match(r"\s*(\d{4})\.", str(a)) if isinstance(a, str) else None
        if m:
            year = int(m.group(1))
        if year and isinstance(b, str) and num(df.iat[i, 7]) is not None:
            mo = month_of(b)
            if mo is None:
                unread.append(f"{year} '{b.strip()}'")
                continue
            dates.append(f"{year:04d}-{mo:02d}")
            rows.append([num(df.iat[i, j]) for j in range(2, 8)])
    if unread:
        chk.problems.append(f"reserves: could not read the month on {len(unread)} rows, e.g. {unread[:3]}")
    if len(set(dates)) != len(dates):
        chk.problems.append("reserves: the same month appears twice")
    gold, sdr, imf, fx, oth, tot = (list(c) for c in zip(*rows))
    chk.close("reserve components vs total", [a + b + c + e + f for a, b, c, e, f in zip(gold, sdr, imf, fx, oth)], tot, 1.0)
    return {"res": pack(dates, {"fx": [x / 1000 for x in fx], "gold": [x / 1000 for x in gold], "sdr": [x / 1000 for x in sdr],
                                "imf": [x / 1000 for x in imf], "other": [x / 1000 for x in oth], "total": [x / 1000 for x in tot],
                                "goldshare": [g / t * 100 for g, t in zip(gold, tot)]}, 3)}


def parse_securities(raw, chk):
    df = sheet(raw, "3. Central government")
    top = label_row(df, "Monthly closing positions")
    t0 = label_row(df, "Monthly transactions", start=top)
    t1 = label_row(df, "Monthly revaluations", start=t0)
    hdr = label_row(df, "Holding sectors", start=top)
    jj, dates = [], []
    for j in df.columns[1:]:
        v = df.iat[hdr, j]
        try:
            d = v if isinstance(v, (datetime, pd.Timestamp)) else datetime.strptime(str(v).strip(), "%B %Y")
        except ValueError:
            continue
        jj.append(j)
        dates.append(ym(d))

    def block(start, end):
        def row(label, exact=False):
            r = label_row(df, label, start=start, end=end, exact=exact)
            return [num(df.iat[r, j]) or 0.0 for j in jj]
        add = lambda *xs: [sum(v) for v in zip(*xs)]
        g = {"cb": row("Central Bank (S.121)"),
             "ci": row("Other monetary financial institutions (S.122, S.123)"),
             "ofc": add(row("Other financial intermediaries"), row("Financial auxiliaries"), row("Insurance corporations and pension funds")),
             "hh": add(row("Nonfinancial corporations (S.11)"), row("Households (S.14)"), row("Nonprofit institutions serving households")),
             "nonres": row("Rest of the world"),
             "total": [a - b for a, b in zip(row("Total", exact=True), row("General government (S.13)"))],
             "households": row("Households (S.14)")}
        chk.close(f"securities holder groups vs consolidated total ({df.iat[start, 0]})",
                  add(g["cb"], g["ci"], g["ofc"], g["hh"], g["nonres"]), g["total"], 0.5)
        return g
    stk, trn = block(top, t0), block(t0, t1)
    r12 = {k: [sum(v[i - 11:i + 1]) if i >= 11 else None for i in range(len(v))] for k, v in trn.items()}
    return {"cgd": pack(dates, {**{k: [x / 1000 for x in stk[k]] for k in ["cb", "ci", "ofc", "hh", "nonres", "total"]},
                                "nonres_share": [a / b * 100 for a, b in zip(stk["nonres"], stk["total"])],
                                "hh_share": [a / b * 100 for a, b in zip(stk["households"], stk["total"])]}, 3),
            "flow": pack(dates[11:], {k: [x / 1000 for x in r12[k][11:]] for k in ["cb", "ci", "ofc", "hh", "nonres", "total"]}, 3)}


def parse_debt(raw, chk):
    df = sheet(raw, "Debt - Summary")
    hdr = next(i for i in range(10) if sum(bool(re.match(r"\d{4}Q\d", str(v))) for v in df.iloc[i]) > 10)
    jj = [j for j in df.columns if re.match(r"\d{4}Q\d", str(df.iat[hdr, j]))]
    s13 = label_row(df, "General government (S.13)")
    end = label_row(df, "Central government (S.1311)", start=s13)
    row = lambda label: [num(df.iat[label_row(df, label, start=s13, end=end), j]) for j in jj]
    world, cons, fxd = row("From the rest of the world"), row("Consolidated debt of general government"), \
        row("General government debt denominated in foreign currency")
    dates = [qend(*re.match(r"(\d{4})Q(\d)", str(df.iat[hdr, j])).groups()) for j in jj]
    keep = [i for i, d in enumerate(dates) if d >= "1999-01"]     # earlier years: tiny, unrepresentative debt base
    return {"ggd": pack([dates[i] for i in keep],
                        {"foreign": [world[i] / cons[i] * 100 if cons[i] else None for i in keep],
                         "fxshare": [fxd[i] / cons[i] * 100 if cons[i] else None for i in keep],
                         "cons": [cons[i] / 1000 if cons[i] is not None else None for i in keep]}, 2)}


def parse_house(raw, chk):
    df = sheet(raw, "1.2")
    lab_r = next(i for i in range(8) if "Budapest" in [str(v).strip() for v in df.iloc[i]])
    lab = [str(v).strip() for v in df.iloc[lab_r]]
    cB, cC, cV = lab.index("Budapest"), lab.index("Cities"), lab.index("Villages")
    year, dates, rows = None, [], []
    for i in range(len(df)):
        q = df.iat[i, 1]
        if not isinstance(q, str):
            continue
        m = re.match(r"\s*(?:(\d{4})\s+)?Q([1-4])\s*$", q)
        if not m:
            continue
        year = int(m.group(1)) if m.group(1) else year
        agg = num(df.iat[i, 2])
        if year and agg is not None:
            dates.append(qend(year, m.group(2)))
            rows.append([agg, num(df.iat[i, cB]), num(df.iat[i, cC]), num(df.iat[i, cV])])
    agg, bud, cit, vil = (list(c) for c in zip(*rows))
    return {"house": pack(dates, {"agg": agg, "bud": bud, "cities": cit, "villages": vil}, 2)}


PARSERS = {"cpi": parse_cpi, "main": parse_main, "fx": parse_fx, "neer": parse_neer, "bop": parse_bop,
           "reserves": parse_reserves, "securities": parse_securities, "debt": parse_debt, "house": parse_house}


# ---- main ----------------------------------------------------------------------------------------------
def load_live():
    url = os.environ.get("LIVE_DATA_HU_URL")
    if not url:
        return None
    try:
        r = requests.get(url, headers=UA, timeout=60)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(f"  (could not read the live data_hu.json: {e})")
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", help="folder with already-downloaded MNB files")
    a = ap.parse_args(argv)
    today = date.today()
    gh = bool(os.environ.get("GITHUB_ACTIONS"))
    warn = (lambda m: print(f"::warning::{m}")) if gh else (lambda m: print(f"  WARNING: {m}"))

    data = {"updated": today.isoformat()}
    fetched, sources, failed = {}, {}, {}
    for key in SOURCES:
        chk = Checks()
        try:
            raw, where = fetch_file(key, a.local)
            out = PARSERS[key](raw, chk)
            if chk.problems:
                raise ValueError("; ".join(chk.problems))
            data.update(out)
            for s in out:
                if not s.startswith("_"):
                    fetched[s] = today.isoformat()
            sources[key] = where
            print(f"  {key:10} ok   ({', '.join(s + ' to ' + out[s]['dates'][-1] for s in out if not s.startswith('_'))})")
        except Exception as e:
            failed[key] = f"{e.__class__.__name__}: {e}"
            print(f"  {key:10} FAILED - {failed[key]}")

    if failed:                                            # keep the live site's data for the failed sections
        live = load_live()
        for key, why in failed.items():
            for s in SECTIONS[key]:
                if live and s in live:
                    data[s] = live[s]
                    fetched[s] = (live.get("fetched") or {}).get(s, live.get("updated", today.isoformat()))
                    warn(f"Hungary {s}: kept the live data ({why})")
                else:
                    warn(f"Hungary {s}: no data ({why}) and no live copy to fall back on")

    hist = data.pop("_fx_history", None)
    if hist and "fx" in data:
        first = data["fx"]["dates"][0]
        k = sum(1 for d in hist["dates"] if d < first)
        if k:
            data["fx"] = {"dates": hist["dates"][:k] + data["fx"]["dates"], "avg": hist["avg"][:k] + data["fx"]["avg"]}
            print(f"  fx: added {k} earlier months ({hist['dates'][0]} to {hist['dates'][k - 1]}) from the main-indicators table")

    # direction of the effective exchange rate index (does a higher NEER mean a weaker forint?)
    if "fx" in data and "reer" in data:
        fxm = dict(zip(data["fx"]["dates"], data["fx"]["avg"]))
        pairs = [(n, fxm[d]) for d, n in zip(data["reer"]["dates"], data["reer"]["neer"]) if d in fxm and n is not None]
        same = sum(1 for (n1, f1), (n2, f2) in zip(pairs, pairs[1:]) if (n2 - n1) * (f2 - f1) > 0)
        data["neer_up_is_weaker"] = same > (len(pairs) - 1) / 2
    data["fetched"] = fetched
    data["sources"] = sources

    missing = [s for ss in SECTIONS.values() for s in ss if s not in data]
    if missing:
        sys.exit(f"No data at all for: {missing}. Nothing written.")
    with open(OUTPUT, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    print(f"\nSaved {OUTPUT}.")

    for s, maxd in FRESH_DAYS.items():                     # data the MNB hasn't refreshed for a long time
        last = datetime.strptime(data[s]["dates"][-1] + "-28", "%Y-%m-%d").date()
        if (today - last).days > maxd:
            warn(f"Hungary {s}: latest data point {data[s]['dates'][-1]} is older than expected")
    stale = [s for s, d in fetched.items() if (today - date.fromisoformat(d)).days > MAX_STALE_DAYS]
    if stale:
        sys.exit(f"These Hungary sections have not updated for over {MAX_STALE_DAYS} days: {stale}. Check the MNB files.")
    print("Done." + (f" {len(failed)} source(s) kept from the live site." if failed else " All sources updated."))


if __name__ == "__main__":
    main()
