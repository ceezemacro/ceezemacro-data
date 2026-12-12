"""Writes hungary.html: the page markup (cards from the list below) plus its chart config."""
SRC = '<a href="https://statisztika.mnb.hu/en" target="_blank" rel="noopener">MNB</a>'
CSV = '<button class="cp">Copy CSV</button>'

SECTIONS = [
  ("growth", "Inflation, growth and housing", [
    ("cpi", "wide hero", "Contributions to annual CPI inflation, percentage points; line = headline inflation, %",
     f"Source: {SRC} (consumer price data from the Hungarian Central Statistical Office). Contributions are author's calculations: each group's annual inflation multiplied by its basket weight for that year. They approximate the headline rate; since 2015 the gap is usually under 0.1pp."),
    ("cpil", "", "Annual inflation by group, %",
     f"Source: {SRC}. Market services exclude regulated prices; regulated prices are those set or capped by the state."),
    ("gdp", "", "Real GDP, change on the same quarter a year earlier, %",
     f"Source: {SRC}, main economic and financial indicators (data from the Hungarian Central Statistical Office)."),
    ("unemp", "", "ILO unemployment rate, %",
     f"Source: {SRC}, main economic and financial indicators (data from the Hungarian Central Statistical Office)."),
    ("house", "", "MNB house price index, deflated by consumer prices, 2001 Q1 = 100",
     f"Source: {SRC} House Price Index. Real terms: nominal prices deflated by the consumer price index. The MNB notes that recent data are revised in later releases."),
  ]),
  ("external", "External accounts and the forint", [
    ("ca", "wide", "Current account balance, EUR bn: quarterly (bars) and rolling four-quarter sum (line)",
     f"Source: {SRC} balance of payments (BPM6). Rolling four-quarter sum: author's calculation. Below zero = deficit."),
    ("fx", "", "Forints per euro, monthly average",
     f"Source: {SRC}. A higher number means a weaker forint."),
    ("reer", "", "Effective exchange rate indices of the forint, 2000 = 100",
     f'Source: {SRC}. Nominal: against a basket of trading partners\' currencies. Real: adjusted for relative consumer (CPI) or producer (PPI) prices. <span id="n-reer"></span>'),
  ]),
  ("reserves", "Reserves and gold", [
    ("res", "", "International reserves by type, end of month, EUR bn",
     f"Source: {SRC}, international reserves (IMF SDDS template). Valued in euros, so totals move with exchange rates and the gold price as well as with MNB activity."),
    ("gshare", "", "Gold as a share of international reserves, %",
     f"Source: {SRC}; author's calculations. The share rises with both purchases and the gold price."),
  ]),
  ("debt", "Government debt", [
    ("cgd", "wide", "Debt securities issued by central government, by holder, market value, end of month, HUF tn",
     f"Source: {SRC} securities statistics. Consolidated: excludes securities held by the government sector itself. \"Households and firms\" = households, non-profit institutions and non-financial corporations."),
    ("flow", "wide", "Net purchases of central government securities over the past 12 months, by holder, HUF tn; line = all holders",
     f"Source: {SRC} securities statistics, monthly transactions; rolling 12-month sums are author's calculations. Transactions are net purchases at market value and exclude price and exchange-rate effects, so they show who is actually buying. Below zero = net selling."),
    ("shares", "", "Share of central government securities held by non-residents and by households, %",
     f"Source: {SRC}; author's calculations, as a share of the consolidated total."),
    ("ggd", "", "General government (Maastricht) debt: share held abroad and share in foreign currency, %",
     f"Source: {SRC} financial accounts; consolidated debt at nominal value; author's calculations."),
  ]),
]


def card(key, cls, sub, src):
    hero = "hero" in cls
    cls = " ".join(c for c in cls.split() if c != "hero")
    return f'''      <article class="card{(' ' + cls) if cls else ''}" data-c="{key}">
        <div class="ch"><div><h3 id="t-{key}">&nbsp;</h3><p class="sub">{sub}</p></div><div class="tools">{CSV}</div></div>
        <div class="lg"></div>
        <div class="fig{' hero' if hero else ''}"><svg tabindex="0" role="img" aria-label="{sub}"></svg><div class="tt" hidden></div></div>
        <p class="src">{src}</p>
        <details class="tv"><summary>Table view</summary><div class="scroll"></div></details>
      </article>'''


sections = "\n\n".join(f'''<section class="band sec" id="{sid}">
  <div class="wrap">
    <h2>{title}</h2>
    <div class="grid two">
{chr(10).join(card(*c) for c in cards)}
    </div>
  </div>
</section>''' for sid, title, cards in SECTIONS)

PAGE_JS = open("tools/hungary_page.js").read()

html = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CEEzeMacro Data: Hungary</title>
<meta name="description" content="Hungarian inflation, growth, current account, forint, MNB reserves and gold, and who holds Hungarian government debt.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Condensed:wght@600&family=IBM+Plex+Sans:wght@400;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="assets/charts.css">
</head>
<body class="hu">
<header class="band mast">
  <div class="wrap">
    <a class="logo" href="index.html">CEEzeMacro <span>Data</span></a>
    <nav aria-label="Countries">
      <a href="index.html">Czechia</a>
      <span>Poland <small>(soon)</small></span>
      <a href="hungary.html" aria-current="page">Hungary</a>
      <span>Russia <small>(soon)</small></span>
    </nav>
  </div>
</header>

<section class="band hd" id="top">
  <div class="wrap">
    <h1 id="t-hero">Hungary: inflation, the forint, reserves and government debt</h1>
    <p class="lede">Prices, growth, external accounts, MNB reserves and who holds the government's debt. <span id="asof"></span></p>
    <p class="proto" id="upd" data-prefix="Updated automatically from MNB statistics; last checked">Updated automatically from MNB statistics.</p>
    <div class="tiles" id="tiles"></div>
    <div class="ctrl">
      <span class="lab" id="rlab">Time range</span>
      <div class="grp" role="group" aria-labelledby="rlab" id="range">
        <button data-r="3">3Y</button><button data-r="5">5Y</button><button data-r="10" aria-pressed="true">10Y</button><button data-r="0">Max</button>
      </div>
      <nav class="jump" aria-label="Sections"><a href="#growth">Inflation and growth</a><a href="#external">External accounts</a><a href="#reserves">Reserves and gold</a><a href="#debt">Government debt</a></nav>
    </div>
  </div>
</section>

{sections}

<footer class="band foot">
  <div class="wrap">
    <span>CEEzeMacro Data: macro and balance-of-payments charts for the CEE3 and Russia. Commentary at <a href="https://ceezemacro.substack.com/" target="_blank" rel="noopener">ceezemacro.substack.com</a>.</span>
    <span>Data: <a href="https://statisztika.mnb.hu/en" target="_blank" rel="noopener">Magyar Nemzeti Bank</a>. Transformations noted under each chart.</span>
  </div>
</footer>

<script>
{PAGE_JS}
</script>
<script src="assets/charts.js"></script>
</body>
</html>
'''
open("hungary.html", "w").write(html)
print("wrote hungary.html", len(html))
