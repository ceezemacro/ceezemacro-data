"""
build_data_hu.py  -  prototype pipeline for the Hungary page

Reads the MNB spreadsheet export (Hungary_Official_Data.xlsx), applies the page's
transformations, runs integrity checks, and writes data_hu.json, the file hungary.html reads.

Rows are found by their labels rather than fixed positions, so a re-export with more
history or an extra row still works.

    python build_data_hu.py Hungary_Official_Data.xlsx
"""
import json
import sys
from datetime import date, datetime

from openpyxl import load_workbook

XLSX = sys.argv[1] if len(sys.argv) > 1 else "Hungary_Official_Data.xlsx"
OUT = "data_hu.json"
problems, notes = [], []


def ym(d):
    return d.strftime("%Y-%m")


def num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def find_row(rows, text, col=0, start=0, end=None, exact=False):
    """Index of the first row at or after `start` whose cell in `col` matches `text`."""
    for i in range(start, end if end is not None else len(rows)):
        v = rows[i][col]
        if isinstance(v, str) and (v.strip() == text if exact else v.strip().startswith(text)):
            return i
    raise KeyError(f"row '{text}' not found")


def pack(dates, cols, nd=2):
    out = {"dates": dates}
    for k, vals in cols.items():
        out[k] = [None if v is None else round(v, nd) for v in vals]
    return out


def check(label, a, b, tol):
    gaps = [abs(x - y) for x, y in zip(a, b) if x is not None and y is not None]
    worst = max(gaps) if gaps else 0
    if worst > tol:
        problems.append(f"{label}: off by up to {worst:,.3f}")
    return worst


wb = load_workbook(XLSX, data_only=True)

# ---- CPI: headline, components, and approximate contributions --------------------------------
rows = list(wb["Headline CPI YoY"].iter_rows(values_only=True))
COMP = ["mgs", "food", "ind", "mserv", "menergy", "alc", "fuel", "reg"]      # columns C..J
weights = {int(r[0]): [num(v) for v in r[2:10]] for r in rows if isinstance(r[0], int) and 1990 < r[0] < 2100}
cpi_dates, cpi = [], {k: [] for k in ["headline"] + COMP}
for r in rows:
    if isinstance(r[0], datetime) and num(r[1]) is not None:
        cpi_dates.append(ym(r[0]))
        cpi["headline"].append(num(r[1]))
        for k, v in zip(COMP, r[2:10]):
            cpi[k].append(num(v))
# contribution of each group = its basket weight that year x its annual inflation rate / 100
contrib = {k: [] for k in COMP[1:]}
for i, d in enumerate(cpi_dates):
    w = dict(zip(COMP, weights.get(int(d[:4]), [None] * 8)))
    for k in COMP[1:]:
        y = cpi[k][i]
        contrib[k].append(w[k] * y / 100 if (w[k] is not None and y is not None) else None)
summed = [sum(v[i] for v in contrib.values()) if all(v[i] is not None for v in contrib.values()) else None
          for i in range(len(cpi_dates))]
recent = [abs(s - h) for s, h, d in zip(summed, cpi["headline"], cpi_dates) if s is not None and d >= "2015"]
notes.append(f"CPI contributions vs headline since 2015: average gap {sum(recent) / len(recent):.2f}pp, "
             f"largest {max(recent):.2f}pp (approximation: one weight per year)")
data_cpi = pack(cpi_dates, {"headline": cpi["headline"], "food": cpi["food"], "ind": cpi["ind"],
                            "mserv": cpi["mserv"], "reg": cpi["reg"], "fuel": cpi["fuel"],
                            **{"c_" + k: v for k, v in contrib.items()}}, 2)

# ---- main indicators: GDP growth, unemployment, EURHUF --------------------------------------
rows = list(wb["Unemployment"].iter_rows(values_only=True))
hdr = rows[0]


def indicator(label):
    r = rows[find_row(rows, label)]
    pts = [(ym(hdr[j]), num(r[j])) for j in range(2, len(r)) if isinstance(hdr[j], datetime) and num(r[j]) is not None]
    return [p[0] for p in pts], [p[1] for p in pts]


d, v = indicator("GDP volume indices")
data_gdp = pack(d, {"yoy": [x - 100 for x in v]}, 1)
d, v = indicator("Unemployment rate")
data_unemp = pack(d, {"rate": v}, 2)
d, v = indicator("Exchange rate (monthly average)")
d2, v2 = indicator("Exchange rate (end of period)")
data_fx = pack(d, {"avg": v}, 2)

# ---- current account, quarterly, EUR million ----------------------------------------------
rows = [r for r in wb["Current Account Rolling"].iter_rows(values_only=True) if isinstance(r[1], datetime) and num(r[2]) is not None]
ca_d = [ym(r[1]) for r in rows]
ca_q = [num(r[2]) for r in rows]
roll = [sum(ca_q[i - 3:i + 1]) if i >= 3 else None for i in range(len(ca_q))]
check("current account rolling sum vs your column D", roll, [num(r[3]) for r in rows], 0.01)
data_ca = pack(ca_d, {"q": [x / 1000 for x in ca_q], "roll": [x / 1000 if x is not None else None for x in roll]}, 3)

# ---- effective exchange rates (2000 = 100) -------------------------------------------------
rows = list(wb["Effective Exchange Rate"].iter_rows(values_only=True))
base_row = next(r for r in rows if any(isinstance(v, str) and "2000=100" in v for v in r))
c0 = next(j for j, v in enumerate(base_row) if isinstance(v, str) and "2000=100" in v)
lab = next(r for r in rows if "REER CPI" in [v for v in r if isinstance(v, str)])
cols = {name: next(j for j in range(c0, len(lab)) if lab[j] == name) for name in ["NEER", "REER CPI", "REER PPI"]}
rr = [r for r in rows if isinstance(r[1], datetime) and num(r[cols["NEER"]]) is not None]
reer_d = [ym(r[1]) for r in rr]
data_reer = pack(reer_d, {"neer": [num(r[cols["NEER"]]) for r in rr], "reer_cpi": [num(r[cols["REER CPI"]]) for r in rr],
                          "reer_ppi": [num(r[cols["REER PPI"]]) for r in rr]}, 2)
# direction check: does a higher NEER mean a weaker forint? compare with EURHUF month on month
fx_map = dict(zip(data_fx["dates"], data_fx["avg"]))
pairs = [(a, fx_map[d]) for d, a in zip(reer_d, data_reer["neer"]) if d in fx_map]
same_dir = sum(1 for (a1, f1), (a2, f2) in zip(pairs, pairs[1:]) if (a2 - a1) * (f2 - f1) > 0)
notes.append(f"NEER moves in the same direction as EURHUF in {same_dir / (len(pairs) - 1):.0%} of months "
             f"(so a higher index = {'weaker' if same_dir > (len(pairs) - 1) / 2 else 'stronger'} forint)")
NEER_UP_IS_WEAKER = same_dir > (len(pairs) - 1) / 2

# ---- international reserves, EUR million ---------------------------------------------------
rows = [r for r in wb["International Reserves"].iter_rows(values_only=True) if isinstance(r[2], datetime) and num(r[8]) is not None]
res_d = [ym(r[2]) for r in rows]
gold, sdr, imf, fx, oth, tot = ([num(r[j]) for r in rows] for j in range(3, 9))
check("reserve components vs total", [a + b + c + e + f for a, b, c, e, f in zip(gold, sdr, imf, fx, oth)], tot, 1.0)
data_res = pack(res_d, {"fx": [x / 1000 for x in fx], "gold": [x / 1000 for x in gold], "sdr": [x / 1000 for x in sdr],
                        "imf": [x / 1000 for x in imf], "other": [x / 1000 for x in oth], "total": [x / 1000 for x in tot],
                        "goldshare": [g / t * 100 for g, t in zip(gold, tot)]}, 3)

# ---- central government debt securities by holder, HUF billion, market value -----------------
rows = list(wb["Central Gov't Debt Holders"].iter_rows(values_only=True))
top = find_row(rows, "Monthly closing positions")
end = find_row(rows, "Monthly transactions")
hdr = rows[top]
jj = [j for j in range(2, len(hdr)) if isinstance(hdr[j], datetime)]


def block(top, end):
    """Holder groups built from the MNB's own sector rows (S-codes), so the raw MNB file works too."""
    def row(label, exact=False):
        r = rows[find_row(rows, label, col=0, start=top, end=end, exact=exact)]
        return [num(r[j]) or 0.0 for j in jj]
    add = lambda *xs: [sum(v) for v in zip(*xs)]
    g = {
        "cb": row("Central Bank (S.121)"),
        "ci": row("Other monetary financial institutions (S.122, S.123)"),
        "ofc": add(row("Other financial intermediaries"), row("Financial auxiliaries"), row("Insurance corporations and pension funds")),
        "hh": add(row("Nonfinancial corporations (S.11)"), row("Households (S.14)"), row("Nonprofit institutions serving households")),
        "nonres": row("Rest of the world"),
        "total": [a - b for a, b in zip(row("Total", exact=True), row("General government (S.13)"))],   # consolidated
        "households": row("Households (S.14)"),
    }
    check(f"holder groups vs consolidated total ({rows[top][0]})",
          add(g["cb"], g["ci"], g["ofc"], g["hh"], g["nonres"]), g["total"], 0.5)   # 2019 figures are rounded to 0.1
    return g


def yours(label, start, end):
    """Your own rows in column B, used only to check the calculations above."""
    r = rows[find_row(rows, label, col=1, start=start, end=end)]
    return [num(r[j]) for j in jj]


stk = block(top, end)
for k, lab in [("cb", "Central Bank"), ("ci", "Credit Institutions & MMFs"), ("ofc", "Other Financial Corps."),
               ("hh", "Other Non-Financial Resident"), ("nonres", "Non-Residents"), ("total", "Total Consolidated")]:
    check(f"stocks, {lab}: vs your column B row", stk[k], yours(lab, top, end), 0.01)

# monthly transactions (net purchases, excluding price and exchange-rate effects) -> rolling 12-month sums
t0 = find_row(rows, "Monthly transactions")
t1 = find_row(rows, "Monthly revaluations")
trn = block(t0, t1)
r12 = {k: [sum(v[i - 11:i + 1]) if i >= 11 else None for i in range(len(v))] for k, v in trn.items()}
mine = find_row(rows, "Total", col=0, start=t0, end=t1, exact=True)
for k, lab in [("cb", "Central Bank"), ("ci", "Credit Institutions & MMFs"), ("ofc", "Other Financial Corps."),
               ("hh", "Other Non-Financial Resident"), ("nonres", "Non-Residents"), ("total", "Total Consolidated")]:
    check(f"12-month net purchases, {lab}: vs your Excel row", r12[k], yours(lab, mine + 1, t1), 0.01)

dates_cgd = [ym(hdr[j]) for j in jj]
data_cgd = pack(dates_cgd, {
    **{k: [x / 1000 for x in stk[k]] for k in ["cb", "ci", "ofc", "hh", "nonres", "total"]},
    "nonres_share": [a / b * 100 for a, b in zip(stk["nonres"], stk["total"])],
    "hh_share": [a / b * 100 for a, b in zip(stk["households"], stk["total"])]}, 3)
first = 11                                   # the first full 12-month window
data_flow = pack(dates_cgd[first:], {k: [x / 1000 for x in r12[k][first:]] for k in ["cb", "ci", "ofc", "hh", "nonres", "total"]}, 3)

# ---- general government (Maastricht) debt: foreign-held and FX shares, quarterly -------------
rows = list(wb["Gen Govt Debt Stocks - Summary"].iter_rows(values_only=True))
dr = next(r for r in rows if sum(isinstance(v, datetime) for v in r) > 10)
jj = [j for j in range(1, len(dr)) if isinstance(dr[j], datetime)]
row = lambda label: [num(rows[find_row(rows, label)][j]) for j in jj]
row_world, cons, fxd, pct = (row("From the rest of the world"), row("Consolidated debt of general government"),
                             row("General government debt denominated in foreign currency"), row("% Foreign"))
fshare = [a / b * 100 if b else None for a, b in zip(row_world, cons)]
check("foreign share vs your % Foreign row", fshare, [p * 100 if p is not None else None for p in pct], 0.01)
start = next(i for i, d in enumerate(jj) if dr[d].year >= 1999)       # earlier years: tiny, unrepresentative debt base
data_ggd = pack([ym(dr[j]) for j in jj][start:], {"foreign": fshare[start:],
                                                  "fxshare": [a / b * 100 if b else None for a, b in zip(fxd, cons)][start:],
                                                  "cons": [x / 1000 for x in cons][start:]}, 2)

# ---- real house prices (MNB house price index, deflated by CPI) ----------------------------
rows = list(wb["House Index"].iter_rows(values_only=True))
labels = rows[2]
cB, cC, cV = (labels.index(x) for x in ["Budapest", "Cities", "Villages"])
hr = [r for r in rows if isinstance(r[0], datetime) and num(r[2]) is not None]
data_house = pack([ym(r[0]) for r in hr], {"agg": [num(r[2]) for r in hr], "bud": [num(r[cB]) for r in hr],
                                           "cities": [num(r[cC]) for r in hr], "villages": [num(r[cV]) for r in hr]}, 2)

data = {"updated": date.today().isoformat(), "neer_up_is_weaker": NEER_UP_IS_WEAKER,
        "cpi": data_cpi, "gdp": data_gdp, "unemp": data_unemp, "ca": data_ca, "fx": data_fx, "reer": data_reer,
        "res": data_res, "cgd": data_cgd, "flow": data_flow, "ggd": data_ggd, "house": data_house}
with open(OUT, "w") as f:
    json.dump(data, f, separators=(",", ":"))

print(f"Saved {OUT}.\nLatest figures:")
L = lambda k, s: (data[k]["dates"][-1], data[k][s][-1])
for label, k, s in [("CPI, y/y %", "cpi", "headline"), ("Market services, y/y %", "cpi", "mserv"),
                    ("GDP, y/y %", "gdp", "yoy"), ("Unemployment %", "unemp", "rate"),
                    ("Current account, 4Q sum EUR bn", "ca", "roll"), ("EURHUF monthly average", "fx", "avg"),
                    ("Reserves EUR bn", "res", "total"), ("Gold share of reserves %", "res", "goldshare"),
                    ("Non-resident share, central govt securities %", "cgd", "nonres_share"),
                    ("Household share, central govt securities %", "cgd", "hh_share"),
                    ("Non-residents, 12m net purchases HUF tn", "flow", "nonres"), ("All holders, 12m net purchases HUF tn", "flow", "total"),
                    ("Foreign share, general govt debt %", "ggd", "foreign"), ("FX share, general govt debt %", "ggd", "fxshare"),
                    ("Real house prices (index)", "house", "agg")]:
    d, v = L(k, s)
    print(f"  {label:48} {v:>10,.2f}   ({d})")
for n in notes:
    print("  note:", n)
print("\nCHECKS FAILED:\n  - " + "\n  - ".join(problems) if problems else "\nAll integrity checks passed.")
