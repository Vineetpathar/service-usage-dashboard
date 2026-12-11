# Service usage dashboard

A small dashboard over 30 days of per-service usage data
(2026-10-01 to 2026-10-30, 8 services), built to answer one
question quickly: what needs attention first?

The answer in this data is **search**. It goes from roughly
1.5k errors/day and a p95 around 230–250 ms at the start of the month
to 9,911 errors and a p95 of 1,389 ms on Oct 30 — a 3.59% error
rate, and 77% of all errors that day. Everything else is broadly
flat, so the page leads with that instead of burying it in a table.

## Run it

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Then open http://127.0.0.1:8000

Tests:

```bash
python -m pytest -q
```

## What's here

- `main.py` — FastAPI app. Cleans the data, serves the page at `/`,
  the cleaned rows at `/api/usage` (filters: `service`, `date_from`,
  `date_to`, e.g. `/api/usage?service=search&date_from=2026-10-21`),
  and the headline numbers at `/api/summary`.
- `index.html` — one static page, vanilla JS, no build step. Three
  big numbers up top (worst error rate today, 30-day cost, errors
  today vs yesterday), the search banner, a per-service table with
  service and date-range filters, and a data-quality note.
- `service-usage.json` — the input data, as given.
- `test_data.py` — tests for the cleaning rules and the totals.

Stack choice: FastAPI plus one HTML file is the fastest thing I can
build and explain end to end. No frontend framework, no build step,
nothing to configure.

## Data quality — five things fixed before adding anything up

The raw file has 241 rows. After cleaning there are 240
(30 days × 8 services). Cleaned totals: **44,817,354 requests,
168,255 errors, $16,990.56**. If you add up the raw file you will
get different numbers, for these reasons:

1. **Duplicate row.** 2026-10-12 payments-api appears twice,
   byte-identical. One copy is dropped.
2. **Mislabelled service.** The 2026-10-19 row labelled
   "Payments-API" has 588,035 requests. payments-api normally runs
   50–100k/day; that is web-gateway-scale traffic, and web-gateway
   has no row at all that day. Service names are lower-cased and
   this row is reassigned to web-gateway. Grouping by the raw
   string would invent a 9th service and lose web-gateway for a day.
3. **Missing p95.** `p95_ms` is null on 2026-10-05 media-resize and
   2026-10-15 auth-api. Those days are left out of the p95 numbers
   rather than counted as 0.
4. **Negative cost.** 2026-10-09 search has `cost_usd: -130.28`
   while the days around it are $116–142. Treated as a sign error;
   the absolute value is used.
5. **Rows out of order.** The 2026-10-26 block is shuffled, so rows
   are sorted by date before anything is aggregated.

One thing that is *not* a problem: weekend traffic drops 40–45%
across every service. That is a normal weekly pattern, so the
dashboard does not flag it.

A smaller observation, not an alarm: reports is the slowest service
all month (daily p95 roughly 810–1,030 ms) and the most expensive
per request, but at only ~11–13k requests/day it can wait behind
search.

## With more time

I would add a per-day trend chart for search (errors and p95,
Oct 1–30) so the degradation from around Oct 21 is visible at a
glance instead of only described in the banner, and put an alert
threshold on error rate so a climb like this pages someone before
it reaches 3.59%.
