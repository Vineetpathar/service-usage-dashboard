"""Service usage dashboard.

FastAPI app that serves one static page plus the cleaned usage data.
The raw file has a few rough edges, handled in clean() below and
listed on the page itself:

1. One exact duplicate row (2026-10-12 payments-api, twice).
2. A mislabelled row on 2026-10-19: "Payments-API" with 588,035
   requests. payments-api normally does 50-100k/day, that volume is
   web-gateway scale, and web-gateway has no row at all that day,
   so the row is reassigned to web-gateway.
3. p95_ms is null for two rows (2026-10-05 media-resize,
   2026-10-15 auth-api). They stay out of the p95 numbers.
4. 2026-10-09 search has a negative cost (-130.28) while its
   neighbours are around $116-142, so it is treated as a sign
   error and the absolute value is used.
5. Rows are not in date order, so everything is sorted first.
"""

import json
import statistics
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

BASE = Path(__file__).parent
DATA_FILE = BASE / "service-usage.json"

app = FastAPI(title="Service usage dashboard")


def load_raw():
    with open(DATA_FILE) as f:
        return json.load(f)


def clean(rows):
    """Return (cleaned_rows, fixes). fixes explains every change made."""
    fixes = []
    seen = set()
    cleaned = []

    for r in rows:
        key = (r["date"], r["service"], r["region"], r["requests"],
               r["errors"], r["p95_ms"], r["cost_usd"])
        if key in seen:
            fixes.append(
                f"Duplicate row dropped: {r['date']} {r['service']} "
                f"({r['requests']:,} requests) appeared twice.")
            continue
        seen.add(key)

        row = dict(r)
        label = row["service"]
        row["service"] = row["service"].lower()

        # See note 2 in the module docstring. The 300k cut-off is well
        # above anything payments-api ever does and well below a normal
        # web-gateway day, so only this one row trips it.
        if row["service"] == "payments-api" and row["requests"] > 300_000:
            row["service"] = "web-gateway"
            fixes.append(
                f"Reassigned the {row['date']} row labelled '{label}' "
                f"({row['requests']:,} requests) to web-gateway: "
                f"payments-api normally runs 50-100k/day, this is "
                f"web-gateway-scale traffic, and there is no "
                f"web-gateway row for that day.")

        if row["cost_usd"] < 0:
            fixes.append(
                f"Negative cost on {row['date']} {row['service']} "
                f"(${row['cost_usd']:.2f}): treated as a sign error, "
                f"used ${abs(row['cost_usd']):.2f}.")
            row["cost_usd"] = abs(row["cost_usd"])

        if row["p95_ms"] is None:
            fixes.append(
                f"No p95 recorded for {row['date']} {row['service']}: "
                f"left out of the p95 numbers instead of counting as 0.")

        cleaned.append(row)

    cleaned.sort(key=lambda r: (r["date"], r["service"]))
    fixes.append("Rows sorted by date; the input file is not in order "
                 "(the 2026-10-26 block is shuffled).")
    return cleaned, fixes


def per_service(rows):
    """Totals per service, worst error rate first."""
    grouped = {}
    for r in rows:
        s = grouped.setdefault(r["service"], {
            "service": r["service"], "requests": 0, "errors": 0,
            "cost": 0.0, "p95_values": []})
        s["requests"] += r["requests"]
        s["errors"] += r["errors"]
        s["cost"] += r["cost_usd"]
        if r["p95_ms"] is not None:
            s["p95_values"].append(r["p95_ms"])

    out = []
    for s in grouped.values():
        values = s.pop("p95_values")
        s["error_rate"] = round(100 * s["errors"] / s["requests"], 2)
        s["cost"] = round(s["cost"], 2)
        s["p95_median"] = round(statistics.median(values)) if values else None
        s["p95_max"] = max(values) if values else None
        out.append(s)
    return sorted(out, key=lambda s: -s["error_rate"])


def search_insight(rows):
    """The one thing worth acting on, worked out from the data.

    Compares search in the first 10 days against the latest day.
    Nothing here is hard-coded, so the banner stays honest if the
    data file is swapped.
    """
    search = [r for r in rows if r["service"] == "search"]
    early = search[:10]
    latest = search[-1]
    early_errors = round(statistics.median([r["errors"] for r in early]))
    early_p95 = round(statistics.median(
        [r["p95_ms"] for r in early if r["p95_ms"] is not None]))
    return {
        "service": "search",
        "early_errors_per_day": early_errors,
        "early_p95_ms": early_p95,
        "latest_date": latest["date"],
        "latest_errors": latest["errors"],
        "latest_p95_ms": latest["p95_ms"],
        "latest_error_rate": round(
            100 * latest["errors"] / latest["requests"], 2),
    }


def summarize(rows):
    dates = sorted({r["date"] for r in rows})
    latest, prev = dates[-1], dates[-2]
    today = [r for r in rows if r["date"] == latest]
    yesterday = [r for r in rows if r["date"] == prev]
    worst = max(today, key=lambda r: r["errors"] / r["requests"])
    errors_today = sum(r["errors"] for r in today)

    return {
        "latest_date": latest,
        "previous_date": prev,
        "worst_today": {
            "service": worst["service"],
            "error_rate": round(100 * worst["errors"] / worst["requests"], 2),
            "errors": worst["errors"],
            "share_of_today_errors": round(
                100 * worst["errors"] / errors_today),
            "p95_ms": worst["p95_ms"],
        },
        "total_requests": sum(r["requests"] for r in rows),
        "total_errors": sum(r["errors"] for r in rows),
        "total_cost": round(sum(r["cost_usd"] for r in rows), 2),
        "errors_today": errors_today,
        "errors_yesterday": sum(r["errors"] for r in yesterday),
        "insight": search_insight(rows),
        "per_service": per_service(rows),
    }


ROWS, FIXES = clean(load_raw())
SUMMARY = summarize(ROWS)


@app.get("/api/usage")
def usage(service: str | None = None, date_from: str | None = None,
          date_to: str | None = None):
    """Cleaned rows, optionally filtered by service and date range."""
    out = ROWS
    if service:
        out = [r for r in out if r["service"] == service.lower()]
    if date_from:
        out = [r for r in out if r["date"] >= date_from]
    if date_to:
        out = [r for r in out if r["date"] <= date_to]
    return {"rows": out, "count": len(out)}


@app.get("/api/summary")
def summary():
    return {**SUMMARY, "data_quality": FIXES}


@app.get("/")
def index():
    return FileResponse(BASE / "index.html")
