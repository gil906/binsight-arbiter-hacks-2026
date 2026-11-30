"""Multi-signal Waste Triage, Municipal Override & Contamination Risk Engine."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from app.models import (
    AuditTrace,
    AuditTraceRule,
    BinStream,
    CustomRulebookInput,
    MrfImpact,
    MunicipalityRulebook,
    PrepStep,
    PresetItem,
    RiskLevel,
    SplitAction,
    TriageRequest,
    TriageResult,
)
from app.municipalities import resolve_municipality

# EPA WARM-inspired kg CO2e saved per pound diverted by stream/material
CO2E_FACTORS_KG_PER_LB: dict[str, float] = {
    "cardboard": 1.41,
    "hdpe": 1.02,
    "pp": 0.95,
    "aluminum": 4.13,
    "glass": 0.14,
    "compost": 0.38,
    "hazmat_battery": 2.80,
    "wish_cycle_protection": 0.45,
}

# Realistic MRF bale-contamination multipliers (how many lbs of clean material are ruined or delayed per lb)
HAZARD_MULTIPLIERS: dict[str, float] = {
    "fire_hazard_battery": 120.0,
    "mrf_tangler_film": 35.0,
    "resin_bale_spoiler_pla": 24.0,
    "fiber_grease_contaminant": 20.0,
    "food_residue_contaminant": 16.0,
    "composite_non_recyclable": 14.0,
    "glass_breakage_risk": 8.0,
    "clean_recyclable": 2.0,
}

PRESET_ITEMS: list[PresetItem] = [
    PresetItem(
        id="greasy_pizza_box",
        name="Greasy Pizza Box",
        subtitle="Clean cardboard lid + oil-soaked bottom half",
        category="Paper & Fiber",
        material_tag="Corrugated Cardboard + Food Grease",
        typical_mistake="Tossing the whole greasy box in Recycling ruins paper pulp bales.",
        icon="pizza",
        default_weight_lbs=0.85,
        featured=True,
    ),
    PresetItem(
        id="pla_compostable_cup",
        name="Compostable PLA Cup",
        subtitle="Clear #7 bioplastic iced coffee cup",
        category="Bioplastics (#7 PLA)",
        material_tag="Polylactic Acid (#7 PLA)",
        typical_mistake="Looks like PET #1 plastic; ruins recycling bales & fails in non-industrial compost.",
        icon="cup",
        default_weight_lbs=0.06,
        featured=True,
    ),
    PresetItem(
        id="lithium_battery",
        name="Lithium-Ion Battery",
        subtitle="Swollen or dead phone / power-bank cell",
        category="Hazardous / E-Waste",
        material_tag="Lithium-Ion Cell (UN3480)",
        typical_mistake="Curbside crushing causes thermal runaway fires inside MRF compactors.",
        icon="battery",
        default_weight_lbs=0.22,
        featured=True,
    ),
    PresetItem(
        id="chip_bag",
        name="Multi-Layer Chip Bag",
        subtitle="Foil-lined crinkly snack pouch",
        category="Flexible Laminates",
        material_tag="Metallized PET / LDPE Laminate",
        typical_mistake="Foil sheen tricks residents into recycling; fused layers cannot be separated.",
        icon="snack",
        default_weight_lbs=0.05,
        featured=True,
    ),
    PresetItem(
        id="hdpe_jug",
        name="HDPE #2 Milk / Detergent Jug",
        subtitle="Rigid translucent or colored #2 bottle with cap",
        category="Rigid Plastics (#2 HDPE)",
        material_tag="High-Density Polyethylene (#2)",
        typical_mistake="Leaving liquid inside or losing loose small caps through MRF screens.",
        icon="jug",
        default_weight_lbs=0.18,
        featured=True,
    ),
    PresetItem(
        id="dirty_yogurt_tub",
        name="Dirty Yogurt Tub",
        subtitle="PP #5 plastic cup with yogurt residue & foil lid",
        category="Rigid Plastics (#5 PP)",
        material_tag="Polypropylene (#5) + Foil Seal",
        typical_mistake="Unrinsed dairy smears onto paper streams and triggers optical sorter rejection.",
        icon="yogurt",
        default_weight_lbs=0.12,
        featured=True,
    ),
    PresetItem(
        id="plastic_film_bag",
        name="Plastic Grocery Film Bag",
        subtitle="Thin stretchy LDPE #4 shopping bag",
        category="Plastic Film (#4 LDPE)",
        material_tag="Low-Density Polyethylene Film",
        typical_mistake="Wraps around MRF star-screen shafts, forcing daily manual shutdowns.",
        icon="bag",
        default_weight_lbs=0.03,
        featured=False,
    ),
    PresetItem(
        id="coffee_cup",
        name="Paper Coffee Cup",
        subtitle="Hot cup with polyethylene liner, sleeve & lid",
        category="Composite Paper",
        material_tag="PE-Lined Paperboard + #5/#6 Lid",
        typical_mistake="Plastic moisture lining prevents pulping; only the cardboard sleeve is paper-recyclable.",
        icon="coffee",
        default_weight_lbs=0.08,
        featured=False,
    ),
    PresetItem(
        id="glass_pasta_jar",
        name="Glass Pasta Sauce Jar",
        subtitle="Clear glass jar with metal twist lid",
        category="Glass & Metal",
        material_tag="Soda-Lime Glass + Steel Lid",
        typical_mistake="Food residue or broken glass contaminates paper when curbside glass is disallowed.",
        icon="jar",
        default_weight_lbs=0.75,
        featured=False,
    ),
    PresetItem(
        id="aluminum_foil_tray",
        name="Food-Stained Aluminum Tray",
        subtitle="Takeout foil pan with baked-on sauce",
        category="Metals",
        material_tag="Aluminum Foil / Pan",
        typical_mistake="Heavy food residue rejects foil; clean scrunched foil is high-value recyclable.",
        icon="foil",
        default_weight_lbs=0.14,
        featured=False,
    ),
]

PRESET_BY_ID: dict[str, PresetItem] = {item.id: item for item in PRESET_ITEMS}


def list_presets() -> list[PresetItem]:
    """Return all built-in real-world ambiguous waste presets."""
    return list(PRESET_ITEMS)


def _risk_level_from_score(score: int) -> RiskLevel:
    if score >= 85:
        return RiskLevel.CRITICAL
    if score >= 60:
        return RiskLevel.HIGH
    if score >= 30:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def _bin_label(stream: BinStream, muni: MunicipalityRulebook) -> str:
    if stream == BinStream.RECYCLE:
        if muni.stream_type == "dual_stream":
            return "Recycle (Dual-Stream Bin)"
        return "Recycle (Blue Bin)"
    if stream == BinStream.COMPOST:
        return "Compost (Green Bin)"
    if stream == BinStream.TRASH:
        return "Trash / Landfill"
    if stream == BinStream.HAZMAT:
        return "HazMat Drop-Off Only"
    return "Split Stream (Separate Parts)"


def compute_mrf_impact(
    weight_lbs: float,
    diverted_fraction: float,
    co2e_material_key: str,
    mrf_hazard_category: str,
    wish_cycling_trap: bool,
    mrf_contamination_fee_per_ton: float,
) -> MrfImpact:
    """Compute diverted weight, avoided MRF contamination fine ($), and CO2e saved (kg)."""
    diverted_lbs = round(weight_lbs * max(0.0, min(1.0, diverted_fraction)), 3)
    multiplier = HAZARD_MULTIPLIERS.get(mrf_hazard_category, 5.0)

    # Avoided MRF contamination surcharge = (effective contaminated lbs / 2000) * $/ton
    effective_contaminated_lbs = weight_lbs * multiplier
    avoided_cost_usd = round((effective_contaminated_lbs / 2000.0) * mrf_contamination_fee_per_ton, 2)
    if mrf_hazard_category == "fire_hazard_battery":
        # Add conservative amortized fire-suppression / MRF line-stoppage risk per battery
        avoided_cost_usd = round(max(avoided_cost_usd, 12.50), 2)

    factor = CO2E_FACTORS_KG_PER_LB.get(co2e_material_key, 0.35)
    if diverted_lbs > 0:
        co2e_saved_kg = round(diverted_lbs * factor, 3)
    elif wish_cycling_trap:
        # Keeping a non-recyclable contaminant out of recycling protects ~3x its mass of clean fiber
        co2e_saved_kg = round(weight_lbs * 3.0 * CO2E_FACTORS_KG_PER_LB["wish_cycle_protection"], 3)
    else:
        co2e_saved_kg = 0.0

    return MrfImpact(
        estimated_weight_lbs=round(weight_lbs, 3),
        diverted_lbs=diverted_lbs,
        avoided_contamination_cost_usd=avoided_cost_usd,
        co2e_saved_kg=co2e_saved_kg,
        wish_cycling_trap=wish_cycling_trap,
        mrf_hazard_category=mrf_hazard_category,
    )


def _detect_material_key(preset_id: Optional[str], item_text: Optional[str]) -> tuple[str, float, list[str]]:
    """Map preset_id or free-text description into a canonical material key + confidence + signals."""
    if preset_id and preset_id in PRESET_BY_ID:
        return preset_id, 0.98, [f"preset:{preset_id}"]

    text = (item_text or "").strip().lower()
    if not text:
        return "greasy_pizza_box", 0.5, ["fallback:default"]

    keyword_map: list[tuple[str, list[str]]] = [
        (
            "lithium_battery",
            ["lithium", "li-ion", "battery", "power bank", "vape", "e-cig", "cell pack", "swollen battery"],
        ),
        ("greasy_pizza_box", ["pizza", "greasy box", "greasy cardboard", "oily cardboard"]),
        (
            "pla_compostable_cup",
            ["pla", "compostable cup", "bioplastic", "bpi", "plant-based cup", "greenware", "#7 cup"],
        ),
        (
            "chip_bag",
            ["chip bag", "chips bag", "doritos", "mylar", "foil pouch", "snack bag", "candy wrapper", "crinkly"],
        ),
        (
            "hdpe_jug",
            ["hdpe", "#2", "milk jug", "detergent", "laundry jug", "bleach bottle", "shampoo bottle"],
        ),
        (
            "dirty_yogurt_tub",
            ["yogurt", "pp #5", "#5", "sour cream", "cottage cheese", "margarine tub", "dairy tub"],
        ),
        (
            "plastic_film_bag",
            ["grocery bag", "plastic bag", "film", "ldpe", "#4", "bubble wrap", "shrink wrap", "bread bag"],
        ),
        ("coffee_cup", ["coffee cup", "starbucks cup", "paper cup", "hot cup", "latte cup"]),
        ("glass_pasta_jar", ["glass jar", "pasta jar", "marinara", "pickle jar", "glass bottle"]),
        ("aluminum_foil_tray", ["aluminum", "foil", "tin pan", "takeout tray", "pie tin"]),
    ]

    for material_key, keywords in keyword_map:
        matched = [kw for kw in keywords if kw in text]
        if matched:
            confidence = min(0.95, 0.82 + 0.04 * len(matched))
            return material_key, confidence, [f"keyword:{kw}" for kw in matched]

    return "unknown_composite", 0.62, ["nlp:fallback_cautious_triage"]


def _extract_condition_flags(item_text: Optional[str], condition: Optional[str]) -> list[str]:
    combined = f"{item_text or ''} {condition or ''}".lower()
    flags: list[str] = []
    checks = {
        "greasy": ["greasy", "grease", "oily", "oil", "cheese"],
        "dirty": ["dirty", "residue", "food", "unrinsed", "messy", "sauce", "stained"],
        "clean": ["clean", "rinsed", "empty", "dry", "washed"],
        "swollen": ["swollen", "damaged", "puffed", "leaking", "punctured"],
        "broken": ["broken", "shattered", "cracked"],
    }
    for flag, terms in checks.items():
        if any(term in combined for term in terms):
            flags.append(flag)
    return flags


def triage_item(
    request: TriageRequest,
    engine_mode: str = "hybrid_rules_v1",
    extra_signals: Optional[list[str]] = None,
) -> TriageResult:
    """Classify a waste item under the active municipal rulebook with full audit trace."""
    t0 = time.perf_counter()
    muni = resolve_municipality(request.municipality_id, request.custom_rulebook)
    material_key, confidence, signals = _detect_material_key(request.preset_id, request.item_text)
    if extra_signals:
        signals.extend(extra_signals)
    condition_flags = _extract_condition_flags(request.item_text, request.condition)

    rules: list[AuditTraceRule] = []
    split_actions: list[SplitAction] = []
    prep_steps: list[PrepStep] = []
    resin_code: Optional[str] = None

    if material_key == "greasy_pizza_box":
        item_name = PRESET_BY_ID[material_key].name
        item_category = PRESET_BY_ID[material_key].category
        weight_lbs = PRESET_BY_ID[material_key].default_weight_lbs
        is_clean_only = "clean" in condition_flags and "greasy" not in condition_flags

        if is_clean_only:
            bin_decision = BinStream.RECYCLE
            primary_bin = BinStream.RECYCLE
            risk_score = 18
            summary_headline = "Clean cardboard box — flatten and recycle."
            why = (
                f"Because this box has no grease or cheese saturation, {muni.name} accepts clean "
                "corrugated cardboard directly in recycling."
            )
            mrf_reality = (
                "Clean corrugated fibers (OCC) are among the highest-value commodities at a MRF."
            )
            prep_steps = [
                PrepStep(
                    step_number=1,
                    part_id="box_full",
                    action="Remove liners & flatten",
                    detail="Remove wax paper, plastic pizza saver, and crumbs, then flatten the box.",
                )
            ]
            rules.append(
                AuditTraceRule(
                    rule_id="OCC-CLEAN-01",
                    part_id="box_full",
                    source=muni.agency,
                    effect="Route clean corrugated cardboard to Recycling.",
                    matched_signal="condition:clean",
                )
            )
            mrf_impact = compute_mrf_impact(
                weight_lbs, 1.0, "cardboard", "clean_recyclable", False, muni.mrf_contamination_fee_per_ton
            )
        else:
            bottom_bin = (
                BinStream.COMPOST
                if (muni.accepts_curbside_compost and muni.accepts_soiled_paper_in_compost)
                else BinStream.TRASH
            )
            bin_decision = BinStream.SPLIT
            primary_bin = bottom_bin
            risk_score = 78
            bottom_verb = "compost" if bottom_bin == BinStream.COMPOST else "trash"
            summary_headline = f"Split the box: recycle clean lid, {bottom_verb} greasy bottom."
            why = (
                f"In {muni.name}, oil-soaked cardboard cannot be pulped into new paper. "
                + (
                    "Tear off the clean top lid for recycling and place the greasy bottom in curbside compost."
                    if bottom_bin == BinStream.COMPOST
                    else "Because curbside soiled-paper composting is unavailable in this rulebook, "
                    "recycle only the clean lid and put the greasy bottom in Trash."
                )
            )
            mrf_reality = (
                "Paper mills mix cardboard with water to make pulp. Grease floats, binds to fibers, "
                "and causes weak spots that force MRFs to reject entire OCC paper bales."
            )
            split_actions = [
                SplitAction(
                    part_id="clean_lid",
                    part_label="Clean Top Lid",
                    bin_stream=BinStream.RECYCLE,
                    instruction=(
                        "Tear off unstained lid and place in Paper/Cardboard Recycling."
                        if muni.stream_type == "dual_stream"
                        else "Tear off unstained lid, flatten, and place in Blue Recycling."
                    ),
                ),
                SplitAction(
                    part_id="greasy_base",
                    part_label="Greasy Bottom Half",
                    bin_stream=bottom_bin,
                    instruction=(
                        "Tear into smaller pieces and place in Green Compost."
                        if bottom_bin == BinStream.COMPOST
                        else "Place grease-soaked bottom in Trash (no soiled-paper compost)."
                    ),
                ),
            ]
            prep_steps = [
                PrepStep(
                    step_number=1,
                    part_id="clean_lid",
                    action="Tear off the clean lid",
                    detail="Separate the oil-free top half along the back hinge and flatten it for Recycling.",
                ),
                PrepStep(
                    step_number=2,
                    part_id="greasy_base",
                    action=f"Put greasy base in {bottom_bin.value.title()}",
                    detail=(
                        "Discard any plastic pizza saver or foil liner, then compost the oil-soaked base."
                        if bottom_bin == BinStream.COMPOST
                        else "Place the grease-soaked base in Trash so it does not spoil clean paper bales."
                    ),
                ),
            ]
            rules.extend(
                [
                    AuditTraceRule(
                        rule_id="FIBER-GREASE-SPLIT",
                        part_id="clean_lid",
                        source="MRF Pulp Contamination Standard",
                        effect="Clean corrugated lid salvaged for Recycling (~50% mass).",
                        matched_signal="material:corrugated_cardboard",
                    ),
                    AuditTraceRule(
                        rule_id=(
                            "MUNI-SOILED-COMPOST"
                            if bottom_bin == BinStream.COMPOST
                            else "MUNI-NO-SOILED-COMPOST"
                        ),
                        part_id="greasy_base",
                        source=muni.agency,
                        effect=(
                            "Food-soiled paper accepted in curbside Compost."
                            if bottom_bin == BinStream.COMPOST
                            else "No soiled-paper compost; routed to Trash to protect paper bales."
                        ),
                        matched_signal=f"accepts_soiled_paper_in_compost={muni.accepts_soiled_paper_in_compost}",
                    ),
                ]
            )
            diverted_frac = 1.0 if bottom_bin == BinStream.COMPOST else 0.5
            mrf_impact = compute_mrf_impact(
                weight_lbs,
                diverted_frac,
                "cardboard",
                "fiber_grease_contaminant",
                True,
                mrf_contamination_fee_per_ton=muni.mrf_contamination_fee_per_ton,
            )

    elif material_key == "pla_compostable_cup":
        item_name = PRESET_BY_ID[material_key].name
        item_category = PRESET_BY_ID[material_key].category
        weight_lbs = PRESET_BY_ID[material_key].default_weight_lbs
        resin_code = "#7 PLA"
        if muni.accepts_curbside_compost and muni.accepts_pla_in_compost:
            bin_decision = BinStream.COMPOST
            primary_bin = BinStream.COMPOST
            risk_score = 72
            summary_headline = "Compostable PLA cup — Green Compost only, NEVER Recycling."
            why = (
                f"{muni.name} ({muni.agency}) uses industrial high-heat composting that breaks down "
                "BPI-certified #7 PLA bioplastics. Never place PLA in recycling — it looks identical to PET #1 "
                "but ruins recycled plastic resin."
            )
            prep_steps = [
                PrepStep(
                    step_number=1,
                    part_id="pla_cup",
                    action="Empty liquid & verify BPI/Compostable mark",
                    detail="Pour out leftover drink and confirm 'Compostable / #7 PLA' imprint on bottom.",
                ),
                PrepStep(
                    step_number=2,
                    part_id="pla_cup",
                    action="Place in Green Compost",
                    detail="Keep strictly out of Blue Recycling where PLA contaminates PET #1 bales.",
                ),
            ]
            rules.append(
                AuditTraceRule(
                    rule_id="MUNI-PLA-INDUSTRIAL-OK",
                    part_id="pla_cup",
                    source=muni.agency,
                    effect="Routed to industrial Compost; blocked from Recycling.",
                    matched_signal="accepts_pla_in_compost=True",
                )
            )
            diverted_frac = 1.0
        else:
            bin_decision = BinStream.TRASH
            primary_bin = BinStream.TRASH
            risk_score = 84
            summary_headline = f"Trash in {muni.name} — local compost & MRF both reject PLA."
            why = (
                f"Although labeled 'compostable', {muni.name} ({muni.agency}) does NOT accept #7 PLA bioplastics "
                "in curbside compost because local composting facilities cannot reliably break down PLA, "
                "and recycling optical sorters cannot separate it from PET #1."
            )
            prep_steps = [
                PrepStep(
                    step_number=1,
                    part_id="pla_cup",
                    action="Empty liquid and place in Trash",
                    detail=(
                        f"Do not wish-cycle in Blue Bin or put in {muni.name} Compost; "
                        "PLA degrades both streams here."
                    ),
                )
            ]
            rules.append(
                AuditTraceRule(
                    rule_id="MUNI-PLA-REJECT-OVERRIDE",
                    part_id="pla_cup",
                    source=muni.agency,
                    effect="Municipal override: PLA rejected by both Compost and Recycling → Trash.",
                    matched_signal="accepts_pla_in_compost=False",
                )
            )
            diverted_frac = 0.0

        mrf_reality = (
            "PLA melts at a much lower temperature than PET #1. Even a 1% PLA mix causes yellowing, "
            "clumping, and full rejection of recycled PET flake batches."
        )
        mrf_impact = compute_mrf_impact(
            weight_lbs,
            diverted_frac,
            "compost",
            "resin_bale_spoiler_pla",
            True,
            muni.mrf_contamination_fee_per_ton,
        )

    elif material_key == "lithium_battery":
        item_name = PRESET_BY_ID[material_key].name
        item_category = PRESET_BY_ID[material_key].category
        weight_lbs = PRESET_BY_ID[material_key].default_weight_lbs
        bin_decision = BinStream.HAZMAT
        primary_bin = BinStream.HAZMAT
        risk_score = 98 if "swollen" in condition_flags else 95
        summary_headline = "CRITICAL FIRE HAZARD — HazMat Drop-Off only. Never curbside!"
        why = (
            f"Lithium-ion batteries are strictly banned from ALL curbside bins (Recycle, Compost, and Trash) "
            f"in {muni.name}. {muni.hazmat_dropoff_note}"
        )
        mrf_reality = (
            "Compactor trucks and MRF shredders puncture lithium cells, triggering 1,000°F+ thermal runaway "
            "fires. Batteries cause hundreds of US MRF and garbage-truck fires every year."
        )
        prep_steps = [
            PrepStep(
                step_number=1,
                part_id="battery_terminals",
                action="Tape both terminals immediately",
                detail="Cover positive and negative contacts with clear packing or electrical tape to prevent shorts.",
            ),
            PrepStep(
                step_number=2,
                part_id="battery_containment",
                action="Store in a cool, dry non-metal container",
                detail=(
                    "If swollen or damaged, place in sand or kitty litter outdoors away from flammables."
                    if "swollen" in condition_flags
                    else "Place in a clear zip bag until drop-off."
                ),
            ),
            PrepStep(
                step_number=3,
                part_id="battery_dropoff",
                action="Take to certified HazMat / Call2Recycle drop-off",
                detail=muni.hazmat_dropoff_note,
            ),
        ]
        rules.append(
            AuditTraceRule(
                rule_id="HAZMAT-LI-ION-CRITICAL",
                part_id="battery_terminals",
                source="EPA / NFPA / Municipal Fire Code",
                effect="Hard block on all curbside bins; mandatory HazMat drop-off.",
                matched_signal="material:lithium_ion_cell",
            )
        )
        mrf_impact = compute_mrf_impact(
            weight_lbs,
            1.0,
            "hazmat_battery",
            "fire_hazard_battery",
            True,
            muni.mrf_contamination_fee_per_ton,
        )

    elif material_key == "chip_bag":
        item_name = PRESET_BY_ID[material_key].name
        item_category = PRESET_BY_ID[material_key].category
        weight_lbs = PRESET_BY_ID[material_key].default_weight_lbs
        resin_code = "#7 Multi-Layer"
        bin_decision = BinStream.TRASH
        primary_bin = BinStream.TRASH
        risk_score = 74
        summary_headline = "Trash — multi-layer foil/plastic pouches are non-recyclable."
        why = (
            f"Chip bags fuse thin aluminum vapor coating with plastic films. No curbside MRF in {muni.name} "
            "can separate those bonded layers, so placing them in recycling creates residue contamination."
        )
        mrf_reality = (
            "Lightweight crinkly pouches blow into paper streams on air classifiers and jam optical sorters, "
            "raising MRF residual disposal costs."
        )
        prep_steps = [
            PrepStep(
                step_number=1,
                part_id="chip_pouch",
                action="Place directly in Trash",
                detail="Do not attempt to recycle in curbside bins or grocery store film drop-offs.",
            )
        ]
        rules.append(
            AuditTraceRule(
                rule_id="COMPOSITE-MYLAR-REJECT",
                part_id="chip_pouch",
                source=muni.agency,
                effect="Multi-layer metallized film rejected by MRF → Trash.",
                matched_signal="material:metallized_laminate",
            )
        )
        mrf_impact = compute_mrf_impact(
            weight_lbs,
            0.0,
            "wish_cycle_protection",
            "composite_non_recyclable",
            True,
            muni.mrf_contamination_fee_per_ton,
        )

    elif material_key == "hdpe_jug":
        item_name = PRESET_BY_ID[material_key].name
        item_category = PRESET_BY_ID[material_key].category
        weight_lbs = PRESET_BY_ID[material_key].default_weight_lbs
        resin_code = "#2 HDPE"
        is_dirty = "dirty" in condition_flags
        bin_decision = BinStream.RECYCLE
        primary_bin = BinStream.RECYCLE
        risk_score = 38 if is_dirty else 12
        summary_headline = "High-value recyclable — empty, quick rinse, cap ON, recycle."
        why = (
            f"#2 HDPE jugs are one of the most valuable and widely recycled plastics in {muni.name}. "
            + (
                "Because your jug has residue, give it a quick 3-second rinse so liquid doesn't soak paper in the bin."
                if is_dirty
                else "Keeping the cap screwed on after emptying ensures the small cap is captured with the jug."
            )
        )
        mrf_reality = (
            "Near-infrared (NIR) optical sorters identify #2 HDPE with >96% accuracy when bottles are empty "
            "and dry. Loose caps under 2 inches fall through screens as landfill trash."
        )
        prep_steps = [
            PrepStep(
                step_number=1,
                part_id="hdpe_body",
                action="Empty completely & quick rinse",
                detail="Drain all milk or detergent; shake dry so liquids cannot spoil nearby paper.",
            ),
            PrepStep(
                step_number=2,
                part_id="hdpe_cap",
                action="Twist cap back ON before recycling",
                detail=(
                    "Place in Metal/Glass/Plastic Blue Bin (dual-stream)."
                    if muni.stream_type == "dual_stream"
                    else "Leave label on, twist cap tight, and place loose in Blue Recycling."
                ),
            ),
        ]
        rules.append(
            AuditTraceRule(
                rule_id="RESIN-HDPE2-ACCEPT",
                part_id="hdpe_body",
                source=muni.agency,
                effect="Accepted in curbside Recycling; cap-on retention enabled.",
                matched_signal="resin:#2_hdpe",
            )
        )
        mrf_impact = compute_mrf_impact(
            weight_lbs,
            1.0,
            "hdpe",
            "food_residue_contaminant" if is_dirty else "clean_recyclable",
            False,
            muni.mrf_contamination_fee_per_ton,
        )

    elif material_key == "dirty_yogurt_tub":
        item_name = PRESET_BY_ID[material_key].name
        item_category = PRESET_BY_ID[material_key].category
        weight_lbs = PRESET_BY_ID[material_key].default_weight_lbs
        resin_code = "#5 PP"
        is_clean = "clean" in condition_flags and "dirty" not in condition_flags
        bin_decision = BinStream.RECYCLE if is_clean else BinStream.SPLIT
        primary_bin = BinStream.RECYCLE
        risk_score = 20 if is_clean else 66
        summary_headline = (
            "Clean #5 PP tub — recycle directly."
            if is_clean
            else "Scrape & rinse #5 tub for Recycling; trash the foil peel lid."
        )
        why = (
            f"{muni.name} accepts clean #5 polypropylene tubs in recycling, but unrinsed dairy residue "
            "contaminates paper streams and causes optical sorters to reject the tub. Thin foil peel seals "
            "are too small for MRF recovery and go in Trash."
        )
        mrf_reality = (
            "Food residue coated onto #5 tubs smears across conveyor belts and paper bales, downgrading "
            "bale market value by $40–$90/ton."
        )
        if not is_clean:
            split_actions = [
                SplitAction(
                    part_id="pp_tub",
                    part_label="PP #5 Plastic Tub (Rinsed)",
                    bin_stream=BinStream.RECYCLE,
                    instruction="Scrape yogurt into Compost/Trash, quick-rinse, and place tub in Recycling.",
                ),
                SplitAction(
                    part_id="foil_seal",
                    part_label="Foil / Plastic Peel Lid",
                    bin_stream=BinStream.TRASH,
                    instruction="Peel completely off and place thin foil lid in Trash.",
                ),
            ]
        prep_steps = [
            PrepStep(
                step_number=1,
                part_id="foil_seal",
                action="Peel off foil lid → Trash",
                detail="Small foil-plastic peel seals slip through MRF screens and belong in Trash.",
            ),
            PrepStep(
                step_number=2,
                part_id="pp_tub",
                action="Scrape & 5-second rinse → Recycle",
                detail="Spoon-clean residue (doesn't need dishwasher perfection, just no free-flowing dairy).",
            ),
        ]
        rules.extend(
            [
                AuditTraceRule(
                    rule_id="RESIN-PP5-RINSE-REQ",
                    part_id="pp_tub",
                    source=muni.agency,
                    effect="PP #5 accepted in Recycling only after food residue removal.",
                    matched_signal="resin:#5_pp",
                ),
                AuditTraceRule(
                    rule_id="SMALL-FOIL-SEAL-TRASH",
                    part_id="foil_seal",
                    source="MRF Screen Size Rule (<2 in)",
                    effect="Thin peel lid routed to Trash.",
                    matched_signal="component:foil_peel_seal",
                ),
            ]
        )
        mrf_impact = compute_mrf_impact(
            weight_lbs,
            0.92,
            "pp",
            "clean_recyclable" if is_clean else "food_residue_contaminant",
            not is_clean,
            muni.mrf_contamination_fee_per_ton,
        )

    elif material_key == "plastic_film_bag":
        item_name = PRESET_BY_ID[material_key].name
        item_category = PRESET_BY_ID[material_key].category
        weight_lbs = PRESET_BY_ID[material_key].default_weight_lbs
        resin_code = "#4 LDPE Film"
        bin_decision = BinStream.TRASH
        primary_bin = BinStream.TRASH
        risk_score = 91
        summary_headline = "NEVER in curbside Recycling — MRF tangler! Store drop-off or Trash."
        why = (
            f"Plastic grocery bags are the #1 mechanical jammer at {muni.name} recycling facilities. "
            "Reuse them, return clean dry bags to grocery store film bins, or place in Trash."
        )
        mrf_reality = (
            "Thin plastic film wraps tightly around spinning MRF star screens, requiring workers to climb "
            "into machinery with box cutters twice per shift."
        )
        prep_steps = [
            PrepStep(
                step_number=1,
                part_id="film_bag",
                action="Keep strictly out of curbside Blue Bin",
                detail="Never bag your recyclables — dump items loose into the bin.",
            ),
            PrepStep(
                step_number=2,
                part_id="film_bag",
                action="Take clean dry film to grocery store drop-off (or Trash)",
                detail="Storefront Trex/NexTrex bins recycle clean #2/#4 film into composite decking.",
            ),
        ]
        rules.append(
            AuditTraceRule(
                rule_id="MRF-TANGLER-BAN",
                part_id="film_bag",
                source=muni.agency,
                effect="Strict curbside recycling ban on plastic film/bags.",
                matched_signal="material:ldpe_film",
            )
        )
        mrf_impact = compute_mrf_impact(
            weight_lbs,
            0.0,
            "wish_cycle_protection",
            "mrf_tangler_film",
            True,
            muni.mrf_contamination_fee_per_ton,
        )

    elif material_key == "coffee_cup":
        item_name = PRESET_BY_ID[material_key].name
        item_category = PRESET_BY_ID[material_key].category
        weight_lbs = PRESET_BY_ID[material_key].default_weight_lbs
        bin_decision = BinStream.SPLIT
        primary_bin = BinStream.TRASH
        risk_score = 68
        summary_headline = "Recycle cardboard sleeve; Trash the plastic-lined paper cup."
        why = (
            f"Standard paper coffee cups in {muni.name} are lined with waterproof polyethylene plastic "
            "that prevents pulping and composting. Only the corrugated sleeve is cleanly recyclable."
        )
        mrf_reality = (
            "Plastic-lined cups look like paper to residents, but their PE film clogs paper mill pulpers."
        )
        split_actions = [
            SplitAction(
                part_id="cup_sleeve",
                part_label="Cardboard Sleeve",
                bin_stream=BinStream.RECYCLE,
                instruction="Slide off cardboard sleeve and recycle with paper.",
            ),
            SplitAction(
                part_id="lined_cup",
                part_label="PE-Lined Paper Cup & Lid",
                bin_stream=BinStream.TRASH,
                instruction="Empty liquid and place plastic-lined cup in Trash.",
            ),
        ]
        prep_steps = [
            PrepStep(
                step_number=1,
                part_id="cup_sleeve",
                action="Remove dry cardboard sleeve → Recycle",
                detail="Corrugated sleeves are pure recyclable fiber.",
            ),
            PrepStep(
                step_number=2,
                part_id="lined_cup",
                action="Empty cup → Trash",
                detail="Unless explicitly marked BPI-certified AND accepted locally, trash the lined cup.",
            ),
        ]
        rules.append(
            AuditTraceRule(
                rule_id="COMPOSITE-PE-CUP-SPLIT",
                part_id="lined_cup",
                source=muni.agency,
                effect="PE-lined cup routed to Trash; dry sleeve salvaged to Recycling.",
                matched_signal="material:pe_lined_paperboard",
            )
        )
        mrf_impact = compute_mrf_impact(
            weight_lbs,
            0.25,
            "cardboard",
            "composite_non_recyclable",
            True,
            muni.mrf_contamination_fee_per_ton,
        )

    elif material_key == "glass_pasta_jar":
        item_name = PRESET_BY_ID[material_key].name
        item_category = PRESET_BY_ID[material_key].category
        weight_lbs = PRESET_BY_ID[material_key].default_weight_lbs
        is_broken = "broken" in condition_flags
        if is_broken or not muni.accepts_glass_curbside:
            bin_decision = BinStream.TRASH
            primary_bin = BinStream.TRASH
            risk_score = 76 if is_broken else 62
            summary_headline = (
                "Broken glass — wrap safely and place in Trash."
                if is_broken
                else f"Curbside glass not accepted in {muni.name} — drop-off or Trash."
            )
            why = (
                "Broken glass shards embed into cardboard and injure MRF hand-sorters."
                if is_broken
                else f"The active rulebook for {muni.name} disables curbside glass collection to prevent paper contamination."
            )
            prep_steps = [
                PrepStep(
                    step_number=1,
                    part_id="glass_jar",
                    action="Wrap securely or use glass drop-off",
                    detail="Never place loose broken glass in curbside recycling.",
                )
            ]
            rules.append(
                AuditTraceRule(
                    rule_id="MUNI-GLASS-BLOCK",
                    part_id="glass_jar",
                    source=muni.agency,
                    effect="Glass blocked from curbside recycling.",
                    matched_signal=f"broken={is_broken},accepts_glass={muni.accepts_glass_curbside}",
                )
            )
            diverted_frac = 0.0
            hazard = "glass_breakage_risk"
            wish_trap = True
        else:
            bin_decision = BinStream.RECYCLE
            primary_bin = BinStream.RECYCLE
            risk_score = 16
            summary_headline = "Rinse jar, keep metal lid separate or loose, and Recycle."
            why = (
                f"{muni.name} accepts clean food-grade glass jars curbside. Rinsing sauce prevents odors "
                "and fiber contamination."
            )
            prep_steps = [
                PrepStep(
                    step_number=1,
                    part_id="glass_jar",
                    action="Empty sauce & quick rinse",
                    detail="No need to remove paper label; just empty food residue.",
                ),
                PrepStep(
                    step_number=2,
                    part_id="glass_jar",
                    action="Place in Recycling",
                    detail="Place jar and clean metal lid loosely in Recycling.",
                ),
            ]
            rules.append(
                AuditTraceRule(
                    rule_id="MUNI-GLASS-ACCEPT",
                    part_id="glass_jar",
                    source=muni.agency,
                    effect="Curbside glass container accepted in Recycling.",
                    matched_signal="accepts_glass_curbside=True",
                )
            )
            diverted_frac = 1.0
            hazard = "clean_recyclable"
            wish_trap = False

        mrf_reality = (
            "Intact glass jars are infinitely recyclable, whereas broken glass shards contaminate paper "
            "bales and wear down MRF conveyors."
        )
        mrf_impact = compute_mrf_impact(
            weight_lbs, diverted_frac, "glass", hazard, wish_trap, muni.mrf_contamination_fee_per_ton
        )

    elif material_key == "aluminum_foil_tray":
        item_name = PRESET_BY_ID[material_key].name
        item_category = PRESET_BY_ID[material_key].category
        weight_lbs = PRESET_BY_ID[material_key].default_weight_lbs
        is_clean = "clean" in condition_flags and "dirty" not in condition_flags
        if is_clean and muni.accepts_clean_foil_recycle:
            bin_decision = BinStream.RECYCLE
            primary_bin = BinStream.RECYCLE
            risk_score = 15
            summary_headline = "Clean aluminum tray — scrunch into a ball and Recycle."
            why = (
                f"Clean aluminum is high-value and infinitely recyclable in {muni.name}. "
                "Scrunching foil to at least fist-size ensures eddy-current sorters catch it."
            )
            prep_steps = [
                PrepStep(
                    step_number=1,
                    part_id="foil_tray",
                    action="Wipe clean & scrunch to fist-size",
                    detail="Flat thin foil can mis-sort into paper; balled clean foil routes to metal.",
                )
            ]
            rules.append(
                AuditTraceRule(
                    rule_id="METAL-FOIL-CLEAN-OK",
                    part_id="foil_tray",
                    source=muni.agency,
                    effect="Clean aluminum accepted in Recycling.",
                    matched_signal="condition:clean",
                )
            )
            diverted_frac = 1.0
            hazard = "clean_recyclable"
            wish_trap = False
        else:
            bin_decision = BinStream.TRASH
            primary_bin = BinStream.TRASH
            risk_score = 64
            summary_headline = "Heavily food-stained foil — wipe clean to recycle, else Trash."
            why = (
                f"Baked-on food grease disqualifies foil from {muni.name} recycling. "
                "If it cannot be easily wiped clean, place it in Trash to protect clean metal bales."
            )
            prep_steps = [
                PrepStep(
                    step_number=1,
                    part_id="foil_tray",
                    action="Scrape food residue",
                    detail="If residue wipes off cleanly, scrunch and recycle; if baked-on, place in Trash.",
                )
            ]
            rules.append(
                AuditTraceRule(
                    rule_id="METAL-FOIL-SOILED-REJECT",
                    part_id="foil_tray",
                    source=muni.agency,
                    effect="Soiled foil routed to Trash to avoid bale contamination.",
                    matched_signal="condition:dirty_default",
                )
            )
            diverted_frac = 0.0
            hazard = "food_residue_contaminant"
            wish_trap = True

        mrf_reality = (
            "Recycling aluminum saves ~95% of the energy required to smelt virgin aluminum, but food-caked "
            "foil contaminates furnace melts."
        )
        mrf_impact = compute_mrf_impact(
            weight_lbs, diverted_frac, "aluminum", hazard, wish_trap, muni.mrf_contamination_fee_per_ton
        )

    else:
        item_name = (request.item_text or "Unrecognized Mixed Item").strip()[:80]
        item_category = "Ambiguous / Mixed Material"
        weight_lbs = 0.25
        bin_decision = BinStream.TRASH
        primary_bin = BinStream.TRASH
        risk_score = 58
        summary_headline = "When in doubt, leave it out — route to Trash to prevent wish-cycling."
        why = (
            f"BinSight could not verify a single clean recyclable resin or compostable fiber for '{item_name}' "
            f"under {muni.name}'s rulebook. Defaulting to Trash prevents contaminating clean recycling bales."
        )
        mrf_reality = (
            "Wish-cycling unknown mixed items drives up US residential recycling contamination (~25%), "
            "forcing entire truckloads to be landfilled at a surcharge."
        )
        prep_steps = [
            PrepStep(
                step_number=1,
                part_id="unknown_item",
                action="Check for a resin code (#1, #2, #5) or BPI logo",
                detail="If no recognized recycling symbol or single-material confirmation exists, place in Trash.",
            )
        ]
        rules.append(
            AuditTraceRule(
                rule_id="FALLBACK-NO-WISHCYCLE",
                part_id="unknown_item",
                source="EPA Anti-Wish-Cycling Safeguard",
                effect="Cautious fallback to Trash when material purity is unverified.",
                matched_signal="nlp:fallback_cautious_triage",
            )
        )
        mrf_impact = compute_mrf_impact(
            weight_lbs,
            0.0,
            "wish_cycle_protection",
            "composite_non_recyclable",
            True,
            muni.mrf_contamination_fee_per_ton,
        )

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    audit_trace = AuditTrace(
        engine_mode=engine_mode,
        municipality_id=muni.id,
        rulebook_version=muni.rulebook_version,
        detected_material_id=material_key,
        detected_material_label=item_name,
        resin_code=resin_code,
        condition_flags=condition_flags,
        confidence=round(confidence, 2),
        applied_rules=rules,
        latency_ms=latency_ms,
    )

    return TriageResult(
        triage_id=f"tri_{uuid.uuid4().hex[:10]}",
        timestamp=datetime.now(timezone.utc),
        municipality_id=muni.id,
        municipality_name=muni.name,
        item_name=item_name,
        item_category=item_category,
        bin_decision=bin_decision,
        primary_bin=primary_bin,
        bin_label=_bin_label(bin_decision, muni),
        contamination_risk_score=risk_score,
        risk_level=_risk_level_from_score(risk_score),
        summary_headline=summary_headline,
        why=why,
        mrf_reality=mrf_reality,
        split_actions=split_actions,
        prep_steps=prep_steps,
        mrf_impact=mrf_impact,
        audit_trace=audit_trace,
    )


def infer_item_from_image_upload(
    filename: str,
    content_bytes: bytes,
    hint_text: Optional[str] = None,
) -> tuple[str, list[str]]:
    """Extract deterministic item clues from uploaded image filename, hint text, and header."""
    signals: list[str] = [f"upload_bytes:{len(content_bytes)}"]

    # Detect image format from magic bytes
    if content_bytes.startswith(b"\x89PNG"):
        signals.append("image_format:png")
    elif content_bytes.startswith(b"\xff\xd8\xff"):
        signals.append("image_format:jpeg")
    elif content_bytes.startswith(b"RIFF") and b"WEBP" in content_bytes[:16]:
        signals.append("image_format:webp")
    else:
        signals.append("image_format:generic")

    combined = f"{hint_text or ''} {filename or ''}".replace("_", " ").replace("-", " ").strip()
    if combined:
        signals.append(f"filename_hint:{filename}")
    return combined or "unlabeled waste item", signals
