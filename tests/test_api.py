"""End-to-end API tests for BinSight FastAPI endpoints and SPA/static delivery."""

from __future__ import annotations

import csv
import io

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_endpoint():
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["service"] == "binsight"
    assert body["municipalities_loaded"] >= 4
    assert body["presets_loaded"] >= 6


def test_municipalities_and_presets_endpoints():
    munis = client.get("/api/municipalities")
    assert munis.status_code == 200
    muni_ids = {m["id"] for m in munis.json()}
    assert {"seattle", "san_francisco", "austin", "nyc"}.issubset(muni_ids)

    presets = client.get("/api/presets")
    assert presets.status_code == 200
    preset_ids = {p["id"] for p in presets.json()}
    assert {
        "greasy_pizza_box",
        "pla_compostable_cup",
        "lithium_battery",
        "chip_bag",
        "hdpe_jug",
        "dirty_yogurt_tub",
    }.issubset(preset_ids)


def test_triage_endpoint_and_unknown_municipality_error():
    res = client.post(
        "/api/triage",
        json={
            "municipality_id": "austin",
            "preset_id": "pla_compostable_cup",
            "record_to_ledger": True,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["bin_decision"] == "trash"
    assert data["municipality_id"] == "austin"
    assert data["audit_trace"]["rulebook_version"] == "2026.1-ARR"

    bad = client.post(
        "/api/triage",
        json={"municipality_id": "nonexistent-city-xyz", "preset_id": "hdpe_jug"},
    )
    assert bad.status_code == 400


def test_triage_image_upload_endpoint():
    fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    res = client.post(
        "/api/triage/image",
        files={"file": ("lithium_battery_pack.png", fake_png, "image/png")},
        data={"municipality_id": "nyc", "condition": "swollen"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["bin_decision"] == "hazmat"
    assert data["contamination_risk_score"] >= 95
    assert data["audit_trace"]["engine_mode"] == "visual_metadata_hybrid_v1"


def test_analytics_and_exports_endpoints():
    analytics = client.get("/api/analytics")
    assert analytics.status_code == 200
    summary = analytics.json()
    assert summary["total_triages"] > 0
    assert summary["avoided_contamination_fines_usd"] > 0

    csv_res = client.get("/api/analytics/export.csv?municipality_id=all")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "attachment;" in csv_res.headers["content-disposition"]
    parsed = list(csv.DictReader(io.StringIO(csv_res.text)))
    assert len(parsed) == summary["total_triages"]

    json_res = client.get("/api/analytics/export.json?municipality_id=all")
    assert json_res.status_code == 200
    export_data = json_res.json()
    assert export_data["schema_version"] == "binsight-municipal-audit/1.0"
    assert len(export_data["events"]) == summary["total_triages"]


def test_custom_rulebook_preview_and_spa_assets():
    rb = client.post(
        "/api/custom-rulebook",
        json={
            "zip_code": "98004",
            "name": "Bellevue",
            "accepts_curbside_compost": True,
            "accepts_pla_in_compost": False,
            "accepts_soiled_paper_in_compost": True,
            "mrf_contamination_fee_per_ton": 155,
        },
    )
    assert rb.status_code == 200
    assert rb.json()["id"] == "custom-98004"

    home = client.get("/")
    assert home.status_code == 200
    assert "BinSight" in home.text

    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "runCurrentTriage" in js.text
