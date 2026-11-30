"""Tests for BinSight waste classifier and municipal rulebook overrides."""

from __future__ import annotations

import pytest

from app.classifier import compute_mrf_impact, infer_item_from_image_upload, triage_item
from app.models import BinStream, CustomRulebookInput, RiskLevel, TriageRequest


def test_greasy_pizza_box_splits_with_compost_in_seattle():
    res = triage_item(TriageRequest(municipality_id="seattle", preset_id="greasy_pizza_box"))
    assert res.bin_decision == BinStream.SPLIT
    assert res.primary_bin == BinStream.COMPOST
    assert res.contamination_risk_score >= 70
    assert res.risk_level == RiskLevel.HIGH
    assert len(res.split_actions) == 2
    assert res.split_actions[0].bin_stream == BinStream.RECYCLE
    assert res.split_actions[1].bin_stream == BinStream.COMPOST
    assert any("tear off" in step.action.lower() for step in res.prep_steps)
    assert res.mrf_impact.wish_cycling_trap is True


def test_greasy_pizza_box_falls_back_to_trash_bottom_when_no_curbside_compost():
    custom = CustomRulebookInput(
        zip_code="75001",
        name="No-Compost Suburb",
        accepts_curbside_compost=False,
        accepts_pla_in_compost=False,
        accepts_soiled_paper_in_compost=False,
        mrf_contamination_fee_per_ton=130.0,
    )
    res = triage_item(
        TriageRequest(
            municipality_id="custom",
            preset_id="greasy_pizza_box",
            custom_rulebook=custom,
        )
    )
    assert res.bin_decision == BinStream.SPLIT
    assert res.split_actions[0].bin_stream == BinStream.RECYCLE
    assert res.split_actions[1].bin_stream == BinStream.TRASH
    assert res.mrf_impact.diverted_lbs == pytest.approx(0.85 * 0.5, rel=1e-2)


def test_clean_pizza_box_recycles_whole():
    res = triage_item(
        TriageRequest(
            municipality_id="seattle",
            preset_id="greasy_pizza_box",
            condition="clean",
        )
    )
    assert res.bin_decision == BinStream.RECYCLE
    assert res.contamination_risk_score < 25
    assert res.risk_level == RiskLevel.LOW


@pytest.mark.parametrize(
    ("municipality_id", "expected_bin"),
    [
        ("seattle", BinStream.COMPOST),
        ("san_francisco", BinStream.COMPOST),
        ("austin", BinStream.TRASH),
        ("nyc", BinStream.TRASH),
    ],
)
def test_pla_compostable_cup_municipal_overrides(municipality_id: str, expected_bin: BinStream):
    res = triage_item(
        TriageRequest(municipality_id=municipality_id, preset_id="pla_compostable_cup")
    )
    assert res.bin_decision == expected_bin
    assert res.audit_trace.resin_code == "#7 PLA"
    assert res.mrf_impact.wish_cycling_trap is True


def test_lithium_battery_is_critical_hazmat_everywhere():
    for muni in ("seattle", "san_francisco", "austin", "nyc"):
        res = triage_item(
            TriageRequest(municipality_id=muni, preset_id="lithium_battery", condition="swollen")
        )
        assert res.bin_decision == BinStream.HAZMAT
        assert res.risk_level == RiskLevel.CRITICAL
        assert res.contamination_risk_score >= 95
        assert res.mrf_impact.avoided_contamination_cost_usd >= 12.50


def test_multi_layer_chip_bag_is_trash():
    res = triage_item(TriageRequest(municipality_id="nyc", preset_id="chip_bag"))
    assert res.bin_decision == BinStream.TRASH
    assert res.mrf_impact.wish_cycling_trap is True
    assert res.mrf_impact.diverted_lbs == 0.0
    assert res.mrf_impact.co2e_saved_kg > 0.0


def test_hdpe_jug_recycles_and_flags_dirty_condition():
    clean_res = triage_item(TriageRequest(municipality_id="seattle", preset_id="hdpe_jug"))
    dirty_res = triage_item(
        TriageRequest(municipality_id="seattle", preset_id="hdpe_jug", condition="dirty")
    )
    assert clean_res.bin_decision == BinStream.RECYCLE
    assert clean_res.contamination_risk_score < dirty_res.contamination_risk_score
    assert clean_res.audit_trace.resin_code == "#2 HDPE"


def test_dirty_yogurt_tub_splits_foil_lid_and_recycles_when_clean():
    dirty_res = triage_item(TriageRequest(municipality_id="austin", preset_id="dirty_yogurt_tub"))
    assert dirty_res.bin_decision == BinStream.SPLIT
    assert len(dirty_res.split_actions) == 2

    clean_res = triage_item(
        TriageRequest(municipality_id="austin", preset_id="dirty_yogurt_tub", condition="clean")
    )
    assert clean_res.bin_decision == BinStream.RECYCLE
    assert clean_res.contamination_risk_score <= 25


def test_free_text_and_unknown_item_fallback():
    known_text = triage_item(
        TriageRequest(municipality_id="seattle", item_text="crinkly Doritos chip bag")
    )
    assert known_text.bin_decision == BinStream.TRASH
    assert known_text.audit_trace.detected_material_id == "chip_bag"

    unknown_text = triage_item(
        TriageRequest(municipality_id="seattle", item_text="mystery rubberized composite widget")
    )
    assert unknown_text.bin_decision == BinStream.TRASH
    assert unknown_text.audit_trace.applied_rules[0].rule_id == "FALLBACK-NO-WISHCYCLE"


def test_zip_prefix_auto_resolution():
    res = triage_item(TriageRequest(municipality_id="10001", preset_id="pla_compostable_cup"))
    assert res.municipality_id == "nyc"
    assert res.bin_decision == BinStream.TRASH


def test_image_upload_metadata_inference():
    text, signals = infer_item_from_image_upload(
        filename="greasy_pizza_box_photo.png",
        content_bytes=b"\x89PNG\r\n\x1a\nfakebytes",
        hint_text="",
    )
    assert "greasy pizza box" in text.lower()
    assert "image_format:png" in signals


def test_contamination_cost_math_exact():
    # 1.0 lb * 20x multiplier / 2000 lbs per ton * $150/ton = $1.50
    impact = compute_mrf_impact(
        weight_lbs=1.0,
        diverted_fraction=0.5,
        co2e_material_key="cardboard",
        mrf_hazard_category="fiber_grease_contaminant",
        wish_cycling_trap=True,
        mrf_contamination_fee_per_ton=150.0,
    )
    assert impact.diverted_lbs == 0.5
    assert impact.avoided_contamination_cost_usd == 1.50
    assert impact.co2e_saved_kg == pytest.approx(0.5 * 1.41, rel=1e-3)
