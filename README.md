# CEEzeMacro Data

Macro charts for the CEE3: Czech balance of payments, CNB reserves and gold, and who holds Czech government debt; Hungarian inflation, growth, current account, forint, MNB reserves and government debt holders.
Live at **https://ceezemacro.github.io/ceezemacro-data/**. Commentary at [ceezemacro.substack.com](https://ceezemacro.substack.com/).

## How it works

| File | What it does |
|---|---|
| `arad_pipeline.py` | Pulls 26 series from the CNB ARAD API, computes rolling 12-month sums and shares, checks that components add up to totals, and writes `data.json`. |
| `index.html`, `hungary.html` | The country pages. Loads `data.json` and draws the charts; headlines and key figures are computed from the data, so they stay current. |
| `.github/workflows/update-data.yml` | Runs both pipelines every weekday (twice) (and whenever a file changes), then publishes the page with fresh data to GitHub Pages. If a check fails, nothing is published and the site keeps its last good data. |
| `assets/charts.js`, `assets/charts.css` | The chart engine and styles shared by every country page. |
| `hu_pipeline.py` | Downloads ten MNB statistics files, applies the Hungary page's calculations and checks, and writes `data_hu.json`. If a file is unavailable or fails a check, that section keeps the live site's data. |
| `build_data_hu.py` | The earlier version that built `data_hu.json` from a hand-made spreadsheet export; kept for reference. |
| `requirements.txt` | Python packages the pipeline needs. |

The ARAD API key is stored as the repository secret `ARAD_API_KEY`. It is never in the code.

## Adding a series

Find its indicator ID in ARAD, add one line to `SERIES` in `arad_pipeline.py`, then add the chart to `index.html`.

## Data source and terms

Sources: [CNB ARAD](https://www.cnb.cz/arad/), the Czech National Bank's time-series database, and the [Magyar Nemzeti Bank](https://statisztika.mnb.hu/en). Data are used under the CNB's terms of use;
transformations (rolling sums, shares, unit conversions) are the author's and are noted under each chart.
This site is not affiliated with or endorsed by the Czech National Bank or the Magyar Nemzeti Bank.
