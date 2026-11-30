"""Tests for BinSight diversion analytics ledger, contamination math, and CSV/JSON exports."""

from __future__ import annotations

import csv
import io

import pytest

from app.analytics import DiversionLedger
from app.classifier import triage_item
from app.models import TriageRequest


def test_ledger_aggregation_and_filtering():
    test_ledger = DiversionLedger(seed=False)
    r1 = triage_item(TriageRequest(municipality_id="seattle", preset_id="greasy_pizza_box"))
    r2 = triage_item(TriageRequest(municipality_id="austin", preset_id="pla_compostable_cup"))
    r3 = triage_item(TriageRequest(municipality_id="nyc", preset_id="lithium_battery"))

    test_ledger.record(r1)
    test_ledger.record(r2)
    test_ledger.record(r3)

    all_summary = test_ledger.summarize("all")
    assert all_summary.total_triages == 3
    expected_fines = round(
        r1.mrf_impact.avoided_contamination_cost_usd
        + r2.mrf_impact.avoided_contamination_cost_usd
        + r3.mrf_impact.avoided_contamination_cost_usd,
        2,
    )
    assert all_summary.avoided_contamination_fines_usd == pytest.approx(expected_fines, abs=1e-2)
    assert all_summary.high_risk_interceptions == 3
    assert all_summary.diverted_lbs > 0
    assert all_summary.co2e_saved_kg > 0

    seattle_summary = test_ledger.summarize("seattle")
    assert seattle_summary.total_triages == 1
    assert seattle_summary.municipality_filter == "seattle"


def test_csv_export_columns_and_rows():
    test_ledger = DiversionLedger(seed=False)
    test_ledger.record(triage_item(TriageRequest(municipality_id="seattle", preset_id="hdpe_jug")))
    test_ledger.record(triage_item(TriageRequest(municipality_id="seattle", preset_id="chip_bag")))

    csv_text = test_ledger.export_csv("seattle")
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 2
    assert rows[0]["municipality_id"] == "seattle"
    assert "avoided_contamination_cost_usd" in rows[0]
    assert "co2e_saved_kg" in rows[0]
    assert rows[0]["item_id"] == "hdpe_jug"
    assert rows[1]["item_id"] == "chip_bag"


def test_json_export_schema():
    test_ledger = DiversionLedger(seed=True)
    payload = test_ledger.export_json_payload("all")
    assert payload["schema_version"] == "binsight-municipal-audit/1.0"
    assert payload["summary"]["total_triages"] == len(payload["events"])
    assert len(payload["summary"]["top_confusion_items"]) > 0
