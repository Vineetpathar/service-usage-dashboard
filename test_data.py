"""Tests for the cleaning in main.py.

Run with: python -m pytest -q
"""

from main import clean, load_raw, summarize

RAW = load_raw()
CLEANED, _ = clean(RAW)


def test_dedupe_removes_exact_duplicate():
    assert len(RAW) == 241
    assert len(CLEANED) == 240
    # One row per service per day after cleaning.
    keys = [(r["date"], r["service"]) for r in CLEANED]
    assert len(keys) == len(set(keys))


def test_mislabelled_row_reassigned_to_web_gateway():
    services = {r["service"] for r in CLEANED}
    assert "Payments-API" not in services
    assert len(services) == 8

    oct19 = [r for r in CLEANED if r["date"] == "2026-10-19"]
    web = [r for r in oct19 if r["service"] == "web-gateway"]
    assert len(web) == 1
    assert web[0]["requests"] == 588035

    # Nothing left under payments-api is anywhere near that size.
    payments = [r for r in CLEANED if r["service"] == "payments-api"]
    assert max(r["requests"] for r in payments) < 200000


def test_negative_cost_and_totals():
    assert all(r["cost_usd"] >= 0 for r in CLEANED)

    summary = summarize(CLEANED)
    assert summary["total_requests"] == 44_817_354
    assert summary["total_errors"] == 168_255
    assert summary["total_cost"] == 16990.56
    assert summary["errors_today"] == 12_884
    assert summary["errors_yesterday"] == 12_106
    assert summary["worst_today"]["service"] == "search"
    assert summary["worst_today"]["errors"] == 9_911
